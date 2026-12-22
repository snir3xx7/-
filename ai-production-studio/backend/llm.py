"""Chat-model adapter for a local OpenAI-compatible API (Ollama, LM Studio,
llama.cpp server, mlx-lm server...). A cloud endpoint is refused unless the
user has switched the cloud route on in settings; there is no automatic
fallback to the cloud."""
import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, security


class LLMUnavailable(RuntimeError):
    pass


LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def status() -> Dict[str, Any]:
    s = config.load_settings()["llm"]
    if not s.get("enabled") or not s.get("model"):
        return {"available": False, "reason_he": "לא הוגדר מודל שיחה מקומי — עובדים במצב ידני/תבניות."}
    try:
        _check_url(s["base_url"])
        with urllib.request.urlopen(s["base_url"].rstrip("/") + "/models", timeout=3) as r:
            data = json.loads(r.read().decode() or "{}")
        ids = [m.get("id") for m in data.get("data", [])]
        ok = s["model"] in ids or not ids
        return {"available": ok, "model": s["model"], "base_url": s["base_url"], "models": ids,
                "reason_he": "" if ok else "המודל שנבחר לא מופיע ברשימת המודלים של השרת"}
    except LLMUnavailable as e:
        return {"available": False, "reason_he": str(e)}
    except Exception as e:
        return {"available": False, "reason_he": f"שרת המודל לא עונה: {e.__class__.__name__}"}


