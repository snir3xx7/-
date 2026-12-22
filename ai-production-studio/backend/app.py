"""HTTP API + static UI for the local studio. Run with:  python -m backend.app"""
import atexit
import json
import re
import os
import secrets
import shutil
import signal
import sys
import threading
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import (activity, remote, aistudio, approvals, bridge, builtin_wf, cloud, loras, comfy, comfylaunch, config, db, editor, exports, jobs, h3_adapter, llm, lookbook, ltx_adapter, media, mlx_adapter, moments, music_gen, photo_video, reference, updater, enhance, lyrics,
               orchestrator, pipeline, planner, projects, security, skills, speech, syscheck, tools, turbomlx, webgen)

app = FastAPI(title="אולפן הפקה AI", docs_url=None, redoc_url=None, openapi_url=None)
TOKEN = ""


# ---------------------------------------------------------------- security middleware

@app.middleware("http")
async def guard(request: Request, call_next):
    port = config.PORT
    host = request.headers.get("host", "")
    path = request.url.path
    # a request from the user's paired phone, passed on by `tailscale serve` (only when they turned it on)
    from_phone = host not in security.allowed_hosts(port) and remote.allowed_host(host)
    if host not in security.allowed_hosts(port) and not from_phone:
        return PlainTextResponse("Host not allowed", status_code=403)
    if from_phone and request.method not in ("GET", "HEAD", "OPTIONS") and not remote.origin_ok(
            request.headers.get("origin")):
        security.audit("unknown", "request.blocked_origin", path, {"origin": request.headers.get("origin")}, ok=False)
        return JSONResponse({"error": "בקשה ממקור לא מורשה נחסמה"}, status_code=403)
    if from_phone and path not in ("/pair", "/favicon.ico") and \
            not remote.device_for(request.cookies.get(remote.COOKIE) or ""):
        if path.startswith("/api/"):
            return JSONResponse({"error": "הטלפון לא מצומד. פתח /pair והקלד את הקוד מהמחשב."}, status_code=401)
        return RedirectResponse("/pair", status_code=303)
    if path.startswith("/api/") and not from_phone:
        tok = request.cookies.get(security.COOKIE) or request.headers.get("x-studio-token") or ""
        if not tok or not secrets.compare_digest(tok, TOKEN):
            return JSONResponse({"error": "נדרש סשן מקומי. פתח את האולפן דרך Start-Studio."}, status_code=401)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin not in security.allowed_origins(port):
                security.audit("unknown", "request.blocked_origin", path, {"origin": origin}, ok=False)
                return JSONResponse({"error": "בקשה ממקור לא מורשה נחסמה"}, status_code=403)
    if from_phone and path.startswith("/api/remote/") and path != "/api/remote/status":
        # pairing new phones and switching phone access is done only at the computer itself
        return JSONResponse({"error": "את הגישה מהטלפון מנהלים רק מהמחשב עצמו"}, status_code=403)
    request.state.from_phone = from_phone
    resp = await call_next(request)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # same-origin: nothing goes to other sites, and the phone's pairing form still says where it comes from
    # (with "no-referrer" Safari sends "Origin: null" on a form, and the pairing was blocked)
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
                                               "style-src 'self' 'unsafe-inline'; script-src 'self'; "
                                               # blob: = pictures inside the 3D studio's own model files (made in the page)
                                               "connect-src 'self' blob:; "
                                               "frame-ancestors 'none'; "
                                               # only the user's own AI studio on this computer may be shown inside
                                               f"frame-src http://127.0.0.1:{aistudio.port()} http://localhost:{aistudio.port()}"
                                               + (f" https://{remote.host()}:{remote.AI_PORT}" if remote.host() else ""))
    if from_phone:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp


def err(status: int, msg: str):
    raise HTTPException(status_code=status, detail=msg)


@app.exception_handler(projects.NotFound)
async def _nf(_, e):
    return JSONResponse({"error": f"לא נמצא: {e}"}, status_code=404)


@app.exception_handler(projects.Conflict)
async def _cf(_, e):
    return JSONResponse({"error": str(e)}, status_code=409)


@app.exception_handler(security.PathError)
async def _pe(_, e):
    security.audit("user", "path.blocked", "", {"error": str(e)}, ok=False)
    return JSONResponse({"error": str(e)}, status_code=400)


@app.exception_handler(ValueError)
async def _ve(_, e):
    return JSONResponse({"error": str(e)}, status_code=400)


@app.exception_handler(tools.ToolError)
async def _te(_, e):
    return JSONResponse({"error": str(e), "kind": e.kind}, status_code=422)


@app.exception_handler(HTTPException)
async def _he(_, e):
    return JSONResponse({"error": e.detail}, status_code=e.status_code)


# ---------------------------------------------------------------- session / system

@app.get("/launch")
def launch(token: str = ""):
    if not token or not secrets.compare_digest(token, TOKEN):
        return HTMLResponse("<h3 dir=rtl>קישור הפתיחה אינו תקף. הפעל מחדש את Start-Studio.</h3>", status_code=401)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(security.COOKIE, TOKEN, httponly=True, samesite="strict", path="/")
    return r


@app.get("/api/session")
def session(request: Request):
    return {"ok": True, "data_dir": str(config.DATA_DIR), "url": f"http://127.0.0.1:{config.PORT}",
            "phone": bool(getattr(request.state, "from_phone", False)),
            "llm": llm.status(), "approval_mode": config.load_settings()["approval_mode"]}


@app.post("/api/shutdown")
def shutdown(request: Request):
    if getattr(request.state, "from_phone", False):
        err(403, "מהטלפון אי אפשר לכבות את האולפן: אחרי כיבוי אין דרך להפעיל אותו שוב מרחוק")
    security.audit("user", "server.shutdown", "")
    try:
        aistudio.stop()   # one button turns everything off: the AI studio shown inside, ComfyUI (on exit), the server
    except Exception:
        pass
    threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    return {"ok": True, "he": "השרת נכבה. אפשר לסגור את הלשונית."}


@app.get("/api/comfyui/launcher")
def comfy_launcher():
    return comfylaunch.status()


@app.post("/api/comfyui/start")
def comfy_start():
    security.audit("user", "comfyui.start.request", "")
    threading.Thread(target=lambda: _quiet(comfylaunch.ensure), daemon=True).start()
    return {"ok": True, "he": "מפעיל את ComfyUI ברקע…"}


@app.post("/api/comfyui/stop")
def comfy_stop():
    security.audit("user", "comfyui.stop.request", "")
    return {"ok": comfylaunch.stop_ours()}


def _quiet(fn) -> None:
    try:
        fn()
    except Exception as e:  # shown through /api/comfyui/launcher and the log file
        security.audit("system", "comfyui.start", "", {"error": str(e)[:300]}, ok=False)


# when the studio stops, the ComfyUI it started stops too (frees its memory)
atexit.register(comfylaunch.stop_ours)
atexit.register(h3_adapter.stop_ours)


@app.get("/api/system/check")
def system_check():
    return syscheck.full_check()


@app.get("/api/settings")
def get_settings():
    st = config.load_settings()
    rm = st.get("remote") or {}
    # the phones' key hashes never leave the server
    st["remote"] = {**rm, "devices": [{k: d.get(k) for k in ("id", "name", "created", "last_seen")}
                                      for d in rm.get("devices") or []]}
    return st


# ---------------------------------------------------------------- access from the phone (Tailscale)

@app.get("/api/remote/status")
def remote_status(request: Request):
    return {**remote.status(), "this_is_phone": bool(getattr(request.state, "from_phone", False))}


@app.post("/api/remote/enable")
def remote_enable(body: Dict[str, Any]):
    return remote.enable(bool(body.get("aistudio")))


@app.post("/api/remote/disable")
def remote_disable():
    return remote.disable()


@app.post("/api/remote/code")
def remote_code():
    return remote.new_code()


@app.post("/api/remote/keep_awake")
def remote_keep_awake(body: Dict[str, Any]):
    remote._save(keep_awake=bool(body.get("on")))
    remote.awake_tick()
    return remote.status()


@app.delete("/api/remote/devices/{dev_id}")
def remote_revoke(dev_id: str):
    return remote.revoke(dev_id)


@app.get("/pair")
def pair_page():
    return HTMLResponse(remote.PAIR_PAGE.replace("%ERR%", ""), headers={"Cache-Control": "no-store"})


@app.post("/pair")
async def pair_submit(request: Request):
    if not remote.allowed_host(request.headers.get("host", "")):
        return PlainTextResponse("צימוד נעשה רק מהטלפון, דרך הכתובת של Tailscale", status_code=403)
    form = await request.form()
    key = remote.pair(str(form.get("code") or ""), str(form.get("name") or ""))
    if not key:
        return HTMLResponse(remote.PAIR_PAGE.replace(
            "%ERR%", '<p class="err">הקוד שגוי או שפג תוקפו. צור קוד חדש במחשב.</p>'), status_code=401)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(remote.COOKIE, key, httponly=True, secure=True, samesite="strict", path="/", max_age=365 * 86400)
    return r


ALLOWED_SETTINGS = {"comfyui", "llm", "cloud", "mlx", "ltx", "h3", "tools", "queue", "approval_mode", "uploads", "allowed_folders",
                    "video_engine", "automation", "ai_studio", "notifications", "photo_video", "look"}


@app.patch("/api/settings")
def patch_settings(body: Dict[str, Any]):
    bad = set(body) - ALLOWED_SETTINGS
    if bad:
        err(400, "הגדרות לא מוכרות: " + ", ".join(bad))
    if "photo_video" in body:
        pv = body["photo_video"] if isinstance(body["photo_video"], dict) else None
        if pv is None or set(pv) - {"min_likeness", "max_tries", "retry_low_likeness", "angle_min_identity"}:
            err(400, "הגדרות תמונה לסרטון לא מוכרות")
        for k, lo, hi in (("min_likeness", 0, 10), ("max_tries", 1, 5), ("angle_min_identity", 0, 10)):
            v = pv.get(k)
            if k in pv and not (v is None and k == "angle_min_identity") and \
                    (not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi):
                err(400, f"{k}: מספר שלם בין {lo} ל־{hi}")
        if "retry_low_likeness" in pv and not isinstance(pv["retry_low_likeness"], bool):
            err(400, "retry_low_likeness: true או false")
    if "look" in body:
        lk = body["look"] if isinstance(body["look"], dict) else None
        if lk is None or set(lk) - {"min_identity", "max_attempts"}:
            err(400, "הגדרות לוק לא מוכרות")
        for k, lo, hi in (("min_identity", 0, 10), ("max_attempts", 1, 6)):
            v = lk.get(k, lo)
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                err(400, f"{k}: מספר שלם בין {lo} ל־{hi}")
    if "approval_mode" in body and body["approval_mode"] not in ("milestones", "concept_test_roughcut", "auto"):
        err(400, "מצב אישור לא חוקי")
    if "cloud" in body:
        c = body["cloud"] if isinstance(body["cloud"], dict) else {}
        # switching on needs the consent screen (/api/cloud/enable); here only off, or the model per company
        if set(c) - {"enabled", "providers"} or c.get("enabled") is True:
            err(400, "את מסלול הענן מפעילים רק דרך מסך ההסכמה")
        for prov, v in (c.get("providers") or {}).items():
            if prov not in cloud.PROVIDERS or set(v or {}) - {"model"} or \
                    (v.get("model") and not cloud.MODEL_RE.fullmatch(str(v["model"]))):
                err(400, "מודל ענן לא חוקי")
    if "ai_studio" in body:
        a = body["ai_studio"] if isinstance(body["ai_studio"], dict) else {}
        # only on/off from the screen; the script and its python are found by the studio, never typed in
        if set(a) - {"enabled", "autostart"} or not all(isinstance(a.get(k, True), bool) for k in ("enabled", "autostart")):
            err(400, "בסטודיו AI אפשר לשנות כאן רק הפעלה/כיבוי והפעלה אוטומטית")
    if "mlx" in body and body["mlx"].get("command"):
        envs = syscheck.mlx_envs()
        allowed = {os.path.join(e["bin"], c) for e in envs for c in e["commands"]}
        if body["mlx"]["command"] not in allowed:
            err(400, "אפשר לבחור רק פקודת MLX שנמצאה בבדיקת המערכת")
    if "h3" in body:
        hx = body["h3"]
        if hx.get("url") and not h3_adapter.valid_url(hx["url"]):
            err(400, "כתובת שרת H3 חייבת להיות במחשב הזה: http://127.0.0.1:PORT")
        if hx.get("command") and not h3_adapter.valid_command(hx["command"]):
            err(400, "פקודת H3 חייבת להיות קובץ הפעלה בשם mlx-serve")
        if hx.get("model_dir") and not h3_adapter.valid_model_dir(hx["model_dir"]):
            err(400, "תיקיית מודל H3 לא תקינה (חסרים config.json או transformer.safetensors)")
        for k, lo, hi in (("steps", 4, 60), ("max_pixels", 65536, 1310720), ("timeout_s", 300, 14400)):
            if k in hx:
                hx[k] = max(lo, min(hi, int(hx[k] or lo)))
    if "ltx" in body:
        lx = body["ltx"]
        if lx.get("command") and not ltx_adapter.valid_command(lx["command"]):
            err(400, "פקודת LTX חייבת להיות קובץ הפעלה בשם ltx-2-mlx")
        for k in ("model", "gemma"):
            if lx.get(k) and not ltx_adapter.valid_weights_dir(lx[k]):
                err(400, f"תיקיית {k} של LTX לא תקינה (חסר config.json)")
        if lx.get("ic_lora") and not ltx_adapter.valid_lora(lx["ic_lora"]):
            err(400, "קובץ ה־IC-LoRA חייב להיות נתיב מלא לקובץ ‎.safetensors שקיים")
        if "guide_strength" in lx:
            lx["guide_strength"] = max(0.1, min(1.0, float(lx["guide_strength"] or 0.9)))
        if "mode" in lx and lx["mode"] not in ltx_adapter.MODES:
            err(400, "מצב LTX לא חוקי")
    if "tools" in body:
        for name, p in body["tools"].items():
            if name not in ("ffmpeg", "ffprobe") or (p and p not in tools.find_all(name)):
                err(400, "אפשר לבחור רק התקנה שנמצאה בבדיקה")
    if "comfyui" in body and body["comfyui"].get("url"):
        from urllib.parse import urlparse
        if urlparse(body["comfyui"]["url"]).hostname not in ("127.0.0.1", "localhost"):
            err(400, "כתובת ComfyUI חייבת להיות מקומית (127.0.0.1)")
    if "comfyui" in body:
        cu = body["comfyui"]
        if cu.get("dir") and not (os.path.isabs(cu["dir"]) and comfylaunch._is_comfy_dir(Path(cu["dir"]))):
            err(400, "התיקייה שנבחרה היא לא תיקיית ComfyUI (חסר main.py)")
        if cu.get("python") and not (os.path.isabs(cu["python"]) and os.path.isfile(cu["python"])
                                     and os.access(cu["python"], os.X_OK)
                                     and os.path.basename(cu["python"]).startswith("python")):
            err(400, "קובץ python לא תקין")
        if "extra_args" in cu and (not isinstance(cu["extra_args"], list) or any(
                str(a) not in comfylaunch.SAFE_FLAGS and str(a) not in comfylaunch.VALUE_FLAGS
                and not re.fullmatch(r"[\w.]{1,20}", str(a)) for a in cu["extra_args"])):
            err(400, "דגלי הפעלה לא מוכרים")
        if "autostart" in cu and not isinstance(cu["autostart"], bool):
            err(400, "ערך לא חוקי")
    if "llm" in body and not re.fullmatch(r"[\w.:/@+-]{0,120}", str(body["llm"].get("qc_vision_model") or "")):
        err(400, "שם מודל לא חוקי")
    if "llm" in body and body["llm"].get("base_url"):
        from urllib.parse import urlparse
        host = urlparse(body["llm"]["base_url"]).hostname
        if host not in ("127.0.0.1", "localhost") and not config.load_settings()["cloud"].get("enabled"):
            err(400, "כתובת מודל לא מקומית דורשת הפעלה מפורשת של מסלול הענן")
    if "allowed_folders" in body:
        for f in body["allowed_folders"]:
            if not os.path.isabs(f) or not os.path.isdir(f) or os.path.realpath(f) in ("/", str(Path.home())):
                err(400, f"תיקייה לא מתאימה: {f}")
    if "video_engine" in body and body["video_engine"] not in ("", "auto", "demo", "comfyui", "ltx", "h3", "mlx", "footage"):
        err(400, "מנוע לא מוכר")
    if "automation" in body:
        au = body["automation"]
        if set(au) - {"enabled", "unlimited", "lookbook", "max_shots", "max_minutes", "max_gb", "min_free_gb"}:
            err(400, "הגדרת אוטומציה לא מוכרת")
        try:
            if not (1 <= int(au.get("max_shots", 50)) <= 200 and 1 <= float(au.get("max_minutes", 120)) <= 24 * 60
                    and 0.1 <= float(au.get("max_gb", 20)) <= 500):
                err(400, "מגבלות: 1–200 שוטים, עד 24 שעות, עד 500GB")
        except (TypeError, ValueError):
            err(400, "מגבלות לא חוקיות")
        security.audit("user", "automation.standing_rule", "on" if au.get("enabled") else "off",
                       {k: au.get(k) for k in ("unlimited", "max_shots", "max_minutes", "max_gb")})
    if "queue" in body:
        hc = int(body["queue"].get("heavy_concurrency", 1))
        if not 1 <= hc <= 4:
            err(400, "רנדר כבד במקביל: 1–4")
    s = config.save_settings(body)
    tools._filters_cache = None
    security.audit("user", "settings.update", ",".join(body.keys()))
    return s


