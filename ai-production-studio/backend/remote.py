"""Access from the user's phone, through Tailscale (a private network of the user's own devices only).

Off by default. When the user turns it on:
* The server still listens on 127.0.0.1 only. `tailscale serve` (never `funnel`) passes requests from the
  user's own Tailscale devices to it over HTTPS, at https://<this-mac>.<tailnet>.ts.net.
* A phone gets in only after pairing: a 6-digit code shown on this computer, valid 10 minutes, 5 tries.
  The phone then holds its own device key (a cookie); the computer keeps only a hash of it and can revoke it.
* Pairing codes are made only on the computer itself, never from a phone.
* The user's AI studio (port 8770) is passed on too, at https://<host>:8443, only if the user asks for it,
  through a small gateway in this studio (127.0.0.1:8771) that lets in only paired phones and speaks to the AI
  studio as the computer itself does (the AI studio is not changed; it keeps refusing everything else).
* While it is on (or while a production runs) the computer is kept awake with macOS `caffeinate`.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

from . import config, db, security

COOKIE = "studio_device"
CODE_TTL = 600
CODE_TRIES = 5
AI_PORT = 8443          # the AI studio on the phone: https://<host>:8443
AI_PROXY_PORT = 8771    # → this studio's gateway on 127.0.0.1, which lets in only paired phones
HOST_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net$")
TS_PATHS = ["/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/usr/local/bin/tailscale",
            "/opt/homebrew/bin/tailscale"]

_lock = threading.Lock()
_code: Dict[str, Any] = {}          # {"hash", "until", "tries"}


# ---------------------------------------------------------------- settings

def _cfg() -> Dict[str, Any]:
    r = config.load_settings().get("remote") or {}
    return {"enabled": bool(r.get("enabled")), "host": r.get("host") or "", "aistudio": bool(r.get("aistudio")),
            "keep_awake": r.get("keep_awake", True) is not False, "devices": list(r.get("devices") or [])}


def _save(**kw) -> None:
    st = config.load_settings()
    config.save_settings({"remote": {**(st.get("remote") or {}), **kw}})
    _hc["t"] = 0.0


_hc: Dict[str, Any] = {"t": 0.0, "v": ""}


def host() -> str:
    """The phone address while phone access is on ("" when off); read at most every 2 seconds."""
    if time.time() - _hc["t"] > 2:
        c = _cfg()
        _hc.update(t=time.time(), v=c["host"] if c["enabled"] and HOST_RE.fullmatch(c["host"] or "") else "")
    return _hc["v"]


def allowed_host(h: str) -> bool:
    """The Host header of a request that came through `tailscale serve` (https: port 443 or the AI studio's)."""
    hh = host()
    return bool(hh) and h in (hh, f"{hh}:443")


def origin_ok(origin: Optional[str]) -> bool:
    hh = host()
    return bool(hh) and origin == f"https://{hh}"


# ---------------------------------------------------------------- tailscale

def ts_cmd() -> Optional[str]:
    env = os.environ.get("STUDIO_TAILSCALE", "")   # the tests' stand-in; still only a file named "tailscale"
    for p in ([env] if env else []) + TS_PATHS:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    w = shutil.which("tailscale")
    return w if w and os.path.basename(w).lower() == "tailscale" else None


def _ts(args: List[str], timeout: int = 20) -> subprocess.CompletedProcess:
    cmd = ts_cmd()
    if not cmd:
        raise RuntimeError("Tailscale לא מותקן במחשב הזה")
    r = subprocess.run([cmd, *args], capture_output=True, text=True, timeout=timeout)
    security.audit("system", "tool.run", "tailscale", {"args": args, "rc": r.returncode})
    return r


def status() -> Dict[str, Any]:
    c = _cfg()
    out: Dict[str, Any] = {"installed": bool(ts_cmd()), "running": False, "host": "", "enabled": c["enabled"],
                           "aistudio": c["aistudio"], "keep_awake": c["keep_awake"], "awake": awake_on(),
                           "devices": [{k: d.get(k) for k in ("id", "name", "created", "last_seen")}
                                       for d in c["devices"]]}
    if not out["installed"]:
        out["why_he"] = "Tailscale לא מותקן. מתקינים אותו פעם אחת במחשב ובטלפון (חינם)."
        return out
    try:
        r = _ts(["status", "--json"])
        j = json.loads(r.stdout or "{}")
    except Exception as e:  # noqa: BLE001
        out["why_he"] = f"לא הצלחתי לקרוא את מצב Tailscale: {str(e)[:120]}"
        return out
    out["running"] = j.get("BackendState") == "Running"
    dns = ((j.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    out["host"] = dns if HOST_RE.fullmatch(dns) else ""
    if not out["running"]:
        out["why_he"] = "Tailscale מותקן אבל לא מחובר. פתח אותו במחשב והתחבר."
    elif not out["host"]:
        out["why_he"] = "ל־Tailscale אין עדיין שם למחשב (MagicDNS כבוי). מפעילים אותו באתר של Tailscale."
    if out["enabled"]:
        out["url"] = f"https://{c['host']}"
        if c["aistudio"]:
            out["aistudio_url"] = f"https://{c['host']}:{AI_PORT}/"
    return out


def enable(aistudio: bool = False) -> Dict[str, Any]:
    st = status()
    if not st["installed"] or not st["running"] or not st["host"]:
        return {"ok": False, "he": st.get("why_he") or "Tailscale לא מוכן"}
    # only the user's own devices: `serve`, never `funnel` (which would open it to the internet)
    r = _ts(["serve", "--bg", "--https=443", f"http://127.0.0.1:{config.PORT}"], timeout=60)
    if r.returncode != 0:
        return {"ok": False, "he": "Tailscale סירב להעביר את האולפן: " + (r.stderr or r.stdout)[:300]}
    if aistudio:
        start_ai_proxy()
        r2 = _ts(["serve", "--bg", f"--https={AI_PORT}", f"http://127.0.0.1:{AI_PROXY_PORT}"], timeout=60)
        if r2.returncode != 0:
            aistudio = False
    _save(enabled=True, host=st["host"], aistudio=aistudio)
    security.audit("user", "remote.enable", st["host"], {"aistudio": aistudio})
    return {"ok": True, "url": f"https://{st['host']}", "he": "הגישה מהטלפון פועלת. עכשיו צור קוד צימוד לטלפון."}


def disable() -> Dict[str, Any]:
    c = _cfg()
    if ts_cmd():
        for port in (443, AI_PORT):
            try:
                _ts(["serve", f"--https={port}", "off"])
            except Exception:  # noqa: BLE001
                pass
    _save(enabled=False, aistudio=False)
    security.audit("user", "remote.disable", c["host"])
    return {"ok": True, "he": "הגישה מהטלפון כבויה. האולפן שוב פתוח רק במחשב הזה."}


# ---------------------------------------------------------------- pairing

def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def new_code() -> Dict[str, Any]:
    if not host():
        raise ValueError("קודם מפעילים את הגישה מהטלפון")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    with _lock:
        _code.clear()
        _code.update({"hash": _h(code), "until": time.time() + CODE_TTL, "tries": 0})
    security.audit("user", "remote.pair_code", "")
    return {"code": code, "until": round(time.time() + CODE_TTL), "url": f"https://{host()}/pair"}


def pair(code: str, name: str) -> Optional[str]:
    """A right code gives the phone its own device key; the code works once. Returns the key or None."""
    with _lock:
        if not _code or time.time() > _code["until"] or _code["tries"] >= CODE_TRIES:
            _code.clear()
            return None
        if not secrets.compare_digest(_h(re.sub(r"\D", "", code or "")), _code["hash"]):
            _code["tries"] += 1
            security.audit("unknown", "remote.pair_failed", "", {"tries": _code["tries"]}, ok=False)
            return None
        _code.clear()
    key = secrets.token_urlsafe(32)
    name = re.sub(r"[^\w֐-׿ .\-]", "", name or "")[:40] or "טלפון"
    dev = {"id": "d_" + secrets.token_hex(4), "name": name, "hash": _h(key), "created": db.now(), "last_seen": db.now()}
    _save(devices=_cfg()["devices"] + [dev])
    security.audit("user", "remote.paired", dev["id"], {"name": name})
    return key


_seen: Dict[str, float] = {}


def device_for(key: str) -> Optional[Dict[str, Any]]:
    if not key:
        return None
    hk = _h(key)
    for d in _cfg()["devices"]:
        if secrets.compare_digest(d.get("hash", ""), hk):
            if time.time() - _seen.get(d["id"], 0) > 300:   # "last seen", written at most every 5 minutes
                _seen[d["id"]] = time.time()
                _save(devices=[{**x, "last_seen": db.now()} if x["id"] == d["id"] else x for x in _cfg()["devices"]])
            return d
    return None


def revoke(dev_id: str) -> Dict[str, Any]:
    devs = _cfg()["devices"]
    left = [d for d in devs if d["id"] != dev_id]
    if len(left) == len(devs):
        raise ValueError("מכשיר לא נמצא")
    _save(devices=left)
    security.audit("user", "remote.revoke", dev_id)
    return {"ok": True}


# ---------------------------------------------------------------- keep the computer awake

_awake: Dict[str, Any] = {"proc": None}


def awake_on() -> bool:
    p = _awake.get("proc")
    return bool(p and p.poll() is None)


def _want_awake() -> bool:
    c = _cfg()
    if not c["keep_awake"]:
        return False
    if c["enabled"]:
        return True
    from . import projects
    try:
        return any((projects.get(p["id"]).get("production") or {}).get("active") for p in projects.list_all())
    except Exception:  # noqa: BLE001
        return False


def awake_tick() -> None:
    want = _want_awake()
    caf = "/usr/bin/caffeinate"
    if want and not awake_on() and os.path.isfile(caf):
        # -i: no idle sleep while this studio runs (-w: it ends by itself if the studio stops)
        _awake["proc"] = subprocess.Popen([caf, "-i", "-w", str(os.getpid())])
        security.audit("system", "remote.keep_awake", "on")
    elif not want and awake_on():
        _awake["proc"].terminate()
        _awake["proc"] = None
        security.audit("system", "remote.keep_awake", "off")


def start_awake_loop() -> None:
    def loop():
        while True:
            try:
                awake_tick()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(60)
    threading.Thread(target=loop, name="keep-awake", daemon=True).start()


# ---------------------------------------------------------------- the AI studio for paired phones

_proxy: Dict[str, Any] = {"srv": None}
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
        "transfer-encoding", "upgrade", "host", "origin", "referer", "cookie"}


def _proxy_handler():
    import http.client
    from http.server import BaseHTTPRequestHandler

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # noqa: D401 — quiet
            pass

        def _deny(self, code, msg):
            body = msg.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _go(self):
            hh = host()
            if not hh or not _cfg()["aistudio"] or (self.headers.get("Host") or "") != f"{hh}:{AI_PORT}":
                return self._deny(403, "Host not allowed")
            ck = {}
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                ck[k] = v
            if not device_for(ck.get(COOKIE, "")):
                return self._deny(401, "הטלפון לא מצומד. פתח קודם את האולפן בטלפון והתחבר.")
            origin = self.headers.get("Origin")
            if origin and origin != f"https://{hh}:{AI_PORT}":
                return self._deny(403, "בקשה ממקור לא מורשה נחסמה")
            from . import aistudio as ai
            port = ai.port()
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            hdr = {k: v for k, v in self.headers.items() if k.lower() not in _HOP}
            hdr["Host"] = f"127.0.0.1:{port}"
            if origin:
                hdr["Origin"] = f"http://127.0.0.1:{port}"
            try:
                up = http.client.HTTPConnection("127.0.0.1", port, timeout=600)
                up.request(self.command, self.path, body=body, headers=hdr)
                r = up.getresponse()
            except OSError:
                return self._deny(502, "הסטודיו AI לא פועל כרגע במחשב")
            data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in _HOP and k.lower() != "content-length":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
            up.close()

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _go

    return H


def start_ai_proxy() -> bool:
    if _proxy["srv"]:
        return True
    from http.server import ThreadingHTTPServer
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", AI_PROXY_PORT), _proxy_handler())
    except OSError:
        return False
    srv.daemon_threads = True
    _proxy["srv"] = srv
    threading.Thread(target=srv.serve_forever, name="ai-proxy", daemon=True).start()
    return True


PAIR_PAGE = """<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>צימוד טלפון — אולפן הפקה AI</title>
<style>body{font-family:-apple-system,system-ui,sans-serif;background:#0b0f1a;color:#e8ecf5;display:grid;place-items:center;
min-height:100vh;margin:0}form{background:#141a2b;padding:28px;border-radius:16px;width:min(360px,90vw)}
h2{margin:0 0 6px}p{color:#9aa4bd;font-size:14px}input{width:100%;box-sizing:border-box;font-size:22px;padding:12px;
margin:8px 0;border-radius:10px;border:1px solid #2a3350;background:#0b0f1a;color:#fff;text-align:center;letter-spacing:4px}
input[name=name]{font-size:16px;letter-spacing:0}button{width:100%;font-size:18px;padding:12px;border:0;border-radius:10px;
background:#6d5dfc;color:#fff;margin-top:8px}.err{color:#ff8a8a}</style></head><body>
<form method="post" action="/pair"><h2>📱 צימוד טלפון</h2>
<p>במחשב: הגדרות ← ״גישה מהטלפון״ ← ״צור קוד צימוד״. הקלד כאן את 6 הספרות.</p>%ERR%
<input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="000000" required>
<input name="name" placeholder="שם המכשיר (למשל: האייפון שלי)" maxlength="40">
<button type="submit">חבר את הטלפון</button></form></body></html>"""