def free_memory(log=None) -> List[str]:
    """Before a heavy local render: ask a local Ollama to unload its models (keep_alive 0), so the chat model
    and the image/video model don't fill the memory together. The next chat loads it again by itself.
    Only a server on this computer; any other server is left alone. Returns the models unloaded."""
    s = config.load_settings()["llm"]
    if not s.get("enabled") or s.get("unload_before_heavy", True) is False:
        return []
    u = urllib.parse.urlparse(s.get("base_url") or "")
    if (u.hostname or "") not in LOCAL_HOSTS:
        return []
    root = f"{u.scheme}://{u.netloc}"
    try:
        with urllib.request.urlopen(root + "/api/ps", timeout=2) as r:
            loaded = [m.get("name") or m.get("model") for m in json.loads(r.read().decode() or "{}").get("models") or []]
    except Exception:  # noqa: BLE001 — not Ollama, or not running: nothing to free
        return []
    out = []
    for m in [x for x in loaded if x]:
        try:
            req = urllib.request.Request(root + "/api/generate", data=json.dumps({"model": m, "keep_alive": 0}).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
            out.append(m)
        except Exception:  # noqa: BLE001
            continue
    if out:
        security.audit("system", "llm.unload", ",".join(out), {"why": "heavy render"})
        if log:
            log("שחררתי זיכרון: המודל " + ", ".join(out) + " פורק מ־Ollama לפני הרינדור (ייטען שוב לבד כשצריך)")
    return out


def _check_url(url: str) -> None:
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in LOCAL_HOSTS:
        cloud = config.load_settings()["cloud"]
        if not cloud.get("enabled"):
            raise LLMUnavailable("כתובת המודל אינה מקומית ומסלול הענן כבוי. לא נשלח דבר.")


def chat(messages: List[Dict[str, Any]], *, json_mode: bool = False, images: Optional[List[Path]] = None,
         actor: str = "producer", model: Optional[str] = None, timeout: Optional[float] = None,
         effort: Optional[str] = None) -> str:
    s = config.load_settings()["llm"]
    if not s.get("enabled") or not s.get("model"):
        raise LLMUnavailable("אין מודל שיחה מוגדר")
    _check_url(s["base_url"])
    msgs = list(messages)
    if images and s.get("vision"):
        content: List[Dict[str, Any]] = [{"type": "text", "text": msgs[-1]["content"]}]
        for p in images[:6]:
            b64 = base64.b64encode(Path(p).read_bytes()).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        msgs[-1] = {"role": "user", "content": content}
    # images go to the vision model; text-only conversation may use a separate (better-at-Hebrew) model
    model = model or (s["model"] if images else (s.get("chat_model") or s["model"]))
    body: Dict[str, Any] = {"model": model, "messages": msgs, "temperature": 0.4}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if effort:  # thinking models: a short answer does not need minutes of reasoning
        body["reasoning_effort"] = effort
    req = urllib.request.Request(s["base_url"].rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        try:
            with urllib.request.urlopen(req, timeout=float(timeout or s.get("timeout_s") or 120)) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            # some local servers (e.g. LM Studio) reject response_format=json_object: ask again without it
            if e.code != 400 or not ({"response_format", "reasoning_effort"} & set(body)):
                raise
            body.pop("response_format", None)
            body.pop("reasoning_effort", None)
            req = urllib.request.Request(s["base_url"].rstrip("/") + "/chat/completions",
                                         data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=float(timeout or s.get("timeout_s") or 120)) as r:
                data = json.loads(r.read().decode())
    except urllib.error.URLError as e:
        security.audit(actor, "llm.chat", s["model"], {"error": str(e)}, ok=False)
        raise LLMUnavailable(f"שרת המודל לא זמין: {e}")
    text = data["choices"][0]["message"]["content"]
    security.audit(actor, "llm.chat", model, {"messages": len(msgs), "chars_out": len(text)})
    return text


def chat_json(system: str, user: str, **kw) -> Dict[str, Any]:
    out = chat([{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode=True, **kw)
    out = out.strip()
    if out.startswith("```"):
        out = out.strip("`")
        out = out[out.find("{"):]
    start, end = out.find("{"), out.rfind("}")
    return json.loads(out[start:end + 1])


# ---------------------------------------------------------------- capability check (before a model is marked active)

def _red_png() -> bytes:
    """A 32x32 solid red PNG, built in memory (no files, no tools)."""
    import struct
    import zlib
    w = h = 32
    raw = b"".join(b"\x00" + b"\xd0\x10\x10" * w for _ in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _post(url: str, body: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def _get(url: str, timeout: float = 4) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode() or "null")


def probe(base_url: str, model: str, timeout: float = 180) -> Dict[str, Any]:
    """Check one local model step by step, with a tiny real example for each capability.
    Nothing is marked active unless its own test passed."""
    import time as _t
    _check_url(base_url)
    root = base_url.rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    res: Dict[str, Any] = {"model": model, "base_url": base_url, "steps": [], "tested": _t.time()}

    def step(key: str, label: str, ok: Optional[bool], detail: str = "", sec: Optional[float] = None):
        res["steps"].append({"key": key, "label": label, "ok": ok, "detail": detail[:300],
                             "sec": round(sec, 1) if sec is not None else None})
        res.setdefault("ok", {})[key] = ok
        return ok

    # 1. server
    try:
        v = _get(root + "/api/version")
        step("server", "השרת עונה", True, f"Ollama {v.get('version', '?')}")
        ollama = True
    except Exception:
        ollama = False
        try:
            _get(base_url.rstrip("/") + "/models")
            step("server", "השרת עונה", True, "שרת תואם OpenAI")
        except Exception as e:
            step("server", "השרת עונה", False, f"אין תשובה מ־{root}: {e.__class__.__name__}")
            return res
    # 2. installed
    try:
        if ollama:
            names = [m.get("name") for m in (_get(root + "/api/tags") or {}).get("models", [])]
        else:
            names = [m.get("id") for m in (_get(base_url.rstrip("/") + "/models") or {}).get("data", [])]
        inst = model in names or (":" not in model and f"{model}:latest" in names)
        step("installed", "המודל מותקן", inst, "" if inst else f"לא נמצא. מותקנים: {', '.join(n for n in names if n)[:200]}")
        if not inst:
            return res
    except Exception as e:
        step("installed", "המודל מותקן", False, str(e))
        return res
    # 3. what the server says the model can do (Ollama only)
    caps: List[str] = []
    if ollama:
        try:
            caps = list((_post(root + "/api/show", {"model": model}, 15) or {}).get("capabilities") or [])
            step("capabilities", "יכולות לפי השרת", True, ", ".join(caps) or "השרת לא פירט")
        except Exception as e:
            step("capabilities", "יכולות לפי השרת", None, f"לא ידוע ({e.__class__.__name__})")
    res["capabilities"] = caps
    chat_url = base_url.rstrip("/") + "/chat/completions"

    def ask(msgs, json_mode=False):
        body: Dict[str, Any] = {"model": model, "messages": msgs, "temperature": 0.2}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        t0 = _t.time()
        try:
            out = _post(chat_url, body, timeout)
        except urllib.error.HTTPError as e:
            if e.code != 400 or not json_mode:
                raise
            body.pop("response_format")
            out = _post(chat_url, body, timeout)
        return out["choices"][0]["message"]["content"] or "", _t.time() - t0

    # 4. Hebrew answer
    try:
        txt, sec = ask([{"role": "user", "content": "ענה במשפט אחד בעברית: מה עושה במאי צילום?"}])
        heb = any("֐" <= ch <= "׿" for ch in txt)
        step("chat", "עונה בעברית", heb, txt.strip()[:160], sec)
    except Exception as e:
        step("chat", "עונה בעברית", False, f"{e.__class__.__name__}: {e}")
        return res
    # 5. structured output: the same shape the pre-production agents return
    try:
        txt, sec = ask([{"role": "system", "content": "Return JSON only."},
                        {"role": "user", "content": "הכן 3 שוטים לקליפ קצר על רוכב אופניים בעיר בלילה. החזר JSON: "
                         "{\"shots\": [{\"description\": \"תיאור בעברית\", \"shot_type\": \"סוג צילום\", "
                         "\"prompt\": \"English image/video generation prompt\"}]}"}], json_mode=True)
        s = txt.strip()
        o = json.loads(s[s.find("{"):s.rfind("}") + 1])
        shots = o.get("shots") or []
        good = len(shots) == 3 and all(str(x.get(k) or "").strip() for x in shots
                                       for k in ("description", "shot_type", "prompt"))
        res["sample_shots"] = shots[:3]
        step("json", "מחזיר מבנה מסודר (3 שוטים)", good, f"{len(shots)} שוטים" + ("" if good else " — חסרים שדות"), sec)
    except Exception as e:
        step("json", "מחזיר מבנה מסודר (3 שוטים)", False, f"{e.__class__.__name__}: {str(e)[:120]}")
    # 6. vision: a red square — does it see red?
    if caps and "vision" not in caps:
        step("vision", "רואה תמונות", False, "השרת מדווח שהמודל לא תומך בתמונות")
    else:
        try:
            b64 = base64.b64encode(_red_png()).decode()
            txt, sec = ask([{"role": "user", "content": [
                {"type": "text", "text": "What is the main color of this image? Answer with one word."},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}]}])
            seen = any(w in txt.lower() for w in ("red", "אדום", "crimson", "scarlet"))
            step("vision", "רואה תמונות", seen, f"ענה: {txt.strip()[:80]}", sec)
        except Exception as e:
            step("vision", "רואה תמונות", False, f"{e.__class__.__name__}: {str(e)[:120]}")
    security.audit("user", "llm.probe", model, {"ok": res["ok"]})
    return res