class ProbeIn(BaseModel):
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str
    use_for: str = ""  # "" = only test; "main" / "chat" = use it if the checks pass


@app.post("/api/llm/probe")
def llm_probe(body: ProbeIn):
    from urllib.parse import urlparse
    if urlparse(body.base_url).hostname not in ("127.0.0.1", "localhost") and \
            not config.load_settings()["cloud"].get("enabled"):
        err(400, "כתובת מודל לא מקומית דורשת הפעלה מפורשת של מסלול הענן")
    try:
        r = llm.probe(body.base_url, body.model.strip())
    except llm.LLMUnavailable as e:
        err(400, str(e))
    ok = r.get("ok") or {}
    probes = dict(config.load_settings()["llm"].get("probes") or {})
    probes[body.model] = {"ok": ok, "tested": r["tested"], "caps": r.get("capabilities") or [],
                          "times": {s["key"]: s["sec"] for s in r["steps"] if s.get("sec") is not None}}
    patch: Dict[str, Any] = {"probes": probes}
    applied = ""
    if body.use_for and ok.get("chat"):
        if body.use_for == "chat":
            patch["chat_model"] = body.model
            applied = "נבחר כמודל לשיחה"
        else:
            patch.update({"enabled": True, "base_url": body.base_url, "model": body.model,
                          "vision": bool(ok.get("vision"))})
            applied = "נבחר כמודל ראשי" + (" (כולל ראייה — עבר בדיקת תמונה)" if ok.get("vision")
                                            else " (בלי ראייה — לא עבר בדיקת תמונה)")
    elif body.use_for:
        applied = "לא נבחר: המודל לא עבר את בדיקת השיחה"
    config.save_settings({"llm": patch})
    r["applied_he"] = applied
    return r


# ---------------------------------------------------------------- LoRA library

@app.get("/api/loras")
def loras_list():
    return loras.status()


@app.get("/api/loras/candidates")
def loras_candidates():
    return {"files": loras.candidates(), "roots": [str(r) for r in loras.roots()]}


@app.post("/api/loras")
def loras_add(body: Dict[str, Any]):
    try:
        return loras.add(body)
    except loras.LoraError as e:
        err(400, str(e))


@app.patch("/api/loras/{lid}")
def loras_update(lid: str, body: Dict[str, Any]):
    try:
        return loras.update(lid, body)
    except loras.LoraError as e:
        err(400, str(e))


@app.post("/api/loras/{lid}/remove")
def loras_remove(lid: str):
    loras.remove(lid)
    return loras.status()


class LoraTryIn(BaseModel):
    text: str


@app.post("/api/loras/try")
def loras_try(body: LoraTryIn):
    return {"chosen": loras.pick(body.text[:2000], llm.status().get("available", False))}


# ---------------------------------------------------------------- optional cloud brains (ChatGPT / Grok)

@app.get("/api/cloud/status")
def cloud_status():
    agents = [{"id": a["id"], "name": a["name"], "model": a.get("model")} for a in orchestrator.list_agents()
              if cloud.agent_provider(a)]
    return {**cloud.status(), "agents": agents}


class CloudEnableIn(BaseModel):
    enabled: bool
    consent: bool = False


@app.post("/api/cloud/enable")
def cloud_enable(body: CloudEnableIn):
    if body.enabled and not body.consent:
        err(400, "צריך לסמן שאתה מסכים שטקסט יישלח לחברה החיצונית")
    config.save_settings({"cloud": {"enabled": body.enabled, "consent_at": db.now() if body.enabled else ""}})
    security.audit("user", "cloud.enable", "on" if body.enabled else "off")
    return cloud_status()


class CloudKeyIn(BaseModel):
    provider: str
    key: str = ""


@app.post("/api/cloud/key")
def cloud_key(body: CloudKeyIn):
    try:
        cloud.set_key(body.provider, body.key)
    except cloud.CloudError as e:
        err(400, str(e))
    return cloud_status()


@app.post("/api/cloud/test/{provider}")
def cloud_test(provider: str):
    try:
        return cloud.test(provider)
    except cloud.CloudError as e:
        return {"ok": False, "reason_he": str(e)}


class ProjectCloudIn(BaseModel):
    allow: bool


@app.post("/api/projects/{pid}/cloud")
def project_cloud(pid: str, body: ProjectCloudIn):
    """Per project: may its planning text go to the cloud company chosen for an agent? Off for every project."""
    if body.allow and not config.load_settings()["cloud"].get("enabled"):
        raise HTTPException(400, "קודם מפעילים את מסלול הענן בהגדרות ← פרטיות")
    if body.allow and enhance.adult_on(projects.get(pid)):
        raise HTTPException(409, "הפקת מבוגרים רצה במודל המקומי בלבד")

    def mut(d):
        d["allow_cloud"] = bool(body.allow)
    projects.mutate(pid, mut, "ענן: מותר לפרויקט" if body.allow else "ענן: מקומי בלבד")
    security.audit("user", "project.cloud", pid, {"allow": bool(body.allow)})
    return projects.get(pid)


class BenchIn(BaseModel):
    brains: List[str]
    rounds: int = 1


@app.get("/api/benchmark")
def benchmark_status():
    return {**orchestrator.bench_status(), "brains": orchestrator.bench_brains()}


