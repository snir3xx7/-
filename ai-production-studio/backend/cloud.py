"""Optional cloud "brains" for the planning agents: ChatGPT (OpenAI) and Grok (xAI).

Off by default. Nothing leaves the computer unless the user:
  1. switched the cloud route on, with an explicit consent (time recorded),
  2. saved their own API key for that company, and
  3. chose that company for a specific agent in the agents screen.

Only text goes out (the agent's instructions and the project sections it is allowed to read).
Images, video, audio and files are never sent. Keys are kept in a separate file readable only by
this user, are never returned to the screen and never written to the log. The log keeps who, when,
which company and model, and how many characters went out and came back — not the text itself.
If the company does not answer, the agent goes on with the local model (or the template)."""
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from . import config, security

PROVIDERS: Dict[str, Dict[str, str]] = {
    "openai": {"name": "ChatGPT", "company": "OpenAI", "base_url": "https://api.openai.com/v1",
               "keys_page": "platform.openai.com/api-keys", "prefix": "gpt"},
    "xai": {"name": "Grok", "company": "xAI", "base_url": "https://api.x.ai/v1",
            "keys_page": "console.x.ai", "prefix": "grok"},
    # checked on their own pages (Dec 2026): free daily quota through the API on self-hosted models marked
    # zero-retention; a key can be locked to "Free tier only" so nothing is ever charged
    "inferway": {"name": "Inferway", "company": "Inferway", "base_url": "https://api.inferway.ai/v1",
                 "keys_page": "inferway.ai", "prefix": "",
                 "note": "חינם: עד 2 מיליון טוקנים ביום ב־Qwen4 35B-A3B. בעמוד המפתחות אצלם בחר Spend limit ← "
                         "Free tier only, ואז אין חיוב אף פעם."},
    # the free tier runs on community Macs whose operator can read the text: dummy data only
    "malibu": {"name": "Malibu", "company": "Malibu", "base_url": "https://api.malibu.tech/v1",
               "keys_page": "malibu.tech/console/keys", "prefix": "",
               "note": "⚠️ החינמי רץ על מחשבי מק של הקהילה, והמפעיל שלהם יכול לקרוא את הטקסט. רק לנתוני דמה."},
}
SKIP_WORDS = ("image", "audio", "realtime", "tts", "transcribe", "embedding", "video", "happywan", "wan-2", "-tee")
MODEL_RE = re.compile(r"[\w.:@+-]{1,80}")
KEY_RE = re.compile(r"[\x21-\x7e]{20,400}")  # printable, no spaces


class CloudError(RuntimeError):
    pass


def _keys_path():
    return config.DATA_DIR / "cloud_keys.json"


