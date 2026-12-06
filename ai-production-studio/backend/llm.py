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


def _check_url(url: str) -> None:
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in LOCAL_HOSTS:
        cloud = config.load_settings()["cloud"]
        if not cloud.get("enabled"):
            raise LLMUnavailable("כתובת המודל אינה מקומית ומסלול הענן כבוי. לא נשלח דבר.")


def chat(messages: List[Dict[str, Any]], *, json_mode: bool = False, images: Optional[List[Path]] = None,
         actor: str = "producer") -> str:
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
    model = s["model"] if images else (s.get("chat_model") or s["model"])
    body: Dict[str, Any] = {"model": model, "messages": msgs, "temperature": 0.4}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(s["base_url"].rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        try:
            with urllib.request.urlopen(req, timeout=float(s.get("timeout_s") or 120)) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            # some local servers (e.g. LM Studio) reject response_format=json_object: ask again without it
            if e.code != 400 or "response_format" not in body:
                raise
            body.pop("response_format")
            req = urllib.request.Request(s["base_url"].rstrip("/") + "/chat/completions",
                                         data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=float(s.get("timeout_s") or 120)) as r:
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
