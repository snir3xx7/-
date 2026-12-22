"""Web generation requests ("סוכן אתרים"): a shot made on a free website, tracked and brought back as a take.

The studio itself never talks to those sites (the server stays on 127.0.0.1 with no outbound calls). The work is
split like this:
* The studio keeps the request: which shot, which provider, prompt, settings, state, the provider's job id, and
  the times. It lives in its own table, so the project document keeps its shape.
* Whoever does the sending (Claude Code with the provider's MCP, or the user in the browser) reports the state
  back through the API, and drops the finished file in the studio's inbox folder or in ~/Downloads.
* Import copies the file into the project, writes a sidecar with provider/model/prompt/settings/times, adds it as
  a new take of that shot (earlier takes and the selected take stay as they are) and sends it to QC.

A request that already holds a take is never imported again, and an open request for the same shot, provider and
prompt is returned instead of making a second one, so a restart or a repeated click does not send the work twice.
"""
import json
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, db, jobs, media, projects, security, tools

# pending: made here, not sent yet · sent: handed to the site · queued: waiting in the site's queue ·
# generating: the site is making it · needs_action: login / CAPTCHA / payment / manual step needed from the user ·
# failed · done: a file was imported and is a take of the shot · cancelled
STATES = ("pending", "sent", "queued", "generating", "needs_action", "failed", "done", "cancelled")
OPEN = ("pending", "sent", "queued", "generating", "needs_action")
# why a request stopped: these lead to different advice (wait, log in, change the prompt, try elsewhere)
ERROR_KINDS = ("failure", "quota", "auth", "blocked", "timeout")