def _load_keys() -> Dict[str, str]:
    try:
        return json.loads(_keys_path().read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def set_key(provider: str, key: str) -> None:
    if provider not in PROVIDERS:
        raise CloudError("ספק לא מוכר")
    key = (key or "").strip()
    if key and not KEY_RE.fullmatch(key):
        raise CloudError("המפתח לא נראה תקין (בלי רווחים, לפחות 20 תווים)")
    keys = _load_keys()
    if key:
        keys[provider] = key
    else:
        keys.pop(provider, None)
    p = _keys_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(keys, f)
    os.replace(tmp, p)
    os.chmod(p, 0o600)
    security.audit("user", "cloud.key", provider, {"saved": bool(key)})


def _settings() -> Dict[str, Any]:
    return config.load_settings().get("cloud") or {}


def provider_model(provider: str) -> str:
    return str(((_settings().get("providers") or {}).get(provider) or {}).get("model") or "")


def ready(provider: str) -> Optional[str]:
    """None when the agent may use this company now; otherwise the reason, in Hebrew."""
    if provider not in PROVIDERS:
        return "ספק לא מוכר"
    s = _settings()
    if not s.get("enabled") or not s.get("consent_at"):
        return "מסלול הענן כבוי"
    if not _load_keys().get(provider):
        return f"לא נשמר מפתח של {PROVIDERS[provider]['company']}"
    if not provider_model(provider):
        return f"לא נבחר מודל של {PROVIDERS[provider]['name']}"
    return None


def status() -> Dict[str, Any]:
    s = _settings()
    keys = _load_keys()
    out = {}
    for pid, p in PROVIDERS.items():
        k = keys.get(pid) or ""
        out[pid] = {**p, "has_key": bool(k), "key_hint": ("…" + k[-4:]) if k else "",
                    "model": provider_model(pid), "ready": ready(pid) is None, "why_not": ready(pid) or ""}
    return {"enabled": bool(s.get("enabled")), "consent_at": s.get("consent_at") or "", "providers": out}


def _request(provider: str, path: str, body: Optional[Dict[str, Any]], timeout: float) -> Dict[str, Any]:
    key = _load_keys().get(provider)
    if not key:
        raise CloudError(f"לא נשמר מפתח של {PROVIDERS[provider]['company']}")
    req = urllib.request.Request(PROVIDERS[provider]["base_url"] + path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        why = {401: "המפתח נדחה (לא תקין או בוטל)", 402: "אין יתרה (או שהמפתח נעול לחינם והבקשה בתשלום)",
               403: "אין הרשאה למודל הזה בחשבון", 404: "המודל לא נמצא בחשבון",
               429: "נגמרה המכסה להיום או שאין יתרה בחשבון",
               503: "השירות לא זמין כרגע"}.get(e.code, f"שגיאה {e.code}")
        raise CloudError(f"{PROVIDERS[provider]['name']}: {why}") from None
    except ValueError:
        raise CloudError(f"{PROVIDERS[provider]['name']}: תשובה לא קריאה") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise CloudError(f"{PROVIDERS[provider]['name']} לא עונה ({e.__class__.__name__})") from None
    # some gateways report a failure inside an ordinary 200 answer (e.g. after a long wait): that is a failure,
    # so the agent goes on locally instead of retrying an empty answer
    if isinstance(data, dict) and data.get("error") and not data.get("choices") and not data.get("data"):
        er = data["error"]
        msg = (er.get("message") or er.get("code")) if isinstance(er, dict) else er
        raise CloudError(f"{PROVIDERS[provider]['name']}: {str(msg)[:160]}")
    return data


def test(provider: str) -> Dict[str, Any]:
    """Check the key without sending any project text: list the models the account may use."""
    if provider not in PROVIDERS:
        raise CloudError("ספק לא מוכר")
    s = _settings()
    if not s.get("enabled") or not s.get("consent_at"):
        raise CloudError("קודם צריך להפעיל את מסלול הענן ולאשר")
    data = _request(provider, "/models", None, 20)
    ids = sorted({str(m.get("id")) for m in data.get("data") or [] if m.get("id")})
    pre = PROVIDERS[provider]["prefix"]
    chat = [m for m in ids if m.startswith(pre) and not any(w in m for w in SKIP_WORDS)]
    security.audit("user", "cloud.test", provider, {"models": len(ids)})
    return {"ok": True, "models": chat or ids}


def chat_json(provider: str, system: str, user: str, *, actor: str, timeout: Optional[float] = None,
              meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    why = ready(provider)
    if why:
        raise CloudError(why)
    model = provider_model(provider)
    body: Dict[str, Any] = {"model": model, "temperature": 0.4, "response_format": {"type": "json_object"},
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    t0 = time.time()
    tmo = float(timeout or _settings().get("timeout_s") or 120)
    try:
        data = _request(provider, "/chat/completions", body, tmo)
    except CloudError as e:
        if "שגיאה 400" not in str(e):
            security.audit(actor, "cloud.chat", f"{provider}/{model}", {"error": str(e)[:200],
                                                                       "chars_out": len(system) + len(user)}, ok=False)
            raise
        body.pop("response_format")  # some models refuse the JSON switch: ask again without it
        data = _request(provider, "/chat/completions", body, tmo)
    if not data.get("choices"):
        raise CloudError(f"{PROVIDERS[provider]['name']}: חזרה תשובה ריקה")
    text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if meta is not None:
        u = data.get("usage") or {}
        meta.update({"tokens_in": u.get("prompt_tokens"), "tokens_out": u.get("completion_tokens"),
                     "model": model})
    security.audit(actor, "cloud.chat", f"{provider}/{model}",
                   {"chars_out": len(system) + len(user), "chars_back": len(text), "sec": round(time.time() - t0, 1)})
    s = text.strip()
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end < start:
        raise ValueError("התשובה מהענן לא הייתה במבנה מסודר")
    return json.loads(s[start:end + 1])


def agent_provider(agent: Dict[str, Any]) -> Optional[str]:
    m = str(agent.get("model") or "")
    return m.split(":", 1)[1] if m.startswith("cloud:") and m.split(":", 1)[1] in PROVIDERS else None


def label(model: str) -> str:
    if model.startswith("cloud:") and model[6:] in PROVIDERS:
        return PROVIDERS[model[6:]]["name"]
    return {"template": "תבנית"}.get(model, "מקומי")
