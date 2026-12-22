"""Local-only security: session token, Host/Origin checks, safe paths, audit log.

* The server binds to 127.0.0.1 only.
* Every /api request needs the session cookie (set once from the one-time
  launch link that Start-Studio.command opens) or the X-Studio-Token header.
* Host must be 127.0.0.1/localhost on our port (blocks DNS rebinding).
* Requests that change state must come from our own Origin (blocks other
  web pages from sending commands to the local server).
"""
import os
import re
import secrets
import stat
import unicodedata
from pathlib import Path
from typing import Any, Optional

from . import config, db

TOKEN_FILE = config.DATA_DIR / ".session-token"
COOKIE = "studio_session"


def load_or_create_token() -> str:
    config.ensure_dirs()
    if TOKEN_FILE.exists():
        t = TOKEN_FILE.read_text().strip()
        if len(t) >= 32:
            return t
    t = secrets.token_urlsafe(32)
    TOKEN_FILE.write_text(t)
    os.chmod(TOKEN_FILE, 0o600)
    return t


def allowed_hosts(port: int):
    return {f"127.0.0.1:{port}", f"localhost:{port}"}


def allowed_origins(port: int):
    return {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}


class PathError(ValueError):
    pass


SAFE_NAME = re.compile(r"[^\w֐-׿.\- ]+", re.UNICODE)

ALLOWED_EXT = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".heic", ".bmp"},
    "video": {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"},
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".flac", ".aif", ".aiff", ".ogg"},
    "text": {".txt", ".md", ".srt", ".json"},
}


def kind_for_ext(ext: str) -> Optional[str]:
    ext = ext.lower()
    for k, exts in ALLOWED_EXT.items():
        if ext in exts:
            return k
    return None


def sanitize_filename(name: str) -> str:
    name = unicodedata.normalize("NFC", name or "")
    name = name.replace("\\", "/").split("/")[-1]  # drop any directory part
    name = name.replace("\x00", "")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = SAFE_NAME.sub("_", stem).strip(" .") or "file"
    ext = re.sub(r"[^A-Za-z0-9]", "", ext)[:12]
    stem = stem[:80]
    return f"{stem}.{ext}" if ext else stem


def safe_join(root: Path, *parts: str) -> Path:
    """Join below root and refuse anything that escapes it (.., absolute
    paths or symbolic links pointing outside)."""
    root_r = Path(os.path.realpath(root))
    for p in parts:
        if p is None:
            raise PathError("נתיב חסר")
        if os.path.isabs(p) or ".." in Path(p).parts:
            raise PathError("נתיב לא חוקי: יציאה מתיקיית הפרויקט נחסמה")
    candidate = root_r.joinpath(*parts)
    real = Path(os.path.realpath(candidate))
    if os.path.commonpath([str(real), str(root_r)]) != str(root_r):
        raise PathError("נתיב לא חוקי: יציאה מתיקיית הפרויקט נחסמה")
    # refuse symlinks anywhere along the path inside the root
    cur = root_r
    for part in real.relative_to(root_r).parts:
        cur = cur / part
        if cur.exists() and stat.S_ISLNK(os.lstat(cur).st_mode):
            raise PathError("קישור סמלי נחסם")
    return real


def is_within(root: Path, target: Path) -> bool:
    try:
        r = os.path.realpath(root)
        t = os.path.realpath(target)
        return os.path.commonpath([r, t]) == r
    except Exception:
        return False


SECRET_KEYS = re.compile(r"(api[_-]?key|token|secret|password|authorization)", re.I)


def scrub(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: ("***" if SECRET_KEYS.search(str(k)) else scrub(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [scrub(x) for x in v[:50]]
    if isinstance(v, str) and len(v) > 400:
        return v[:400] + "…"
    return v


def audit(actor: str, action: str, target: str = "", detail: Any = None, ok: bool = True) -> None:
    try:
        db.x("INSERT INTO audit(ts,actor,action,target,detail,ok) VALUES(?,?,?,?,?,?)",
             (db.now(), actor, action, target, db.jdump(scrub(detail)) if detail is not None else "", 1 if ok else 0))
    except Exception:
        pass