@app.post("/api/benchmark")
def benchmark_start(body: BenchIn):
    try:
        orchestrator.bench_start(body.brains, body.rounds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return benchmark_status()


@app.post("/api/connections/test/{name}")
def test_connection(name: str):
    if name == "comfyui":
        t = comfy.test_connection()
        if t.get("ok"):
            threading.Thread(target=comfylaunch.remember_running, daemon=True).start()
        return t
    if name == "mlx":
        return mlx_adapter.test_connection()
    if name == "ltx":
        return ltx_adapter.test_connection()
    if name == "h3":
        return h3_adapter.test_connection()
    if name == "llm":
        return llm.status()
    if name == "llm_probe":
        st = config.load_settings()["llm"]
        return llm.probe(st.get("base_url") or "http://127.0.0.1:11434/v1", st.get("model") or "")
    if name == "ffmpeg":
        try:
            rc, out, _ = tools.run([tools.ffmpeg(), "-version"], timeout=10)
            return {"ok": rc == 0, "version": out.splitlines()[0]}
        except tools.ToolError as e:
            return {"ok": False, "error": str(e)}
    err(404, "כלי לא מוכר")


# ---------------------------------------------------------------- projects

class NewProject(BaseModel):
    name: str


@app.get("/api/projects")
def list_projects():
    return projects.list_all()


@app.post("/api/projects")
def new_project(body: NewProject):
    name = body.name.strip()[:120]
    if not name:
        err(400, "שם חסר")
    return projects.create(name)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    doc = projects.get(pid)
    doc["_timing"] = projects.timing_report(doc)
    return doc


class DocPatch(BaseModel):
    section: str
    value: Any
    base_version: Optional[int] = None
    label: Optional[str] = None


EDITABLE_SECTIONS = {"brief", "script", "continuity", "name", "approval_mode", "music_sections", "music_map",
                     "lyrics", "timeline", "workflow_id"}


@app.patch("/api/projects/{pid}")
def patch_project(pid: str, body: DocPatch):
    if body.section not in EDITABLE_SECTIONS:
        err(400, "סעיף לא ניתן לעריכה ישירה")
    with projects.project_lock(pid):
        doc = projects.clone_doc(projects.get(pid))
        if body.section == "brief":
            doc["brief"].update({k: v for k, v in body.value.items() if k != "source"})
            doc["brief"]["source"] = "user"
        elif body.section == "script":
            doc["script"].update(body.value)
            doc["script"]["source"] = "user"
        elif body.section == "continuity":
            old = {k["id"]: k for k in doc.get("continuity", [])}
            new = body.value
            for k in new:
                o = old.get(k.get("id"))
                if o and o.get("locked") and k.get("locked") and k.get("text") != o.get("text"):
                    err(409, "דגש נעול — בטל נעילה לפני שינוי")
            removed = [o for i, o in old.items() if o.get("locked") and i not in {k.get("id") for k in new}]
            if removed:
                err(409, "אי אפשר למחוק דגש נעול")
            doc["continuity"] = new
        elif body.section == "name":
            doc["name"] = str(body.value)[:120]
        elif body.section == "approval_mode":
            if body.value not in ("milestones", "concept_test_roughcut", "auto"):
                err(400, "מצב לא חוקי")
            doc["approval_mode"] = body.value
        elif body.section == "music_sections":
            m = doc.get("music") or {}
            secs = body.value
            dur = (m.get("analysis") or {}).get("duration") or 0
            for s in secs:
                if not (0 <= s["start"] < s["end"] <= dur + 0.01):
                    err(400, "גבולות מקטע לא חוקיים")
                s["label_source"] = s.get("label_source") or "user"
            m["analysis"]["sections"] = secs
            doc["music"] = m
        elif body.section == "music_map":
            doc["music"]["map"] = body.value
        elif body.section == "lyrics":
            doc.setdefault("music", {})["lyrics"] = str(body.value)
        elif body.section == "timeline":
            tl = body.value
            old = doc.get("timeline") or {}
            oldv = {c["id"]: c for c in old.get("video", [])}
            for c in tl.get("video", []):
                o = oldv.get(c["id"])
                if o and o.get("locked") and c.get("locked") and json.dumps(o, sort_keys=True) != json.dumps(c, sort_keys=True):
                    err(409, f"הקליפ {c['shot_id']} נעול בציר הזמן")
            editor.retime(tl)
            doc["timeline"] = tl
        elif body.section == "workflow_id":
            doc["workflow_id"] = body.value
        return projects.save(pid, doc, body.label or f"עריכת {body.section}", "user", body.base_version)


class ItemPatch(BaseModel):
    patch: Dict[str, Any]
    base_version: Optional[int] = None


@app.patch("/api/projects/{pid}/items/{coll}/{iid}")
def patch_item(pid: str, coll: str, iid: str, body: ItemPatch):
    if coll not in ("shots", "characters", "scenes", "references", "takes"):
        err(400, "אוסף לא מוכר")
    if coll == "takes":
        allowed = {"user_approved", "user_note"}
        if set(body.patch) - allowed:
            err(400, "בטייק אפשר לשנות רק אישור/הערה")
    with projects.project_lock(pid):
        doc = projects.clone_doc(projects.get(pid))
        projects.update_item(doc, coll, iid, dict(body.patch))
        if coll == "shots" and "selected_take" in body.patch:
            s = projects.find(doc, "shots", iid)
            t = next((t for t in doc["takes"] if t["id"] == body.patch["selected_take"]), None)
            if body.patch["selected_take"] and (not t or t["shot_id"] != iid):
                err(400, "הטייק לא שייך לשוט")
            s["status"] = "take_selected" if t else s.get("status")
        lab = f"{coll}/{iid}: " + ", ".join(body.patch.keys())
        return projects.save(pid, doc, lab, "user", body.base_version)


@app.post("/api/projects/{pid}/items/{coll}")
def add_item(pid: str, coll: str, body: Dict[str, Any]):
    if coll not in ("shots", "characters", "scenes"):
        err(400, "אוסף לא מוכר")
    with projects.project_lock(pid):
        doc = projects.clone_doc(projects.get(pid))
        if coll == "shots":
            n = max([s["n"] for s in doc["shots"]] or [0]) + 1
            base = {"id": f"S{n:02d}", "n": n, "order": n, "duration": float(body.get("duration") or 3),
                    "frame_size": "Medium shot", "angle": "Eye level", "camera_move": "Static",
                    "lighting": "Soft key light", "composition": "", "action": body.get("action", ""),
                    "action_en": body.get("action_en", ""), "audio": "", "character_ids": [], "ref_ids": [],
                    "model_target": "generic-video", "status": "planned", "priority": 5, "locked": False,
                    "takes": [], "selected_take": None, "prompt": None, "source": "user", "notes": ""}
        elif coll == "characters":
            base = {"id": db.new_id("c"), "kind": body.get("kind", "character"), "name": body.get("name", "דמות"),
                    "look": "", "wardrobe": "", "props": "", "constants": [], "ref_ids": [], "shots": [],
                    "locked": False, "source": "user"}
        else:
            base = {"id": db.new_id("sc"), "title": body.get("title", "סצנה"), "location": "", "time": "",
                    "action": "", "emotion": "", "sound": "", "transition": "חיתוך נקי", "shots": [], "locked": False}
        doc[coll].append(base)
        return projects.save(pid, doc, f"הוספת {coll}", "user")


class Confirm(BaseModel):
    confirm: bool = False


@app.post("/api/projects/{pid}/items/{coll}/{iid}/delete")
def delete_item(pid: str, coll: str, iid: str, body: Confirm):
    if not body.confirm:
        err(400, "מחיקה דורשת אישור מפורש")
    with projects.project_lock(pid):
        doc = projects.clone_doc(projects.get(pid))
        it = projects.find(doc, coll, iid)
        if it.get("locked"):
            err(409, "פריט נעול")
        doc[coll] = [x for x in doc[coll] if x["id"] != iid]
        if coll == "shots":
            for i, s in enumerate(sorted(doc["shots"], key=lambda x: x.get("order", 0)), 1):
                s["order"] = i
        return projects.save(pid, doc, f"מחיקת {coll}/{iid} (שחזור אפשרי מגרסה קודמת)", "user")


class Reorder(BaseModel):
    order: List[str]


@app.post("/api/projects/{pid}/shots/reorder")
def reorder(pid: str, body: Reorder):
    with projects.project_lock(pid):
        doc = projects.clone_doc(projects.get(pid))
        ids = [s["id"] for s in doc["shots"]]
        if sorted(ids) != sorted(body.order):
            err(400, "רשימה לא תואמת")
        for s in doc["shots"]:
            new = body.order.index(s["id"]) + 1
            if s.get("locked") and s.get("order") != new:
                err(409, f"{s['id']} נעול — מיקומו לא משתנה")
            s["order"] = new
        return projects.save(pid, doc, "שינוי סדר שוטים", "user")


@app.get("/api/projects/{pid}/versions")
def versions(pid: str):
    return projects.versions(pid)


@app.get("/api/projects/{pid}/versions/{v}")
def version(pid: str, v: int):
    old = projects.version_doc(pid, v)
    cur = projects.get(pid)
    return {"doc": old, "diff_to_current": projects.diff_summary(old, cur)}


@app.post("/api/projects/{pid}/versions/{v}/restore")
def restore(pid: str, v: int):
    security.audit("user", "project.restore", pid, {"version": v})
    return projects.restore(pid, v)


# ---------------------------------------------------------------- uploads & files

REF_ROLES = {"object", "character", "lighting", "style", "location", "color", "composition", "motion"}


async def _lora_upload(file: UploadFile, keywords: str = "", name: str = "", family: str = "",
                       pid: Optional[str] = None) -> Dict[str, Any]:
    """A LoRA file: stored without running anything in it, its model found from the file, put where that
    model's engine reads LoRAs, added to the library; uploaded inside a project, it is used in its productions."""
    fname = security.sanitize_filename(file.filename or "lora.safetensors")
    if os.path.splitext(fname)[1].lower() != ".safetensors":
        err(415, "LoRA מתקבל רק כקובץ ‎.safetensors‎ (קובץ ‎.ckpt/.pt‎ יכול להריץ קוד ולכן לא מתקבל)")
    inc = loras.uploads_dir() / ".incoming"
    inc.mkdir(parents=True, exist_ok=True)
    tmp = inc / (db.new_id("up_") + ".safetensors")
    total = 0
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    try:
        with os.fdopen(fd, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > loras.MAX_UPLOAD:
                    raise OverflowError
                f.write(chunk)
    except OverflowError:
        tmp.unlink(missing_ok=True)
        err(413, "קובץ LoRA גדול מ־3GB — כנראה מודל שלם ולא LoRA")
    try:
        res = loras.place_upload(tmp, fname, keywords, name, family)
    except loras.LoraError as e:
        tmp.unlink(missing_ok=True)
        err(422, str(e))
    if res.get("duplicate"):
        # the same LoRA under another name: the copy is dropped, the one in the library joins this project
        tmp.unlink(missing_ok=True)
        if pid:
            projects.mutate(pid, lambda d: d.setdefault("lora_uploads", []).append(res["item"]["id"]),
                            f"LoRA קיים: {res['item']['name']}", "user")
        res["ok"] = True
        return res
    if not res["ok"]:
        res["filename"] = fname
        return res
    rec = res["item"]
    res["he"] = loras.describe(rec, res["info"])
    if pid:
        projects.mutate(pid, lambda d: d.setdefault("lora_uploads", []).append(rec["id"]),
                        f"LoRA הועלה: {rec['name']}", "user")
        orchestrator.add_message(pid, "assistant", res["he"], {"kind": "lora", "agents": ["visual"]})
    return res


@app.post("/api/loras/upload")
async def loras_upload(file: UploadFile = File(...), keywords: str = Form(""), name: str = Form(""),
                       family: str = Form(""), pid: str = Form("")):
    if pid:
        projects.get(pid)
    return await _lora_upload(file, keywords, name, family, pid or None)


@app.post("/api/loras/upload/finish")
def loras_upload_finish(body: Dict[str, Any]):
    """The model chosen by the user for a file whose model could not be found."""
    tmp_name = str(body.get("tmp") or "")
    if not re.fullmatch(r"up_[\w]+\.safetensors", tmp_name):
        err(400, "קובץ לא מוכר")
    tmp = loras.uploads_dir() / ".incoming" / tmp_name
    if not tmp.is_file():
        err(404, "הקובץ כבר לא ממתין — העלה אותו שוב")
    try:
        res = loras.place_upload(tmp, security.sanitize_filename(str(body.get("filename") or "lora.safetensors")),
                                 body.get("keywords") or "", str(body.get("name") or ""), str(body.get("family") or ""))
    except loras.LoraError as e:
        err(422, str(e))
    if res.get("ok"):
        res["he"] = loras.describe(res["item"], res["info"])
        pid = str(body.get("pid") or "")
        if pid:
            projects.mutate(pid, lambda d: d.setdefault("lora_uploads", []).append(res["item"]["id"]),
                            f"LoRA הועלה: {res['item']['name']}", "user")
    return res


@app.post("/api/loras/from-link")
def loras_from_link(body: Dict[str, Any]):
    """A link to a LoRA's page on Hugging Face: the studio finds the file and downloads it (as a job)."""
    pid = str(body.get("pid") or "") or None
    if pid:
        projects.get(pid)
    try:
        return loras.from_link(str(body.get("url") or ""), pid, str(body.get("path") or ""))
    except loras.LoraError as e:
        err(422, str(e))


@app.get("/api/loras/civitai-key")
def loras_civitai_key():
    return loras.civitai_key_status()


@app.post("/api/loras/civitai-key")
def loras_civitai_key_set(body: Dict[str, Any]):
    """The user's own civitai key, for LoRAs whose creators let only signed-in users download. Never sent back."""
    try:
        return loras.set_civitai_key(str(body.get("key") or ""))
    except loras.LoraError as e:
        err(400, str(e))


@app.post("/api/projects/{pid}/loras/attach")
def loras_attach(pid: str, body: Dict[str, Any]):
    """LoRAs the user added for this production (by a link on the home screen): used by it like an attached file."""
    have = {x["id"] for x in loras.library()}
    ids = [str(i) for i in body.get("ids") or [] if str(i) in have][:20]
    if ids:
        projects.mutate(pid, lambda d: d.__setitem__("lora_uploads", list(dict.fromkeys((d.get("lora_uploads") or []) + ids))),
                        "LoRA לפרויקט", "user")
    return {"ok": True, "ids": ids}


@app.get("/api/loras/download/{jid}")
def loras_download_status(jid: str):
    j = jobs.get(jid)
    if not j or j["type"] != "lora_download":
        err(404, "לא נמצא")
    res = db.jload(j.get("result"), {}) if isinstance(j.get("result"), str) else (j.get("result") or {})
    return {"status": j["status"], "error": j.get("error"), **(res or {})}


@app.post("/api/projects/{pid}/upload")
async def upload(pid: str, file: UploadFile = File(...), role: str = Form("auto")):
    projects.get(pid)
    name = security.sanitize_filename(file.filename or "file")
    ext = os.path.splitext(name)[1].lower()
    if ext == ".safetensors":
        return {"lora": await _lora_upload(file, pid=pid)}
    kind = security.kind_for_ext(ext)
    if not kind:
        err(415, f"סוג קובץ לא נתמך: {ext or 'ללא סיומת'}")
    limit = int(config.load_settings()["uploads"]["max_mb"]) * 1024 * 1024
    sub = {"image": "refs", "video": "media", "audio": "audio", "text": "media"}[kind]
    d = projects.assets_dir(pid, sub)
    stem, e = os.path.splitext(name)
    dst = security.safe_join(d, name)
    i = 1
    while dst.exists():
        dst = security.safe_join(d, f"{stem}-{i}{e}")
        i += 1
    total = 0
    fd = os.open(str(dst), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    try:
        with os.fdopen(fd, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise OverflowError
                f.write(chunk)
    except OverflowError:
        dst.unlink(missing_ok=True)
        security.audit("user", "upload.too_large", name, {"limit_mb": limit // 1048576}, ok=False)
        err(413, f"הקובץ גדול מהמגבלה ({limit // 1048576}MB). אפשר לשנות בהגדרות.")
    meta: Dict[str, Any] = {"size": total}
    thumb = None
    if kind in ("image", "video", "audio"):
        try:
            meta.update(media.probe(dst))
        except tools.ToolError as ex:
            dst.unlink(missing_ok=True)
            err(422, f"הקובץ לא נקרא כ{ {'image': 'תמונה', 'video': 'וידאו', 'audio': 'אודיו'}[kind]}: {ex}")
        if kind == "image" and not meta.get("width"):
            dst.unlink(missing_ok=True)
            err(422, "התמונה לא נקראה")
        if kind == "video" and not meta.get("has_video"):
            dst.unlink(missing_ok=True)
            err(422, "אין ערוץ וידאו בקובץ")
        if kind == "audio" and not meta.get("has_audio"):
            dst.unlink(missing_ok=True)
            err(422, "אין ערוץ אודיו בקובץ")
        try:
            tdir = projects.assets_dir(pid, "thumbs")
            tp = tdir / (dst.stem + "_thumb.jpg")
            if kind == "image":
                media.image_thumb(dst, tp)
                thumb = str(tp.relative_to(projects.project_dir(pid)))
            elif kind == "video":
                media.frame_at(dst, min(1.0, (meta.get("duration") or 0) / 3), tp)
                thumb = str(tp.relative_to(projects.project_dir(pid)))
        except tools.ToolError:
            pass
    rel = str(dst.relative_to(projects.project_dir(pid)))

    created: Dict[str, str] = {}

    def mut(doc):
        a = projects.add_asset(doc, rel, kind, name, "upload", meta)
        created["id"] = a["id"]
        a["thumb"] = thumb
        r_role = role
        if r_role == "auto":
            r_role = {"image": "style", "audio": "song", "video": "footage"}.get(kind, "")
            if kind == "video":
                a["auto_role"] = True   # footage or inspiration: the producer decides from the request
        if kind == "image":
            doc["references"].append({"id": db.new_id("r_"), "asset_id": a["id"], "role": r_role if r_role in REF_ROLES
                                      else "style", "match": {}, "avoid": "", "notes": "", "shot_ids": [],
                                      "used_visually": False, "created": db.now(),
                                      **({"auto_role": True} if role == "auto" else {})})
        if kind == "video" and r_role == "reference":
            # inspiration only: measured for pace and look, never cut into the film
            a["origin"] = "reference"
            doc["reference_video"] = {"asset_id": a["id"], "analysis": None}
        if kind == "audio" and r_role in ("song", "soundtrack"):
            doc["music"] = {**(doc.get("music") or {}), "asset_id": a["id"], "analysis": None,
                            "map": [], "kind": "song"}
        if kind == "audio" and r_role in ("vo", "sfx"):
            tl = doc.get("timeline")
            if tl is not None:
                tl.setdefault("audio", []).append({"id": db.new_id("a_"), "asset_id": a["id"], "role": r_role,
                                                   "start": 0.0, "in": 0.0, "dur": meta.get("duration") or 1,
                                                   "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0})
    doc = projects.mutate(pid, mut, f"העלאה: {name}", "user")
    aid = created.get("id")
    security.audit("user", "upload", name, {"bytes": total, "kind": kind})
    return {"asset_id": aid, "kind": kind, "meta": meta, "project": doc}


@app.post("/api/connections/h3/autodetect")
def h3_autodetect():
    """Fill the H3 settings from the mlx-serve binary and the model pack found in their usual places."""
    found = h3_adapter.discover()
    missing = [k for k, v in found.items() if not v]
    if missing:
        return {"ok": False, "found": found, "error": "לא נמצאו: " + ", ".join(missing)}
    config.save_settings({"h3": found})
    security.audit("user", "settings.update", "h3", {"autodetect": True})
    return {"found": found, **h3_adapter.test_connection()}


@app.post("/api/connections/ltx/autodetect")
def ltx_autodetect():
    """Fill the LTX settings from the CLI and the weights found in their usual places (no downloads)."""
    found = ltx_adapter.discover()
    missing = [k for k, v in found.items() if not v]
    if missing:
        return {"ok": False, "found": found, "error": "לא נמצאו: " + ", ".join(missing)}
    config.save_settings({"ltx": found})
    security.audit("user", "settings.update", "ltx", {"autodetect": True})
    return {"found": found, **ltx_adapter.test_connection()}


class TurboImport(BaseModel):
    ids: List[str]


@app.get("/api/turbomlx/history")
def turbomlx_history():
    return {"folder": str(turbomlx.HISTORY_DIR), "items": turbomlx.history()}


@app.get("/api/turbomlx/poster/{item_id}")
def turbomlx_poster(item_id: str):
    it = next((i for i in turbomlx.history() if i["id"] == item_id and i["poster"]), None)
    if not it:
        err(404, "לא נמצא")
    p = turbomlx.path_of({"file": it["poster"]})
    if not p.is_file():
        err(404, "לא נמצא")
    return FileResponse(str(p))


@app.post("/api/projects/{pid}/turbomlx/import")
def turbomlx_import(pid: str, body: TurboImport):
    """Copy clips from Turbo MLX History into the project as footage (the originals stay in place)."""
    projects.get(pid)
    items = {i["id"]: i for i in turbomlx.history()}
    if not body.ids or any(i not in items for i in body.ids):
        err(404, "פריט לא נמצא בהיסטוריה של Turbo MLX")
    added: List[Dict[str, Any]] = []
    for iid in body.ids:
        it = items[iid]
        src = turbomlx.path_of(it)
        name = security.sanitize_filename("turbomlx-" + src.name)
        kind = security.kind_for_ext(os.path.splitext(name)[1].lower())
        if kind not in ("video", "image"):
            added.append({"id": iid, "skipped": "סוג קובץ לא נתמך"})
            continue
        dst = security.safe_join(projects.assets_dir(pid, "media" if kind == "video" else "refs"), name)
        if dst.exists():
            added.append({"id": iid, "skipped": "כבר יובא"})
            continue
        shutil.copy2(src, dst)
        try:
            meta: Dict[str, Any] = {"size": dst.stat().st_size, **media.probe(dst)}
        except tools.ToolError as ex:
            dst.unlink(missing_ok=True)
            err(422, f"הקובץ {src.name} לא נקרא: {ex}")
        meta["source"] = {"app": "Turbo MLX", "history_id": iid, "model": it["model"], "prompt": it["prompt"],
                          "seed": it["seed"], "created": it["created"]}
        thumb = None
        try:
            tp = projects.assets_dir(pid, "thumbs") / (dst.stem + "_thumb.jpg")
            if kind == "video":
                media.frame_at(dst, min(1.0, (meta.get("duration") or 0) / 3), tp)
            else:
                media.image_thumb(dst, tp)
            thumb = str(tp.relative_to(projects.project_dir(pid)))
        except tools.ToolError:
            pass
        rel = str(dst.relative_to(projects.project_dir(pid)))
        label = f"Turbo MLX · {it['model']}"

        def mut(doc, rel=rel, kind=kind, name=name, meta=meta, thumb=thumb, label=label, iid=iid):
            a = projects.add_asset(doc, rel, kind, name, "upload", meta, label=label)
            a["thumb"] = thumb
            if kind == "image":
                doc["references"].append({"id": db.new_id("r_"), "asset_id": a["id"], "role": "style", "match": {},
                                          "avoid": "", "notes": "", "shot_ids": [], "used_visually": False,
                                          "created": db.now()})
            added.append({"id": iid, "asset_id": a["id"], "file": name})
        projects.mutate(pid, mut, f"ייבוא מ־Turbo MLX: {name}", "user")
        security.audit("user", "turbomlx.import", name, {"history_id": iid})
    return {"imported": added, "project": projects.get(pid)}


# ---------------------------------------------------------------- web generation (free sites, tracked as takes)

class WebReqIn(BaseModel):
    shot_id: str
    provider: str
    kind: str
    prompt: str = ""
    settings: Dict[str, Any] = {}
    input_asset: Optional[str] = None
    confirm_exposure: bool = False


class WebUpdIn(BaseModel):
    state: Optional[str] = None
    external_id: Optional[str] = None
    error_kind: Optional[str] = None
    note: Optional[str] = None


class WebImportIn(BaseModel):
    path: str
    model: Optional[str] = None


@app.get("/api/web/providers")
def web_providers():
    return {"providers": webgen.providers(), "states": webgen.STATES, "inbox": str(webgen.inbox_dir())}


@app.post("/api/web/providers")
def web_provider_save(body: Dict[str, Any] = Body(...)):
    """Add a site to the web agent, or change one."""
    try:
        return webgen.save_provider(body)
    except ValueError as e:
        err(400, str(e))


@app.delete("/api/web/providers/{prov_id}")
def web_provider_delete(prov_id: str):
    webgen.delete_provider(prov_id)
    return {"providers": webgen.providers()}


@app.get("/api/web/queue")
def web_queue():
    """What the web agent (Claude Code on this Mac) can work on now, across projects."""
    return {"requests": webgen.agent_queue()}


@app.get("/api/projects/{pid}/web/requests")
def web_requests(pid: str):
    projects.get(pid)
    return {"requests": [{**r, "advice": webgen.advice(r)} for r in webgen.list_requests(pid)]}


@app.post("/api/projects/{pid}/web/requests")
def web_request_new(pid: str, body: WebReqIn):
    try:
        return webgen.create(pid, body.shot_id, body.provider, body.kind, body.prompt, body.settings,
                             body.input_asset, body.confirm_exposure)
    except PermissionError as e:
        raise HTTPException(status_code=409, detail={"needs_confirm": True, **json.loads(str(e))})
    except KeyError as e:
        err(404, f"לא נמצא: {e}")
    except ValueError as e:
        err(400, str(e))


def _web_req(pid: str, rid: str) -> Dict[str, Any]:
    r = webgen.get(rid)
    if not r or r["project_id"] != pid:
        err(404, "בקשה לא נמצאה")
    return r


@app.patch("/api/projects/{pid}/web/requests/{rid}")
def web_request_update(pid: str, rid: str, body: WebUpdIn):
    _web_req(pid, rid)
    try:
        r = webgen.update(rid, body.state, body.external_id, body.error_kind, body.note)
    except ValueError as e:
        err(409, str(e))
    return {**r, "advice": webgen.advice(r)}


@app.post("/api/projects/{pid}/web/requests/{rid}/import")
def web_request_import(pid: str, rid: str, body: WebImportIn):
    _web_req(pid, rid)
    try:
        return webgen.import_file(rid, Path(os.path.expanduser(body.path)), body.model)
    except ValueError as e:
        err(422, str(e))
    except KeyError as e:
        err(404, f"לא נמצא: {e}")


@app.post("/api/projects/{pid}/web/requests/{rid}/upload")
async def web_request_upload(pid: str, rid: str, file: UploadFile = File(...)):
    """Manual import from the screen: the file the user downloaded from the site."""
    _web_req(pid, rid)
    name = security.sanitize_filename(f"{rid}-" + (file.filename or "upload.bin"))
    dst = security.safe_join(webgen.inbox_dir(), name)
    with open(dst, "wb") as f:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    try:
        return webgen.import_file(rid, dst)
    except ValueError as e:
        dst.unlink(missing_ok=True)
        err(422, str(e))


@app.get("/api/data/{path:path}")
def data_file(path: str):
    if not path.startswith("projects/"):
        err(403, "גישה רק לקבצי פרויקטים")
    p = security.safe_join(config.DATA_DIR, path)
    if not p.is_file():
        err(404, "קובץ לא נמצא")
    return FileResponse(str(p))


# ---------------------------------------------------------------- references

@app.post("/api/projects/{pid}/references/{rid}/compare")
def ref_compare(pid: str, rid: str):
    doc = projects.get(pid)
    ref = projects.find(doc, "references", rid)
    rows = []
    labels = {"color": "צבע", "lighting": "תאורה", "angle": "זווית", "composition": "קומפוזיציה", "pace": "קצב",
              "character": "מראה דמות"}
    for k, lab in labels.items():
        if ref.get("match", {}).get(k):
            rows.append({"attribute": lab, "how": {
                "color": "פלטת הצבע של הרפרנס נכנסת לשדה color בפרומפט ולהשוואת צבע בעריכה",
                "lighting": "שוטים מקושרים מקבלים 'Match lighting reference' בשדה התאורה",
                "angle": "זווית המצלמה בשוטים המקושרים תואמת לרפרנס",
                "composition": "חלוקת הפריים והמיקום של הנושא לפי הרפרנס",
                "pace": "משכי שוטים/קצב חיתוך לפי הרפרנס",
                "character": "פרטי הדמות הקבועים נעולים בדף הדמות"}[k],
                         "different": ref.get("avoid") or "—"})
    asset = projects.find(doc, "assets", ref["asset_id"])
    meta = asset.get("meta") or {}
    stats = None
    try:
        stats = media.luma_stats(projects.asset_path(pid, asset), 0, 0.1) if asset["type"] == "image" else None
    except Exception:
        stats = None
    return {"rows": rows, "measured": {"width": meta.get("width"), "height": meta.get("height"), **(stats or {})},
            "used_visually": ref.get("used_visually", False),
            "usage_he": "שימוש חזותי בפועל (נשלח כקלט תמונה למודל)" if ref.get("used_visually") else
            "שימוש כתיאור טקסטואלי בלבד — אף מודל לא קיבל את התמונה עצמה"}


# ---------------------------------------------------------------- prompts

class PromptReq(BaseModel):
    profile: Optional[str] = None
    locked_words: Optional[List[str]] = None


@app.post("/api/projects/{pid}/shots/{sid}/prompt")
def make_prompt(pid: str, sid: str, body: PromptReq):
    def mut(d):
        s = projects.find(d, "shots", sid)
        if s.get("locked"):
            raise projects.Conflict(f"{sid} נעול")
        if body.profile:
            if body.profile not in planner.MODEL_PROFILES:
                raise ValueError("פרופיל מודל לא מוכר")
            s["model_target"] = body.profile
        old = s.get("prompt")
        if body.locked_words is not None and old is not None:
            old["locked_words"] = body.locked_words
        p = planner.build_prompt(d, s, s.get("model_target") or "generic-video")
        hist = ((old or {}).get("history") or []) + ([{k: v for k, v in old.items() if k != "history"}] if old else [])
        p["history"] = hist[-30:]
        p["version"] = len(p["history"]) + 1
        p["reason_he"] = "החלפת מודל יעד" if body.profile else "יצירה מחדש"
        s["prompt"] = p
    return projects.mutate(pid, mut, f"פרומפט {sid}", "user")


class PromptEdit(BaseModel):
    main: str
    reason: str = ""


@app.post("/api/projects/{pid}/shots/{sid}/prompt/edit")
def edit_prompt(pid: str, sid: str, body: PromptEdit):
    def mut(d):
        s = projects.find(d, "shots", sid)
        if s.get("locked"):
            raise projects.Conflict(f"{sid} נעול")
        old = s.get("prompt") or {}
        missing = [w for w in old.get("locked_words") or [] if w.lower() not in body.main.lower()]
        if missing:
            raise ValueError("חסרות מילים נעולות: " + ", ".join(missing))
        hist = (old.get("history") or []) + [{k: v for k, v in old.items() if k != "history"}]
        new = dict(old)
        new.update({"main": body.main, "history": hist[-30:], "version": len(hist) + 1,
                    "reason_he": body.reason or "עריכה ידנית", "source": "user", "created": db.now()})
        s["prompt"] = new
    return projects.mutate(pid, mut, f"עריכת פרומפט {sid}", "user")


@app.post("/api/projects/{pid}/shots/{sid}/prompt/restore/{v}")
def restore_prompt(pid: str, sid: str, v: int):
    def mut(d):
        s = projects.find(d, "shots", sid)
        if s.get("locked"):
            raise projects.Conflict(f"{sid} נעול")
        old = s.get("prompt") or {}
        hist = old.get("history") or []
        target = next((h for h in hist if h.get("version") == v), None)
        if not target:
            raise ValueError("גרסה לא קיימת")
        new = dict(target)
        new["history"] = (hist + [{k: x for k, x in old.items() if k != "history"}])[-30:]
        new["version"] = len(new["history"]) + 1
        new["reason_he"] = f"שחזור גרסה {v}"
        s["prompt"] = new
    return projects.mutate(pid, mut, f"שחזור פרומפט {sid} v{v}", "user")


@app.get("/api/models/profiles")
def profiles():
    return planner.MODEL_PROFILES


# ---------------------------------------------------------------- shot actions

class ShotAction(BaseModel):
    action: str
    engine: Optional[str] = None
    take_id: Optional[str] = None
    count: int = 2
    seed: Optional[int] = None
    ab_variable: Optional[str] = None
    params: Dict[str, Any] = {}


@app.get("/api/projects/{pid}/shots/rendering")
def shots_rendering(pid: str):
    projects.get(pid)
    return pipeline.rendering_shots(pid)


@app.get("/api/projects/{pid}/shots/stale")
def shots_stale(pid: str):
    """Shots whose selected take (or timeline clip) is older than the shot's current inputs."""
    return editor.stale_report(projects.get(pid))


@app.post("/api/projects/{pid}/shots/{sid}/action")
def shot_action(pid: str, sid: str, body: ShotAction):
    doc = projects.get(pid)
    shot = projects.find(doc, "shots", sid)
    a = body.action
    if a in ("render", "alternatives", "ab_test") and shot.get("locked"):
        err(409, f"{sid} נעול — לא שולחים לעיבוד שוט נעול")
    if a == "render":
        eng = body.engine or config.load_settings().get("video_engine") or ""
        if eng == "auto":
            eng = orchestrator._pick_engine(doc)[0]
        if eng not in pipeline.ENGINES:
            err(400, "בחר מנוע: demo / footage / comfyui / ltx / h3 / mlx")
        if eng == "comfyui" and not (comfy.test_connection()["ok"] or comfylaunch.can_launch()):
            err(503, "ComfyUI לא זמין")
        if eng == "ltx" and not ltx_adapter.test_connection()["ok"]:
            err(503, "LTX לא מחובר")
        if eng == "h3" and not h3_adapter.test_connection()["ok"]:
            err(503, "MiniMax H3 לא מחובר")
        # a second click (or a second agent) while this shot already waits or renders must not start a second render
        busy = pipeline.active_render(pid, sid)
        if busy:
            return {"job_id": busy["id"], "already": True, "status": busy["status"],
                    "note_he": f"{sid} כבר {'ברינדור' if busy['status'] == 'running' else 'בתור'} — לא נשלח שוב"}
        jid = jobs.enqueue(pid, "render_take", f"טייק {sid} ({eng})",
                           {"shot_id": sid, "engine": eng, "seed": body.seed, "workflow_id": doc.get("workflow_id"),
                            **{k: v for k, v in body.params.items() if k in ("fail_times",)}},
                           heavy=eng in ("comfyui", "mlx", "ltx", "h3", "demo"))
        return {"job_id": jid}
    if a == "alternatives":
        def mut(d):
            s = projects.find(d, "shots", sid)
            base = planner.build_prompt(d, s, s.get("model_target") or "generic-video")
            alts = list(base["variants"])
            alts.append({"name": "קצב איטי", "text": base["main"] + " Slow, deliberate motion, longer hold.",
                         "why_he": "אותו מפרט, הדגשת קצב איטי"})
            s.setdefault("alternatives", []).append({"created": db.now(), "variants": alts[: max(2, body.count + 1)]})
        return projects.mutate(pid, mut, f"חלופות ל־{sid}", "user")
    if a == "ab_test":
        if body.engine not in ("comfyui", "mlx", "ltx", "h3"):
            err(400, "מבחן A/B אפשרי רק עם מנוע רנדר אמיתי שתומך ב־Seed קבוע (ComfyUI ממופה, LTX או MLX)")
        seed = body.seed or 1234
        var = body.ab_variable or "prompt_variant"
        j1 = jobs.enqueue(pid, "render_take", f"A/B {sid} A", {"shot_id": sid, "engine": body.engine, "seed": seed,
                                                                "ab": "A", "ab_variable": var}, heavy=True)
        j2 = jobs.enqueue(pid, "render_take", f"A/B {sid} B", {"shot_id": sid, "engine": body.engine, "seed": seed,
                                                                "ab": "B", "ab_variable": var}, heavy=True)
        return {"jobs": [j1, j2], "note_he": f"שינוי אחד בלבד: {var}; Seed קבוע {seed}"}
    if a == "replace_take":
        if shot.get("locked"):
            err(409, f"{sid} נעול")
        t = projects.find(doc, "takes", body.take_id)
        if t["shot_id"] != sid:
            err(400, "הטייק לא שייך לשוט")

        def mut(d):
            s = projects.find(d, "shots", sid)
            s["selected_take"] = body.take_id
            s["selection_reason"] = "נבחר ידנית"
            s["status"] = "take_selected"
            tk = projects.find(d, "takes", body.take_id)
            # choosing a take that QC left for human review is that review; a rejected take stays rejected
            if (tk.get("qc") or {}).get("verdict") == "needs_review":
                tk["user_approved"] = True
                s["selection_reason"] = "נבחר ואושר ידנית (הבקרה ביקשה מבט אנושי)"
        return projects.mutate(pid, mut, f"החלפת טייק {sid}", "user")
    if a in ("lock", "unlock"):
        return projects.mutate(pid, lambda d: projects.update_item(d, "shots", sid, {"locked": a == "lock"}),
                               f"{'נעילת' if a == 'lock' else 'ביטול נעילת'} {sid}", "user")
    err(400, "פעולה לא מוכרת")


# ---------------------------------------------------------------- chat / orchestration

class ChatIn(BaseModel):
    text: str = ""
    asset_ids: List[str] = []


@app.get("/api/projects/{pid}/messages")
def get_messages(pid: str):
    return orchestrator.messages(pid)


@app.post("/api/projects/{pid}/chat")
def chat(pid: str, body: ChatIn):
    projects.get(pid)
    if not body.text.strip() and not body.asset_ids:
        err(400, "הודעה ריקה")
    return orchestrator.handle_chat(pid, body.text.strip()[:4000], body.asset_ids[:200])


@app.post("/api/projects/{pid}/messages/{mid}/apply")
def apply_proposal(pid: str, mid: int):
    return orchestrator.apply_proposal(pid, mid)


@app.post("/api/projects/{pid}/plan")
def plan_template(pid: str, body: Dict[str, Any]):
    req = planner.parse_request(body.get("text", ""))
    return orchestrator.plan(pid, {**req, "intent": "plan"}, force_template=bool(body.get("force_template")))


@app.get("/api/projects/{pid}/activity")
def project_activity(pid: str):
    """The production on one time line: a lane per agent, the stages, and the percent until it is ready."""
    return activity.timeline(pid)


@app.post("/api/projects/{pid}/prompts/regenerate")
def regen_prompts(pid: str):
    orchestrator.regenerate_prompts(pid)
    return projects.get(pid)


@app.get("/api/projects/{pid}/runs")
def runs(pid: str):
    rs = db.q("SELECT * FROM runs WHERE project_id=? ORDER BY created DESC LIMIT 30", (pid,))
    for r in rs:
        r["plan"] = db.jload(r["plan"], [])
        r["tasks"] = db.q("SELECT * FROM tasks WHERE run_id=? ORDER BY created", (r["id"],))
        for t in r["tasks"]:
            t["output"] = db.jload(t["output"], None)
            t["input"] = db.jload(t["input"], None)
        r["handoffs"] = db.q("SELECT * FROM handoffs WHERE run_id=? ORDER BY created", (r["id"],))
        for h in r["handoffs"]:
            h["files"] = db.jload(h["files"], [])
    return rs


# ---------------------------------------------------------------- agents

@app.get("/api/agents")
def agents_list():
    return {"agents": orchestrator.list_agents(), "tools": orchestrator.TOOL_CATALOG,
            "limits": {"max_depth": orchestrator.MAX_DEPTH, "max_tasks": orchestrator.MAX_TASKS}}


@app.post("/api/agents")
def agent_create(body: Dict[str, Any]):
    return orchestrator.save_agent(None, body)


@app.patch("/api/agents/{aid}")
def agent_update(aid: str, body: Dict[str, Any]):
    cur = orchestrator.get_agent(aid)
    if not cur:
        err(404, "סוכן לא נמצא")
    return orchestrator.save_agent(aid, {**cur, **body})


@app.post("/api/agents/{aid}/duplicate")
def agent_dup(aid: str):
    cur = orchestrator.get_agent(aid)
    if not cur:
        err(404, "סוכן לא נמצא")
    return orchestrator.save_agent(None, {**cur, "name": cur["name"] + " (עותק)"})


@app.post("/api/agents/{aid}/delete")
def agent_delete(aid: str, body: Confirm):
    r = db.q1("SELECT builtin FROM agents WHERE id=?", (aid,))
    if not r:
        err(404, "סוכן לא נמצא")
    if r["builtin"]:
        err(400, "סוכן מובנה אפשר רק להשבית")
    if not body.confirm:
        err(400, "נדרש אישור")
    db.x("DELETE FROM agents WHERE id=?", (aid,))
    return {"ok": True}


# ---------------------------------------------------------------- music / video analysis

class AssetRef(BaseModel):
    asset_id: str
    threshold: float = 0.3


@app.post("/api/projects/{pid}/music/analyze")
def music_analyze(pid: str, body: AssetRef):
    doc = projects.get(pid)
    a = projects.find(doc, "assets", body.asset_id)
    if a["type"] not in ("audio", "video"):
        err(400, "נדרש קובץ אודיו")

    def mut(d):
        d["music"] = {**(d.get("music") or {}), "asset_id": a["id"]}
    projects.mutate(pid, mut, "בחירת שיר", "user")
    return {"job_id": jobs.enqueue(pid, "analyze_audio", f"ניתוח {a['filename']}", {"asset_id": a["id"]})}


class MusicGen(BaseModel):
    prompt: str
    lyrics: str = ""
    duration: float = 30
    seed: Optional[int] = None
    replace: bool = False


class PhotoVideoReq(BaseModel):
    asset_id: str
    person: Optional[int] = None
    prompt: str = ""
    engine: Optional[str] = None
    job_params: Dict[str, Any] = {}
    draft: bool = False      # fast draft: LTX first, any shot upgraded to Wan 2.2 afterwards
    angles: bool = True      # a new camera angle for the second shot, when a Multiple-Angles LoRA is available


@app.get("/api/photo-video/options")
def photo_video_options():
    """What the one-photo screen can offer before it starts: fast draft (LTX + Wan) and the new camera angle."""
    from . import ltx_adapter
    return {"draft": bool(ltx_adapter.test_connection().get("ok") and photo_video.video_workflow()),
            "angles": photo_video.angle_status()}


@app.post("/api/projects/{pid}/photo-video/check")
def photo_video_check(pid: str, body: Dict[str, Any]):
    """The uploaded picture: size, sharpness and the people in it (local vision model only)."""
    try:
        return photo_video.check(pid, str(body.get("asset_id") or ""))
    except photo_video.PhotoError as e:
        err(400, str(e))


@app.post("/api/projects/{pid}/photo-video")
def photo_video_start(pid: str, body: PhotoVideoReq):
    """One photo -> two 9:16 shots cut from it -> the usual production (render, check, edit, export)."""
    try:
        photo_video.start(pid, body.asset_id, person=body.person, prompt=body.prompt, engine=body.engine,
                          job_params={k: v for k, v in body.job_params.items() if k in ("S01", "S02")},
                          draft=body.draft, angles=body.angles)
    except (photo_video.PhotoError, ValueError) as e:
        err(409 if "כבר" in str(e) else 400, str(e))
    return photo_video.status(pid)


@app.get("/api/projects/{pid}/photo-video")
def photo_video_status(pid: str):
    return photo_video.status(pid)


@app.post("/api/projects/{pid}/photo-video/redo/{sid}")
def photo_video_redo(pid: str, sid: str):
    """Make one shot again; the other keeps its take; the film is exported again."""
    try:
        return photo_video.redo_shot(pid, sid)
    except photo_video.PhotoError as e:
        err(409, str(e))


@app.post("/api/projects/{pid}/photo-video/fix/{sid}")
def photo_video_fix(pid: str, sid: str, body: Dict[str, Any] = Body(...)):
    """Draw only seconds start..end of the shot again (LTX retake); the rest of the take stays."""
    try:
        return photo_video.fix_segment(pid, sid, float(body.get("start", 0)), float(body.get("end", 0)))
    except (photo_video.PhotoError, ValueError, TypeError) as e:
        err(409, str(e))


@app.post("/api/projects/{pid}/photo-video/upgrade/{sid}")
def photo_video_upgrade(pid: str, sid: str):
    """Fast draft: make this one shot again with Wan 2.2 from the same start frame (the draft take stays)."""
    try:
        return photo_video.upgrade_shot(pid, sid)
    except photo_video.PhotoError as e:
        err(409, str(e))


@app.post("/api/projects/{pid}/photo-video/keep/{sid}")
def photo_video_keep(pid: str, sid: str):
    """Keep a shot the checks flagged as it is (the alert goes away; nothing is rendered or deleted)."""
    try:
        return photo_video.keep_shot(pid, sid)
    except photo_video.PhotoError as e:
        err(409, str(e))


@app.get("/api/music/engine")
def music_engine():
    """Is ACE-Step ready in MLX-Serve? (the server the H3 engine uses)"""
    try:
        up = h3_adapter._up()
        model = h3_adapter.music_model() if up else ""
    except Exception:  # noqa: BLE001
        up, model = False, ""
    return {"ok": bool(model) or (not up and h3_adapter.can_launch()), "running": up, "model": model,
            "max_s": h3_adapter.MUSIC_MAX_S}


@app.post("/api/projects/{pid}/music/generate")
def music_generate(pid: str, body: MusicGen):
    projects.get(pid)
    if not body.prompt.strip():
        err(400, "תאר את הסגנון: כלים, קצב, מצב רוח")
    jid = jobs.enqueue(pid, "music_generate", "מוזיקה חדשה (ACE-Step)",
                       {"prompt": body.prompt.strip(), "lyrics": body.lyrics.strip(),
                        "duration": max(5.0, min(float(h3_adapter.MUSIC_MAX_S), body.duration)),
                        "seed": body.seed, "replace": body.replace, "engine": "ace"}, heavy=True, max_attempts=2)
    return {"job_id": jid}


@app.post("/api/projects/{pid}/music/board")
def music_board(pid: str, body: Dict[str, Any]):
    doc = projects.get(pid)
    if not (doc.get("music") or {}).get("analysis"):
        err(400, "אין ניתוח שיר")
    return orchestrator.plan(pid, {"intent": "plan", "raw": "מפת בימוי לפי השיר", "from_music": True,
                                   "shots": body.get("min_shots", 5)})


@app.post("/api/projects/{pid}/video/analyze")
def video_analyze(pid: str, body: AssetRef):
    doc = projects.get(pid)
    a = projects.find(doc, "assets", body.asset_id)
    if a["type"] != "video":
        err(400, "נדרש קובץ וידאו")
    return {"job_id": jobs.enqueue(pid, "analyze_video", f"ניתוח {a['filename']}",
                                   {"asset_id": a["id"], "threshold": body.threshold})}


# ---------------------------------------------------------------- talking shorts (speech to camera)

@app.get("/api/speech")
def speech_info():
    return {"status": speech.status(), "engines": speech.engines(), "defaults": speech.DEFAULTS}


class SpeechSelect(BaseModel):
    python: str
    engine: str
    model: str


@app.post("/api/speech/select")
def speech_select(body: SpeechSelect):
    found = speech.engines()
    e = next((x for x in found if x["python"] == body.python and x["engine"] == body.engine), None)
    if not e or body.model not in [m["path"] for m in e["models"]]:
        err(400, "אפשר לבחור רק מנוע ומודל תמלול שנמצאו בבדיקה (לא מורידים כלום מכאן)")
    label = f"{'faster-whisper' if e['engine'] == 'faster' else 'mlx-whisper'} {e['version']} · {e['label']}"
    s = config.save_settings({"speech": {"python": e["python"], "engine": e["engine"], "model": body.model,
                                         "label": label, "language": "he"}})
    security.audit("user", "speech.select", label)
    return s["speech"]


class TalkingIn(BaseModel):
    asset_id: str
    options: Dict[str, Any] = {}


@app.post("/api/projects/{pid}/talking")
def talking_start(pid: str, body: TalkingIn):
    doc = projects.get(pid)
    a = projects.find(doc, "assets", body.asset_id)
    if a["type"] != "video":
        err(400, "נדרש סרטון")
    o = {k: v for k, v in body.options.items() if k in speech.DEFAULTS}
    if o.get("aspect", "9:16") not in speech.ASPECTS or o.get("fill", "blur") not in ("blur", "crop", "pad"):
        err(400, "יחס או מילוי לא מוכרים")
    if any(j["type"] == "talking_short" and j["status"] in ("queued", "running") for j in jobs.list_jobs(pid)):
        err(409, "שורט מדבר כבר בעבודה בפרויקט הזה")
    jid = jobs.enqueue(pid, "talking_short", f"שורט מדבר מ־{a['filename']}", {"asset_id": a["id"], "options": o},
                       heavy=True)
    return {"job_id": jid}


# ---------------------------------------------------------------- visual look (pre-production pictures)

class LookGen(BaseModel):
    engine: str
    workflow_id: Optional[str] = None
    item_ids: Optional[List[str]] = None
    again: bool = False


class LookItemIn(BaseModel):
    kind: str
    name: str
    description: str = ""
    prompt_en: str = ""


class LookPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    prompt_en: Optional[str] = None
    approved: Optional[bool] = None
    asset_id: Optional[str] = None


@app.get("/api/lookbook/engines")
def look_engines():
    return {"engines": lookbook.engines()}


@app.post("/api/projects/{pid}/lookbook/sync")
def look_sync(pid: str, body: Dict[str, Any]):
    return orchestrator.refresh_look(pid, bool(body.get("llm")))


@app.post("/api/projects/{pid}/lookbook/generate")
def look_generate(pid: str, body: LookGen):
    eng = next((e for e in lookbook.engines() if e["id"] == body.engine
                and (body.engine != "comfyui" or e.get("workflow_id") == body.workflow_id)), None)
    if not eng:
        err(400, "מנוע התמונה לא זמין. חבר MLX או ייבא workflow של תמונה ב־ComfyUI במסך ״חיבורים״.")
    projects.mutate(pid, lambda d: lookbook.sync(d) and None, "לוק: סנכרון מהתוכנית", "user")
    ids = lookbook.enqueue_missing(pid, eng, item_ids=body.item_ids, again=body.again)
    security.audit("user", "look.generate", pid, {"engine": body.engine, "jobs": len(ids)})
    return {"job_ids": ids, "engine": eng}


@app.get("/api/projects/{pid}/lookbook/compare")
def look_compare(pid: str):
    doc = projects.get(pid)
    ok, why = lookbook.vision_ready()
    return {"characters": lookbook.compare(doc), "vision": ok, "vision_why": why,
            "min_identity": int((config.load_settings().get("look") or {}).get("min_identity", 7))}


@app.post("/api/projects/{pid}/lookbook/items")
def look_add(pid: str, body: LookItemIn):
    if body.kind not in ("character", "location", "prop"):
        err(400, "סוג לא מוכר")
    name = body.name.strip()[:80]
    if not name:
        err(400, "חסר שם")
    it = lookbook._new_item(body.kind, name, body.description.strip()[:800], body.prompt_en.strip()[:800],
                            source="user")
    it["edited"] = True
    projects.mutate(pid, lambda d: d.setdefault("lookbook", []).append(it), f"לוק: נוסף {name}", "user")
    return it


@app.patch("/api/projects/{pid}/lookbook/{iid}")
def look_patch(pid: str, iid: str, body: LookPatch):
    out = {"note": ""}

    def mut(d):
        it = next((i for i in d.get("lookbook", []) if i["id"] == iid), None)
        if not it:
            raise projects.NotFound(iid)
        for k, lim in (("name", 80), ("description", 800), ("prompt_en", 800)):
            v = getattr(body, k)
            if v is not None:
                it[k] = v.strip()[:lim]
                it["edited"] = True
        if body.asset_id is not None or body.approved is not None:
            try:
                out["note"] = lookbook.approve(d, iid, body.asset_id or None,
                                               it.get("approved") if body.approved is None else body.approved)
            except ValueError as e:
                err(400, str(e))
    doc = projects.mutate(pid, mut, "לוק: עדכון", "user")
    return {"item": next(i for i in doc["lookbook"] if i["id"] == iid), "note": out["note"]}


@app.post("/api/projects/{pid}/lookbook/{iid}/delete")
def look_delete(pid: str, iid: str, body: Confirm):
    if not body.confirm:
        err(400, "מחיקה דורשת אישור מפורש")

    def mut(d):
        it = next((i for i in d.get("lookbook", []) if i["id"] == iid), None)
        if not it:
            raise projects.NotFound(iid)
        if it.get("ref"):
            err(409, "הכרטיס נוצר מהתוכנית (דמות/סצנה/שוט). שנה או מחק אותו שם.")
        d["lookbook"] = [i for i in d["lookbook"] if i["id"] != iid]
    projects.mutate(pid, mut, "לוק: הוסר כרטיס (התמונות נשארות במדיה)", "user")
    return {"ok": True}


# ---------------------------------------------------------------- best moments (many videos → best parts)

class MomentScan(BaseModel):
    seg_len: float = 3.0
    per_video: int = 3
    use_vision: bool = False
    asset_ids: List[str] = []


@app.post("/api/projects/{pid}/moments/scan")
def moments_scan(pid: str, body: MomentScan):
    doc = projects.get(pid)
    vids = [a for a in doc["assets"] if a["type"] == "video" and a.get("origin") == "upload"]
    if not vids:
        err(400, "לא הועלו סרטונים. גרור את הסרטונים לאזור ההעלאה (סוג: חומר וידאו) ונסה שוב.")
    if not 1.0 <= body.seg_len <= 10.0 or not 1 <= body.per_video <= 10:
        err(400, "אורך קטע 1–10 ש׳, מועמדים לסרטון 1–10")
    if any(j["type"] == "scan_moments" and j["status"] in ("queued", "running") for j in jobs.list_jobs(pid)):
        err(409, "סריקה כבר רצה לפרויקט הזה")
    jid = jobs.enqueue(pid, "scan_moments", f"סריקת רגעים ב־{len(body.asset_ids) or len(vids)} סרטונים",
                       body.model_dump(), heavy=True)
    return {"job_id": jid, "videos": len(body.asset_ids) or len(vids)}


class MomentStatus(BaseModel):
    ids: List[str]
    status: str


@app.post("/api/projects/{pid}/moments/status")
def moments_status(pid: str, body: MomentStatus):
    try:
        moments.set_status(pid, body.ids, body.status)
    except ValueError as e:
        err(400, str(e))
    return projects.get(pid).get("moments")


class MomentAuto(BaseModel):
    count: int = 0
    max_per_video: int = 2


@app.post("/api/projects/{pid}/moments/auto")
def moments_auto(pid: str, body: MomentAuto):
    try:
        r = moments.auto_select(pid, body.count or None, max(1, min(10, body.max_per_video)))
    except ValueError as e:
        err(400, str(e))
    return {**r, "moments": projects.get(pid).get("moments")}


class MomentBoard(BaseModel):
    order: str = "source"
    replace: bool = False
    title: str = ""
    transition: str = "auto"


@app.post("/api/projects/{pid}/moments/board")
def moments_board(pid: str, body: MomentBoard):
    if body.order not in ("source", "score") or body.transition not in ("auto", "cut", "soft", "flash", "dip", "slide"):
        err(400, "ערך לא חוקי")
    doc = projects.get(pid)
    music = doc.get("music") or {}
    if music.get("asset_id") and not music.get("analysis"):
        err(409, "יש שיר בפרויקט שעדיין לא נותח. לחץ ״נתח את השיר״ (טאב מוזיקה) ואז בנה שוב — כך החיתוכים יתאימו לשיר.")
    try:
        r = moments.build_board(pid, body.order, body.replace, body.title, body.transition)
    except PermissionError as e:
        err(409, str(e))
    except ValueError as e:
        err(400, str(e))
    return r


# ---------------------------------------------------------------- timeline / production

@app.post("/api/projects/{pid}/timeline/build")
def timeline_build(pid: str):
    doc = projects.get(pid)
    tl = editor.build_timeline(pid, doc)

    def mut(d):
        d["timeline"] = tl
    return projects.mutate(pid, mut, "בניית ציר זמן (עורך)", "agent:film_editor")


@app.post("/api/projects/{pid}/timeline/preview")
def timeline_preview(pid: str):
    if not projects.get(pid).get("timeline"):
        err(400, "אין ציר זמן")
    return {"job_id": jobs.enqueue(pid, "render_preview", "תצוגה קלה", {})}


class RenderReq(BaseModel):
    aspect: Optional[str] = None


@app.post("/api/projects/{pid}/timeline/render")
def timeline_render(pid: str, body: RenderReq):
    doc = projects.get(pid)
    tl = doc.get("timeline")
    if not tl:
        err(400, "אין ציר זמן")
    if body.aspect == "9:16" and tl.get("aspect") != "9:16":
        nr = [c["shot_id"] for c in tl["video"] if not c.get("reframe_reviewed")]
        if nr:
            err(409, "לא אושר מסגור אנכי לשוטים: " + ", ".join(nr))
    return {"job_id": jobs.enqueue(pid, "render_film", "ייצוא גרסה" + (" אנכית" if body.aspect == "9:16" else ""),
                                   {"aspect": body.aspect or tl.get("aspect")}, heavy=True)}


@app.post("/api/projects/{pid}/timeline/reframe-previews")
def reframe_previews(pid: str):
    doc = projects.get(pid)
    if not doc.get("timeline"):
        err(400, "אין ציר זמן")
    return editor.reframe_previews(pid, doc, doc["timeline"])


@app.post("/api/projects/{pid}/animatic")
def animatic(pid: str, body: Dict[str, Any]):
    return {"job_id": jobs.enqueue(pid, "animatic", "אנימטיק", {"use_clips": bool(body.get("use_clips"))})}


class ProduceReq(BaseModel):
    engine: str
    workflow_id: Optional[str] = None
    job_params: Dict[str, Any] = {}
    draft_of: Optional[str] = None   # draft mode: `engine` makes the draft, this engine the upgraded shots


@app.post("/api/projects/{pid}/produce")
def produce(pid: str, body: ProduceReq):
    opts: Dict[str, Any] = {"workflow_id": body.workflow_id, "job_params": body.job_params}
    if body.draft_of:
        if body.draft_of not in pipeline.ENGINES or body.draft_of in ("footage", body.engine):
            raise HTTPException(400, "מנוע האיכות של מצב הטיוטה לא תקין")
        opts.update({"draft": True, "quality_engine": body.draft_of})
    return pipeline.start(pid, body.engine, opts)


@app.post("/api/projects/{pid}/produce/stop")
def produce_stop(pid: str):
    pipeline.stop(pid)
    return projects.get(pid)["production"]


@app.get("/api/aistudio")
def aistudio_status(request: Request):
    st = aistudio.status()
    if st["running"]:
        threading.Thread(target=aistudio.remember, daemon=True).start()
    if getattr(request.state, "from_phone", False):
        # on the phone the AI studio is reached through Tailscale too, when the user turned that on
        rs = remote.status()
        st["url"] = rs.get("aistudio_url") or ""
        if not st["url"]:
            st["phone_note_he"] = "הסטודיו AI לא פתוח לטלפון. מפעילים במחשב: הגדרות ← גישה מהטלפון ← ״גם סטודיו AI״."
    return st


@app.get("/api/aistudio/gallery")
def aistudio_gallery(limit: int = 80):
    """The AI studio's own pictures and videos, to pick one as an attachment (read-only)."""
    r = aistudio.gallery(limit)
    security.audit("user", "aistudio.gallery", r.get("folder") or "", {"items": len(r["items"])})
    return r


@app.get("/api/aistudio/gallery/file")
def aistudio_gallery_file(name: str):
    try:
        p = aistudio.gallery_file(name)
    except security.PathError as e:
        err(400, str(e))
    return FileResponse(str(p))


@app.post("/api/aistudio/start")
def aistudio_start():
    return aistudio.start(config.LOGS_DIR)


class ImproveBody(BaseModel):
    text: str = ""
    aspect: str = ""
    duration: Optional[float] = None
    images: List[str] = []      # small JPEG/PNG/WebP made by the browser, base64; only for the local vision model
    adult: bool = False         # 🔞 fictional adult characters only, never with a picture


class UpgradeBody(BaseModel):
    shot_ids: List[str]


@app.post("/api/projects/{pid}/produce/upgrade")
def produce_upgrade(pid: str, body: UpgradeBody):
    projects.get(pid)
    try:
        return pipeline.upgrade(pid, [str(x)[:40] for x in body.shot_ids[:500]])
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{pid}/adult")
def project_adult(pid: str, body: Dict[str, Any] = Body(...)):
    """🔞 Adult production on or off for this project (fictional adult characters only, local models only). The
    planning agents and prompt writers may then write explicit adult content; minors, real people, uploaded
    pictures or footage and non-consent stay out (enhance.adult_problem, checked again before every render)."""
    doc = projects.get(pid)
    on = body.get("on") is True
    if on:
        why = enhance.adult_problem(doc)
        if why:
            err(409, why)
        if (doc.get("production") or {}).get("active"):
            err(409, "ההפקה כבר רצה. מפעילים מצב מבוגרים לפני ההפקה.")

    def mut(d):
        if on:
            d["adult"] = {"on": True, "at": db.now()}
            d["allow_cloud"] = False
        else:
            d.pop("adult", None)
    projects.mutate(pid, mut, "מצב מבוגרים " + ("הופעל" if on else "כובה"), "user")
    security.audit("user", "project.adult", pid, {"on": on})
    return {"ok": True, "adult": on}


@app.post("/api/improve-idea")
def improve_idea(body: ImproveBody):
    return enhance.improve(body.text[:2000], body.aspect[:10], body.duration, images=body.images[:2], adult=body.adult)


@app.post("/api/projects/{pid}/photo-video/idea")
def photo_video_idea(pid: str, body: Dict[str, Any] = Body(...)):
    """What the person in the uploaded photo could do: the local vision model looks at the photo."""
    doc = projects.get(pid)
    a = next((x for x in doc["assets"] if x["id"] == str(body.get("asset_id") or "") and x["type"] == "image"), None)
    if not a:
        err(404, "התמונה לא נמצאה בפרויקט")
    return enhance.improve(str(body.get("text") or "")[:2000], "9:16", None,
                           image_paths=[projects.asset_path(pid, a)], mode="photo")


@app.post("/api/aistudio/stop")
def aistudio_stop():
    return aistudio.stop()


@app.get("/api/update")
def update_check():
    return updater.check()


@app.post("/api/update/apply")
def update_apply():
    return updater.apply()


@app.post("/api/projects/{pid}/produce/cancel")
def produce_cancel(pid: str):
    projects.get(pid)
    pipeline.cancel(pid)
    return projects.get(pid)["production"]


def _draft_card(doc: Dict[str, Any], prod: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A finished draft: one card per shot (picture, what it shows, sung line) to pick what to make in quality."""
    opts = prod.get("options") or {}
    if not opts.get("draft") or prod.get("stage") != "delivered":
        return None
    q = opts.get("quality_engine") or "comfyui"
    rates = pipeline._rates(q)
    per = (rates.get("render_take") or (pipeline.GUESS.get("render_take"), False))[0]
    out = []
    reuse = {}
    for s in doc.get("shots") or []:
        if s.get("reuse_of"):
            reuse[s["reuse_of"]] = reuse.get(s["reuse_of"], 0) + 1
    for s in doc.get("shots") or []:
        if s.get("reuse_of"):
            continue
        t = next((x for x in doc.get("takes") or [] if x["id"] == s.get("selected_take")), None)
        a = next((x for x in doc.get("assets") or [] if t and x["id"] == t.get("asset_id")), None)
        pdir = projects.project_dir(doc["id"])
        thumb = tools.rel(pdir / a["thumb"]) if a and a.get("thumb") and (pdir / a["thumb"]).exists() else None
        video = tools.rel(projects.asset_path(doc["id"], a)) if a else None
        out.append({"id": s["id"], "n": s.get("n"), "action": s.get("action") or "", "lyric": s.get("lyric") or "",
                    "thumb": thumb, "video": video, "repeats": reuse.get(s["id"], 0),
                    "upgraded": bool(s.get("upgrade"))})
    return {"quality_label": pipeline.ENGINES.get(q, {}).get("label", q), "per_shot_sec": per, "shots": out,
            "upgraded": bool(prod.get("upgrade"))}


@app.get("/api/estimate")
def estimate(duration: float = 10, draft: int = 0, song: int = 0, full: int = 0):
    """About how long a production would take, before it starts (times measured on this computer)."""
    return pipeline.estimate(duration, bool(draft), bool(song), bool(full))


@app.get("/api/cleanup/takes")
def cleanup_scan():
    """How much room the takes no shot uses take up (nothing is changed)."""
    from . import cleanup
    return cleanup.scan()


class CleanupBody(BaseModel):
    project_ids: Optional[List[str]] = None


@app.post("/api/cleanup/takes")
def cleanup_takes(body: CleanupBody):
    """The user asked: move unused takes to the Trash (they can be put back from there)."""
    from . import cleanup
    return cleanup.clean(body.project_ids)


# ---------------------------------------------------------------- grey blockout (camera sketch per shot)

@app.get("/api/projects/{pid}/blockout")
def blockout_get(pid: str):
    from . import blockout
    doc = projects.get(pid)
    out = []
    for s in sorted(doc.get("shots") or [], key=lambda x: x.get("order") or x.get("n") or 0):
        b = s.get("blockout") or {}
        sc = blockout.scene_of(doc, s)
        out.append({"id": s["id"], "n": s.get("n"), "duration": s.get("duration") or 3, "action": s.get("action"),
                    "locked": bool(s.get("locked")), "scene": sc, "saved": b.get("saved"),
                    "source": b.get("source") or "template", "camera_words": blockout.camera_words(sc),
                    "guide": blockout.guide_for(pid, doc, s) is not None})
    return {"aspect": (doc.get("brief") or {}).get("aspect") or "16:9", "shots": out}


@app.get("/api/blockout/guide-status")
def blockout_guide_status():
    """Whether renders can follow the sketch video (LTX + the IC-LoRA guide file), or only its camera words."""
    return ltx_adapter.guide_status()


class BlockoutBody(BaseModel):
    scene: Dict[str, Any]


def _store_blockout(pid: str, sid: str, scene: Dict[str, Any], source: str, label: str):
    def mut(d):
        s = projects.find(d, "shots", sid)
        if s.get("locked"):
            raise projects.Conflict(f"{sid} נעול")
        old = s.get("blockout") or {}
        s["blockout"] = {"scene": scene, "saved": db.now(), "source": source}
        if old.get("guide"):  # still used only while it matches this sketch (see blockout.guide_for)
            s["blockout"]["guide"] = old["guide"]
        s["camera_move"] = scene["camera"]["move"]  # the sketch decides the camera
    return projects.mutate(pid, mut, label, "user")


@app.post("/api/projects/{pid}/shots/{sid}/blockout")
def blockout_put(pid: str, sid: str, body: BlockoutBody):
    from . import blockout
    sc = blockout.sanitize(body.scene)
    _store_blockout(pid, sid, sc, "user", f"סקיצה {sid}")
    return {"ok": True, "scene": sc, "camera_words": blockout.camera_words(sc)}


@app.post("/api/projects/{pid}/shots/{sid}/blockout/reset")
def blockout_reset(pid: str, sid: str):
    def mut(d):
        s = projects.find(d, "shots", sid)
        if s.get("locked"):
            raise projects.Conflict(f"{sid} נעול")
        if not s.pop("blockout", None):
            return False
    projects.mutate(pid, mut, f"סקיצה {sid}: חזרה לברירת מחדל", "user")
    return {"ok": True}


@app.post("/api/projects/{pid}/shots/{sid}/blockout/guide")
async def blockout_guide(pid: str, sid: str, file: UploadFile = File(...), duration: float = Form(...)):
    """The sketch drawn as a depth video in the browser, to guide the video engine's camera and movement."""
    from . import blockout
    doc = projects.get(pid)
    shot = projects.find(doc, "shots", sid)
    if not (shot.get("blockout") or {}).get("scene"):
        raise ValueError("שמור קודם את הסקיצה של השוט")
    tmpdir = Path(tempfile.mkdtemp(prefix="guide-", dir=str(config.DATA_DIR)))
    raw = tmpdir / "in.webm"
    total = 0
    try:
        with open(raw, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > blockout.GUIDE_MAX_BYTES:
                    err(413, "סרטון הסקיצה גדול מדי")
                f.write(chunk)
        g = await run_in_threadpool(blockout.save_guide, pid, sid, raw, blockout.scene_of(doc, shot), duration)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    def mut(d):
        s = projects.find(d, "shots", sid)
        if (s.get("blockout") or {}).get("scene"):
            s["blockout"]["guide"] = g
    projects.mutate(pid, mut, f"סרטון מדריך לסקיצה {sid}", "user")
    security.audit("user", "blockout.guide", pid, {"shot": sid, "bytes": total})
    return {"ok": True, "guide": g}


class BlockoutChange(BaseModel):
    text: str


@app.post("/api/projects/{pid}/shots/{sid}/blockout/change")
def blockout_change(pid: str, sid: str, body: BlockoutChange):
    """A change in words ("lower camera, slower"). The words only describe the shot; the answer is checked."""
    from . import blockout
    text = body.text.strip()
    if not text:
        raise ValueError("כתוב מה לשנות")
    doc = projects.get(pid)
    shot = projects.find(doc, "shots", sid)
    if shot.get("locked"):
        raise projects.Conflict(f"{sid} נעול")
    res = blockout.change(doc, shot, text)
    _store_blockout(pid, sid, res["scene"], res["source"], f"סקיצה {sid}: {text[:60]}")
    res["camera_words"] = blockout.camera_words(res["scene"])
    return res


class ArchiveBody(BaseModel):
    archived: bool = True


@app.post("/api/projects/{pid}/archive")
def archive_project(pid: str, body: ArchiveBody):
    """Hide from the lists, or bring back. Nothing is deleted."""
    doc = projects.get(pid)
    if body.archived and (doc.get("production") or {}).get("active"):
        raise HTTPException(400, "ההפקה עוד רצה — אפשר להסתיר אותה אחרי שתסתיים או תבוטל")
    projects.set_archived(pid, body.archived)
    return {"ok": True}


@app.get("/api/productions")
def productions(archived: int = 0):
    """The simple screen's list: every automatic or full production, newest first, with progress and an estimate."""
    from . import review
    out = []
    for p in projects.list_all(archived=bool(archived)):
        doc = projects.get(p["id"])
        prod = doc.get("production") or {}
        if not prod.get("steps"):
            continue
        js = jobs.list_jobs(p["id"])
        steps = prod["steps"]
        done = len([s for s in steps if s.get("status") == "done"])
        cur = next((s for s in steps if s.get("key") == prod.get("stage")), {})
        film = next((e for e in reversed(doc.get("exports") or []) if e.get("kind") == "film"), None)
        shots = doc.get("shots") or []
        out.append({
            "id": p["id"], "name": p["name"], "idea": (doc.get("brief") or {}).get("concept") or "",
            "stage": prod.get("stage"), "active": bool(prod.get("active")), "halted": prod.get("halted"),
            "cancelled": bool(prod.get("cancelled")), "delivered": prod.get("stage") == "delivered",
            "step_label": cur.get("label"), "step_detail": cur.get("detail"),
            "percent": round(100 * done / max(1, len(steps))),
            "shots": len(shots), "shots_done": len([s for s in shots if s.get("selected_take")]),
            "running": [{"id": j["id"], "title": j["title"], "started": j["started"]} for j in js if j["status"] == "running"],
            "queued": len([j for j in js if j["status"] == "queued"]),
            "eta": pipeline.eta(p["id"], doc), "started": prod.get("started"), "updated": p.get("updated"),
            "progress": activity.progress(doc),
            "created": p.get("created"), "archived": bool(p.get("archived")),
            "plan_review": review.text_he(prod["plan_review"]) if prod.get("plan_review") else None,
            "film": film and {"path": film["path"], "poster": film.get("poster"), "duration": film.get("duration"),
                              "ok": (film.get("verification") or {}).get("status") == "pass",
                              "review": review.text_he(film["review"]) if film.get("review") else None},
            "notes": (prod.get("notes") or [])[-6:],
            "reference": ((doc.get("reference_video") or {}).get("analysis") or {}).get("keep_change"),
            # the template brief's logline/tone are placeholders, not what was understood: shown only from the agent
            "understood": None if not shots else {"logline": (doc.get("brief") or {}).get("logline") or ""
                                     if (doc.get("brief") or {}).get("source") != "template" else "",
                                     "tone": (doc.get("brief") or {}).get("tone") or ""
                                     if (doc.get("brief") or {}).get("source") != "template" else "",
                                     "shots": [{"n": i + 1, "action": s.get("action") or s.get("title") or "",
                                                "dur": s.get("duration"), "frame": s.get("frame_size") or "",
                                                "move": s.get("camera_move") or ""}
                                               for i, s in enumerate(shots[:30])]},
            "captions": (doc.get("brief") or {}).get("word_captions"),
            "draft": _draft_card(doc, prod),
            "sketch_wait": bool(prod.get("active") and prod.get("stage") == "concept"
                                and approvals.status_of(p["id"], "blockout") == "pending"),
        })
    out.sort(key=lambda x: (not x["active"], -(x["updated"] or 0)))
    return out


@app.post("/api/projects/{pid}/produce/resume")
def produce_resume(pid: str):
    pipeline.resume(pid)
    return projects.get(pid)["production"]


@app.get("/api/engines")
def engines():
    return pipeline.ENGINES


# ---------------------------------------------------------------- exports

@app.get("/api/projects/{pid}/export/{kind}")
def export(pid: str, kind: str):
    doc = projects.get(pid)
    projects.recompute_timing(doc)
    fn = (doc["name"] or "project").replace(" ", "_")
    if kind == "storyboard.html":
        return HTMLResponse(exports.storyboard_html(pid, doc))
    if kind == "shots.csv":
        return Response(exports.shots_csv(doc), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''shots.csv"})
    if kind == "shots.json":
        return Response(exports.shots_json(doc), media_type="application/json",
                        headers={"Content-Disposition": "attachment; filename=shots.json"})
    if kind == "prompts.md":
        return Response(exports.prompts_md(doc), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=prompts.md"})
    if kind == "timeline.json":
        return Response(exports.timeline_json(doc), media_type="application/json",
                        headers={"Content-Disposition": "attachment; filename=timeline.json"})
    if kind == "edit.edl":
        return Response(exports.edl(doc), media_type="text/plain",
                        headers={"Content-Disposition": "attachment; filename=edit.edl"})
    if kind == "premiere.zip":
        try:
            data = exports.premiere_zip(pid, doc)
        except ValueError as e:
            err(409, str(e))
        security.audit("user", "export.premiere", pid, {"clips": len((doc.get("timeline") or {}).get("video") or [])})
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": "attachment; filename=premiere.zip"})
    if kind == "backup.zip":
        p = projects.backup_zip(pid)
        return FileResponse(str(p), filename=p.name)
    err(404, "ייצוא לא מוכר")


# ---------------------------------------------------------------- jobs / approvals

@app.get("/api/jobs")
def jobs_list(project_id: Optional[str] = None):
    js = jobs.list_jobs(project_id)
    return {"jobs": js, "paused": config.load_settings()["queue"]["paused"]}


@app.post("/api/jobs/{jid}/{action}")
def job_action(jid: str, action: str):
    if action == "cancel":
        return jobs.cancel(jid)
    if action == "retry":
        return jobs.retry(jid)
    if action in ("hold", "release"):
        return jobs.hold(jid, action == "hold")
    if action in ("up", "down"):
        jobs.move(jid, -1 if action == "up" else 1)
        return {"ok": True}
    err(400, "פעולה לא מוכרת")


@app.post("/api/queue/{action}")
def queue_action(action: str):
    if action not in ("pause", "resume"):
        err(400, "פעולה לא מוכרת")
    jobs.set_paused(action == "pause")
    return {"paused": action == "pause"}


@app.get("/api/approvals")
def approvals_list(project_id: Optional[str] = None, status: Optional[str] = None):
    return approvals.list_for(project_id, status)


class Decide(BaseModel):
    approve: bool
    note: str = ""


@app.post("/api/approvals/{aid}/decide")
def approvals_decide(aid: str, body: Decide):
    r = approvals.decide(aid, body.approve, body.note)
    if r.get("kind") == "missing_take" and body.approve and r.get("project_id"):
        pipeline.approve_review_takes(r["project_id"], r)
    if r.get("project_id"):
        threading.Thread(target=pipeline.advance, args=(r["project_id"],), daemon=True).start()
    return r


@app.get("/api/status")
def production_status():
    """Studio-wide 'production status' page data."""
    out = []
    for p in projects.list_all():
        doc = projects.get(p["id"])
        js = jobs.list_jobs(p["id"])
        out.append({"id": p["id"], "name": p["name"], "production": doc.get("production"),
                    "running": [j for j in js if j["status"] == "running"],
                    "failed": [j for j in js if j["status"] == "failed"],
                    "queued": len([j for j in js if j["status"] == "queued"]),
                    "done": len([j for j in js if j["status"] == "succeeded"]),
                    "pending_approvals": approvals.list_for(p["id"], "pending"),
                    "recent_outputs": (doc.get("exports") or [])[-3:]})
    return out


# ---------------------------------------------------------------- comfy workflows

class WorkflowIn(BaseModel):
    name: str
    workflow: Dict[str, Any]


@app.post("/api/workflows")
def wf_import(body: WorkflowIn):
    desc = comfy.describe(body.workflow)
    wid = db.new_id("wf_")
    api = body.workflow.get("prompt") if comfy.detect_format(body.workflow) == "api_wrapped" else body.workflow
    data = {"original": body.workflow, "format": desc["format"], "api": api if desc["format"] == "api" else None,
            "mapping": desc.get("suggested_mapping") or {}, "mapping_confirmed": False}
    db.x("INSERT INTO workflows(id,name,data,created) VALUES(?,?,?,?)", (wid, body.name[:80], db.jdump(data), db.now()))
    security.audit("user", "workflow.import", wid, {"format": desc["format"], "nodes": len(desc["nodes"])})
    return {"id": wid, **desc}


@app.get("/api/workflows/builtin")
def wf_builtin():
    out = builtin_wf.listing()
    for b in out:
        b["status"] = None
        if b["workflow_id"]:
            try:
                b["status"] = comfy.validate(builtin_wf.load_api(b["key"]))
            except comfy.ComfyError as e:
                b["status"] = {"ok": False, "kind": e.kind, "error": str(e)[:200]}
    return {"builtin": out, "warnings": comfy.launch_warnings()}


@app.post("/api/workflows/builtin/{key}")
def wf_builtin_add(key: str):
    if key not in builtin_wf.BUILTIN:
        err(404, "לא נמצא")
    return {"id": builtin_wf.register(key)}


@app.get("/api/workflows")
def wf_list():
    out = []
    for r in db.q("SELECT * FROM workflows ORDER BY created DESC"):
        d = db.jload(r["data"], {})
        out.append({"id": r["id"], "name": r["name"], "format": d.get("format"), "mapping": d.get("mapping"),
                    "mapping_confirmed": d.get("mapping_confirmed"), "describe": comfy.describe(d["original"])})
    return out


@app.get("/api/workflows/{wid}/original")
def wf_original(wid: str):
    r = db.q1("SELECT * FROM workflows WHERE id=?", (wid,))
    if not r:
        err(404, "לא נמצא")
    return Response(json.dumps(db.jload(r["data"])["original"], ensure_ascii=False, indent=2),
                    media_type="application/json", headers={"Content-Disposition": f"attachment; filename={wid}.json"})


@app.patch("/api/workflows/{wid}/mapping")
def wf_mapping(wid: str, body: Dict[str, Any]):
    r = db.q1("SELECT * FROM workflows WHERE id=?", (wid,))
    if not r:
        err(404, "לא נמצא")
    d = db.jload(r["data"], {})
    if d.get("format") != "api":
        err(400, "אפשר למפות רק workflow בפורמט API")
    for k, v in body.items():
        if k not in ("prompt", "negative", "seed", "width", "height", "image", "image2", "image3", "image4", "frames"):
            err(400, f"שדה מיפוי לא מוכר: {k}")
        if v and (str(v.get("node")) not in d["api"] or v.get("field") not in d["api"][str(v["node"])].get("inputs", {})):
            err(400, f"השדה {v} לא קיים ב־workflow")
    d["mapping"] = {k: v for k, v in body.items() if v}
    d["mapping_confirmed"] = True
    db.x("UPDATE workflows SET data=? WHERE id=?", (db.jdump(d), wid))
    return {"ok": True, "mapping": d["mapping"]}


@app.post("/api/workflows/{wid}/validate")
def wf_validate(wid: str):
    r = db.q1("SELECT * FROM workflows WHERE id=?", (wid,))
    d = db.jload(r["data"], {})
    if d.get("format") != "api":
        return {"ok": False, "kind": "bad_workflow", "error": "workflow של העורך — נדרש ייצוא API"}
    try:
        return comfy.validate(d["api"])
    except comfy.ComfyError as e:
        return {"ok": False, "kind": e.kind, "error": str(e)}


# ---------------------------------------------------------------- skills

@app.get("/api/skills")
def skills_list():
    return skills.list_skills()


@app.post("/api/skills/search")
def skills_search(body: Dict[str, Any]):
    term = str(body.get("term", ""))[:100]
    if body.get("web"):
        return {"source": "web", "network_he": "החיפוש נשלח ל־api.github.com (מונח החיפוש בלבד)",
                "results": skills.search_web(term)}
    return {"source": "local", "results": skills.search_local(term)}


@app.post("/api/skills/import")
def skills_import(body: Dict[str, Any]):
    if body.get("url"):
        return skills.fetch_url(body["url"])
    if body.get("text"):
        return skills.import_text(body["text"], body.get("source") or "הדבקה ידנית")
    err(400, "נדרש url או text")


@app.get("/api/skills/{sid}/versions/{v}")
def skills_version(sid: str, v: str):
    return skills.read_version(sid, v)


@app.post("/api/skills/{sid}/{action}")
def skills_action(sid: str, action: str, body: Dict[str, Any]):
    if action == "export":
        return {"path": skills.export_to_project(sid, body["project_id"])}
    if action not in ("approve", "disable", "enable", "rollback", "remove"):
        err(400, "פעולה לא מוכרת")
    if action in ("approve", "remove") and not body.get("confirm"):
        err(400, "נדרש אישור מפורש")
    return skills.set_state(sid, action, body.get("version"))


# ---------------------------------------------------------------- bridge / audit

class BridgeReq(BaseModel):
    action: str
    project_id: str
    path: str = ""
    confirm: bool = False


@app.post("/api/bridge")
def bridge_act(body: BridgeReq):
    if not body.confirm:
        security.audit("user", "bridge.refused", body.action, {"reason": "no confirm"}, ok=False)
        err(403, "פעולת מערכת דורשת אישור מפורש")
    return bridge.act(body.action, body.project_id, body.path)


@app.get("/api/audit")
def audit(limit: int = 300):
    rows = db.q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (min(limit, 2000),))
    for r in rows:
        r["detail"] = db.jload(r["detail"], r["detail"])
    return rows


# ---------------------------------------------------------------- demo helpers (clearly labelled)

@app.post("/api/demo/assets")
def demo_assets(body: Dict[str, Any]):
    pid = body["project_id"]
    kind = body.get("kind")
    d = projects.assets_dir(pid, "refs" if kind in ("object", "lighting") else "audio")
    if kind in ("object", "lighting"):
        p = media.demo_image(d / f"DEMO_{kind}.png", kind)
        meta = media.probe(p)
        rel = str(p.relative_to(projects.project_dir(pid)))

        def mut(doc):
            a = projects.add_asset(doc, rel, "image", p.name, "demo", meta, label="תמונת דמו סינתטית")
            a["thumb"] = rel
            doc["references"].append({"id": db.new_id("r_"), "asset_id": a["id"], "role": kind, "match": {},
                                      "avoid": "", "notes": "", "shot_ids": [], "used_visually": False})
        return projects.mutate(pid, mut, f"רפרנס דמו ({kind})", "user")
    if kind == "song":
        p = media.demo_song(d / "DEMO_test_signal.wav", float(body.get("duration", 24)))
        meta = media.probe(p)
        rel = str(p.relative_to(projects.project_dir(pid)))

        def mut(doc):
            a = projects.add_asset(doc, rel, "audio", p.name, "demo", meta, label="אות בדיקה סינתטי, לא שיר אמיתי")
            doc["music"] = {"asset_id": a["id"], "analysis": None, "map": [], "kind": "song"}
        return projects.mutate(pid, mut, "אודיו בדיקה", "user")
    err(400, "סוג לא מוכר")


# ---------------------------------------------------------------- static UI

@app.get("/{full_path:path}")
def spa(full_path: str):
    dist = config.FRONTEND_DIST
    if full_path and not full_path.startswith("api/"):
        try:
            p = security.safe_join(dist, full_path)
            if p.is_file():
                return FileResponse(str(p))
        except security.PathError:
            pass
    idx = dist / "index.html"
    if idx.exists():
        return FileResponse(str(idx), headers={"Cache-Control": "no-store"})
    return HTMLResponse("<h3 dir=rtl>ממשק לא נבנה. הרץ: cd frontend && npm run build</h3>")


# ---------------------------------------------------------------- startup

def startup() -> str:
    global TOKEN
    db.init()
    TOKEN = security.load_or_create_token()
    orchestrator.seed_agents()
    try:
        builtin_wf.refresh()  # ready-made workflows added before an update run as shipped now
    except Exception:  # noqa: BLE001 — never block the start
        pass
    jobs.worker.start()
    remote.start_awake_loop()
    if remote.host() and (config.load_settings().get("remote") or {}).get("aistudio"):
        remote.start_ai_proxy()
    for p in projects.list_all():
        d = projects.get(p["id"])
        if (d.get("production") or {}).get("active"):
            threading.Thread(target=pipeline.advance, args=(p["id"],), daemon=True).start()
    security.audit("system", "server.start", f"127.0.0.1:{config.PORT}")
    ai = config.load_settings().get("ai_studio") or {}
    if ai.get("autostart") and ai.get("enabled", True) and not os.environ.get("STUDIO_NO_AISTUDIO"):
        # the user turned on "open the AI studio with the studio" in Settings: only its own script, as on the screen
        threading.Thread(target=_autostart_aistudio, daemon=True).start()
    return TOKEN


def _autostart_aistudio() -> None:
    r = aistudio.start(config.LOGS_DIR)
    security.audit("system", "aistudio.autostart", r.get("url") or "", {"ok": r.get("ok"), "started": r.get("started")},
                   ok=bool(r.get("ok")))


def main() -> None:
    import uvicorn
    tok = startup()
    url = f"http://127.0.0.1:{config.PORT}/launch?token={tok}"
    (config.DATA_DIR / ".launch-url").write_text(url)
    os.chmod(config.DATA_DIR / ".launch-url", 0o600)
    (config.DATA_DIR / ".server.pid").write_text(str(os.getpid()))
    if sys.stdout.isatty():  # in the background the opening link (it holds the session key) stays out of the log
        print(f"\n  אולפן הפקה AI פועל:  http://127.0.0.1:{config.PORT}\n  קישור פתיחה (סשן מקומי): {url}\n", flush=True)
    else:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] אולפן הפקה AI פועל: http://127.0.0.1:{config.PORT}", flush=True)
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