# What is known about each provider. "unknown" means not checked; nothing here is a measurement unless it says so.
PROVIDERS: List[Dict[str, Any]] = [
    {"id": "zsky", "name": "ZSky", "kinds": ["t2i", "t2v", "i2v"], "connection": "mcp",
     "free": "מסלול Fast חינמי (נבדק ידנית באתר: 720p, 16:9, 5 ש׳)", "max_seconds": 5, "aspects": ["16:9", "9:16"],
     "audio": True, "watermark": "מסך לוגו בסוף הקליפ (נבדק בקליפ אחד)", "exposure": "public",
     "exposure_note": "יצירות חינמיות מופיעות כברירת מחדל ב־Explore, אפשר להסתיר כל תוצר. הבקשות והתוצרים נסרקים.",
     "verified": "קליפ אחד נוצר ידנית: 1280x720, 24FPS, 6.84 ש׳ כולל לוגו. חיבור ה־MCP לא אומת.",
     "host": "zsky.ai"},
    {"id": "hf_space", "name": "Hugging Face Space", "kinds": ["t2v", "i2v", "t2i"], "connection": "gradio",
     "free": "ZeroGPU: מכסת זמן עיבוד יומית לחשבון, ותור משותף", "max_seconds": None, "aspects": None,
     "audio": None, "watermark": None, "exposure": "space_owner",
     "exposure_note": "הקובץ עובר לשרת של בעל ה־Space. מדיניות השמירה תלויה ב־Space.",
     "verified": "לא אומת", "host": "huggingface.co"},
    {"id": "taaft", "name": "TAAFT", "kinds": ["t2i", "t2v"], "connection": "manual",
     "free": "לא ידוע", "max_seconds": None, "aspects": None, "audio": None, "watermark": None,
     "exposure": "unknown", "exposure_note": "לא ידוע אם היצירה רצה באתר עצמו או אצל ספק אחר.",
     "verified": "לא אומת", "host": "theresanaiforthat.com"},
    {"id": "manual", "name": "ייבוא ידני", "kinds": ["t2i", "t2v", "i2v"], "connection": "manual",
     "free": "—", "max_seconds": None, "aspects": None, "audio": None, "watermark": None,
     "exposure": "none", "exposure_note": "שום דבר לא נשלח: רק קובץ שכבר יש לך.", "verified": "—", "host": ""},
]
LOCAL_FALLBACK = {"id": "local", "name": "מנוע מקומי באולפן (LTX / Wan)", "exposure": "none"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_requests (
  id TEXT PRIMARY KEY, project_id TEXT, shot_id TEXT, provider TEXT, kind TEXT, prompt TEXT, settings TEXT,
  input_asset TEXT, state TEXT, external_id TEXT, error_kind TEXT, note TEXT, take_id TEXT, asset_id TEXT,
  created REAL, sent REAL, finished REAL, history TEXT DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_web_req_project ON web_requests(project_id);
"""
_ready = False


def _ensure() -> None:
    global _ready
    if not _ready:
        db.conn().executescript(SCHEMA)
        _ready = True


def provider(pid: str) -> Dict[str, Any]:
    p = next((x for x in PROVIDERS if x["id"] == pid), None)
    if not p:
        raise ValueError(f"ספק לא מוכר: {pid}")
    return p


def _decode(r: Dict[str, Any]) -> Dict[str, Any]:
    r = dict(r)
    r["settings"] = db.jload(r.get("settings"), {})
    r["history"] = db.jload(r.get("history"), [])
    return r


def get(rid: str) -> Optional[Dict[str, Any]]:
    _ensure()
    r = db.q1("SELECT * FROM web_requests WHERE id=?", (rid,))
    return _decode(r) if r else None


def list_requests(project_id: str) -> List[Dict[str, Any]]:
    _ensure()
    return [_decode(r) for r in db.q("SELECT * FROM web_requests WHERE project_id=? ORDER BY created", (project_id,))]


def _shot(doc: Dict[str, Any], sid: str) -> Dict[str, Any]:
    s = next((s for s in doc.get("shots") or [] if s["id"] == sid), None)
    if not s:
        raise KeyError(sid)
    return s


def create(project_id: str, shot_id: str, provider_id: str, kind: str, prompt: str,
           settings: Optional[Dict[str, Any]] = None, input_asset: Optional[str] = None,
           confirm_exposure: bool = False) -> Dict[str, Any]:
    """A new request, or the open one that already asks for the same thing. Raises PermissionError when a file
    would go to a site where it may be public and the user has not seen that yet."""
    _ensure()
    prov = provider(provider_id)
    if kind not in prov["kinds"]:
        raise ValueError(f"{prov['name']} לא תומך ב־{kind}")
    doc = projects.get(project_id)
    _shot(doc, shot_id)
    if input_asset and not any(a["id"] == input_asset for a in doc.get("assets") or []):
        raise KeyError(input_asset)
    if input_asset and prov["exposure"] not in ("none",) and not confirm_exposure:
        raise PermissionError(json.dumps({"provider": prov["name"], "host": prov["host"],
                                          "exposure": prov["exposure"], "note": prov["exposure_note"]},
                                         ensure_ascii=False))
    prompt = (prompt or "").strip()
    same = db.q1("SELECT * FROM web_requests WHERE project_id=? AND shot_id=? AND provider=? AND prompt=? AND "
                 f"state IN ({','.join('?' * len(OPEN))}) ORDER BY created DESC",
                 (project_id, shot_id, provider_id, prompt, *OPEN))
    if same:
        return {**_decode(same), "existing": True}
    rid = db.new_id("w_")
    now = time.time()
    db.x("INSERT INTO web_requests(id,project_id,shot_id,provider,kind,prompt,settings,input_asset,state,created,"
         "history) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
         (rid, project_id, shot_id, provider_id, kind, prompt, db.jdump(settings or {}), input_asset, "pending", now,
          db.jdump([{"t": now, "state": "pending"}])))
    security.audit("user", "web.request", rid, {"provider": provider_id, "shot": shot_id, "kind": kind})
    return get(rid)


def update(rid: str, state: Optional[str] = None, external_id: Optional[str] = None,
           error_kind: Optional[str] = None, note: Optional[str] = None) -> Dict[str, Any]:
    """The sender reports what the site says. A finished request does not go back to an open state."""
    r = get(rid)
    if not r:
        raise KeyError(rid)
    if state and state not in STATES:
        raise ValueError(f"מצב לא מוכר: {state}")
    if state == "done":
        raise ValueError("'הושלם' נקבע רק בייבוא קובץ")
    if error_kind and error_kind not in ERROR_KINDS:
        raise ValueError(f"סוג תקלה לא מוכר: {error_kind}")
    if r["state"] in ("done", "cancelled") and state and state != r["state"]:
        raise ValueError("הבקשה כבר הסתיימה")
    if r["external_id"] and external_id and external_id != r["external_id"]:
        raise ValueError(f"לבקשה כבר יש מזהה אצל הספק ({r['external_id']}): בדוק אותו לפני שליחה חוזרת")
    now = time.time()
    hist = r["history"] + [{"t": now, "state": state or r["state"], **({"error_kind": error_kind} if error_kind else {}),
                            **({"note": note[:300]} if note else {})}]
    sets = {"history": db.jdump(hist)}
    if state:
        sets["state"] = state
        if state == "sent" and not r["sent"]:
            sets["sent"] = now
        if state in ("failed", "cancelled"):
            sets["finished"] = now
        if state in OPEN:
            sets["error_kind"] = None
    if external_id:
        sets["external_id"] = external_id
    if error_kind:
        sets["error_kind"] = error_kind
    if note is not None:
        sets["note"] = note[:500]
    db.x(f"UPDATE web_requests SET {','.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), rid))
    return get(rid)


def advice(r: Dict[str, Any]) -> Dict[str, Any]:
    """What to do after a stop. Another site is offered only with where the file would go."""
    k = r.get("error_kind")
    text = {"quota": "המכסה החינמית נגמרה. אפשר לחכות לחידוש, לנסות ספק חינמי אחר או מנוע מקומי.",
            "auth": "נדרשת התחברות באתר. התחבר בדפדפן ואז סמן 'נשלח' שוב.",
            "blocked": "האתר חסם את הבקשה או התוצר. שנה את הפרומפט או עבור למנוע מקומי.",
            "timeout": "לא התקבלה תשובה בזמן. בדוק לפי המזהה אצל הספק לפני שליחה חוזרת.",
            "failure": "תקלה אצל הספק. אפשר לנסות שוב או ספק אחר."}.get(k or "", "")
    alts = [{"id": p["id"], "name": p["name"], "host": p["host"], "exposure": p["exposure"],
             "exposure_note": p["exposure_note"]}
            for p in PROVIDERS if p["id"] not in (r["provider"], "manual") and r["kind"] in p["kinds"]]
    return {"text": text, "alternatives": alts + [LOCAL_FALLBACK] if k else []}


def inbox_dir() -> Path:
    p = config.DATA_DIR / "inbox"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _allowed_source(src: Path) -> bool:
    src = src.resolve()
    return any(security.is_within(root.resolve(), src) for root in (inbox_dir(), Path.home() / "Downloads")
               if root.exists())


def import_file(rid: str, src: Path, model: Optional[str] = None, move_from_inbox: bool = True) -> Dict[str, Any]:
    """The finished file becomes a new take of the request's shot. Safe to call again: it returns the same take."""
    r = get(rid)
    if not r:
        raise KeyError(rid)
    if r["take_id"]:
        return {"take_id": r["take_id"], "asset_id": r["asset_id"], "existing": True}
    if r["state"] == "cancelled":
        raise ValueError("הבקשה בוטלה")
    src = Path(src)
    if not src.is_file() or not _allowed_source(src):
        raise security.PathError("אפשר לייבא רק קובץ מתיקיית ה־inbox של האולפן או מ־Downloads")
    ext = src.suffix.lower()
    kind = security.kind_for_ext(ext)
    if kind not in ("video", "image"):
        raise ValueError("סוג קובץ לא נתמך")
    pid = r["project_id"]
    doc = projects.get(pid)
    _shot(doc, r["shot_id"])
    tid = db.new_id("t_")
    sub = "takes" if kind == "video" else "stills"
    dst = security.safe_join(projects.assets_dir(pid, sub), f"{r['shot_id']}_{tid}_{r['provider']}{ext}")
    shutil.copy2(src, dst)
    try:
        meta: Dict[str, Any] = {"size": dst.stat().st_size, **media.probe(dst)}
    except tools.ToolError as ex:
        dst.unlink(missing_ok=True)
        raise ValueError(f"הקובץ לא נקרא כמדיה: {ex}")
    if not meta.get("width") or (kind == "video" and not meta.get("duration")):
        dst.unlink(missing_ok=True)
        raise ValueError("הקובץ לא נקרא כתמונה או כווידאו")
    now = time.time()
    prov = provider(r["provider"])
    source = {"provider": prov["name"], "provider_id": prov["id"], "model": model or r["settings"].get("model"),
              "external_id": r["external_id"], "request_id": rid, "kind": r["kind"], "prompt": r["prompt"],
              "settings": r["settings"], "created": r["created"], "sent": r["sent"], "imported": now,
              "seconds_to_file": round(now - (r["sent"] or r["created"]), 1), "original_name": src.name}
    meta["source"] = source
    dst.with_name(dst.name + ".source.json").write_text(json.dumps(source, ensure_ascii=False, indent=2), "utf-8")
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
    origin = "web:" + prov["id"]
    out: Dict[str, Any] = {}

    def mut(d):
        a = projects.add_asset(d, rel, kind, dst.name, origin, meta, label=prov["name"])
        a["thumb"] = thumb
        t = {"id": tid, "shot_id": r["shot_id"], "asset_id": a["id"], "origin": origin, "prompt_text": r["prompt"],
             "model": source["model"] or prov["name"], "settings": {**r["settings"], "provider": prov["id"],
                                                                     "web_request": rid},
             "seed": r["settings"].get("seed"), "created": db.now(), "job_id": None, "qc": None}
        d["takes"].append(t)
        s = _shot(d, r["shot_id"])
        s.setdefault("takes", []).append(tid)
        if s.get("status") in ("planned", "queued", "rendering", None, "failed"):
            s["status"] = "take_ready"
        out["asset_id"] = a["id"]
    projects.mutate(pid, mut, f"טייק מהרשת {r['shot_id']} ({prov['name']})", "agent:web_generator")
    hist = r["history"] + [{"t": now, "state": "done"}]
    db.x("UPDATE web_requests SET state='done', take_id=?, asset_id=?, finished=?, error_kind=NULL, history=? "
         "WHERE id=?", (tid, out["asset_id"], now, db.jdump(hist), rid))
    if move_from_inbox and security.is_within(inbox_dir().resolve(), src.resolve()):
        src.unlink(missing_ok=True)
    qc = jobs.enqueue(pid, "qc_take", f"בקרת איכות {r['shot_id']}", {"take_id": tid, "shot_id": r["shot_id"]},
                      priority=3)
    security.audit("agent", "web.import", rid, {"take": tid, "file": dst.name})
    return {"take_id": tid, "asset_id": out["asset_id"], "file": rel, "qc_job": qc}
