"""The user's own "AI studio" (ai-video-agent/scripts/studio_web.py, port 8770), opened inside this studio.

Only that one script is run, with the python that ran it before (or a known system/conda python), as
``python scripts/studio_web.py`` from its project folder — no shell, no arguments, nothing installed. It is
started only when the user opens the AI-studio screen. "כבה שרת" (and its own stop button) stops it too, so
nothing is left running and no Terminal is needed to turn it off.
"""
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, security

_lock = threading.Lock()
NAME = "studio_web.py"


def _home() -> Path:
    return Path(os.environ.get("HOME") or str(Path.home()))


def _cfg() -> Dict[str, Any]:
    return config.load_settings()["ai_studio"]


def port() -> int:
    try:
        return int(_cfg().get("port") or 8770)
    except (TypeError, ValueError):
        return 8770


def url() -> str:
    return f"http://127.0.0.1:{port()}/"


def _valid_script(p: Path) -> bool:
    """Only a file called studio_web.py, inside the user's home folder, not reached through a link."""
    try:
        r = p.resolve()
        return (p.name == NAME and r.is_file() and not p.is_symlink()
                and str(r).startswith(str(_home().resolve()) + os.sep))
    except OSError:
        return False


def script() -> Optional[Path]:
    c = (_cfg().get("script") or "").strip()
    for p in ([Path(os.path.expanduser(c))] if c else []) + [_home() / "ai-video-agent" / "scripts" / NAME]:
        if _valid_script(p):
            return p.resolve()
    return None


def _running_python() -> Optional[Path]:
    """The python that runs the AI studio right now (started by the user), to use the same one next time."""
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=5).stdout
        pid = next((ln.split()[0] for ln in ps.splitlines() if ln.rstrip().endswith(f"scripts/{NAME}")), None)
        if not pid or not pid.isdigit():
            return None
        out = subprocess.run(["lsof", "-a", "-p", pid, "-d", "txt", "-Fn"], capture_output=True, text=True,
                             timeout=5).stdout
        exe = next((ln[1:] for ln in out.splitlines() if ln.startswith("n") and "/bin/python" in ln), None)
        return Path(exe) if exe else None
    except (OSError, subprocess.SubprocessError):
        return None


def candidate_pythons() -> List[Path]:
    h = _home()
    c = [Path(os.path.expanduser(_cfg().get("python") or ""))] if _cfg().get("python") else []
    c += [h / "miniconda3" / "bin" / "python3", h / "anaconda3" / "bin" / "python3", h / "miniforge3" / "bin" / "python3",
          Path("/opt/homebrew/bin/python3"), Path("/usr/local/bin/python3"), Path("/usr/bin/python3")]
    return [p for p in c if str(p) and p.is_file() and os.access(p, os.X_OK)]


def reachable(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url(), timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def status() -> Dict[str, Any]:
    sc = script()
    return {"url": url(), "port": port(), "running": reachable(), "script": str(sc) if sc else None,
            "enabled": bool(_cfg().get("enabled", True)),
            "why_he": None if sc else "לא מצאתי את הסטודיו AI (ai-video-agent/scripts/studio_web.py) בתיקיית הבית."}


def remember() -> None:
    """While it runs, remember its python (so a later start uses exactly what worked)."""
    if _cfg().get("python"):
        return
    py = _running_python()
    if py:
        config.save_settings({"ai_studio": {"python": str(py)}})


def start(log_dir: Path) -> Dict[str, Any]:
    with _lock:
        if reachable():
            remember()
            return {"ok": True, "started": False, **status()}
        if not _cfg().get("enabled", True):
            return {"ok": False, "error": "הפעלת הסטודיו AI מתוך האולפן כבויה בהגדרות", **status()}
        sc = script()
        if not sc:
            return {"ok": False, "error": status()["why_he"], **status()}
        pys = candidate_pythons()
        if not pys:
            return {"ok": False, "error": "לא נמצא python3 להפעלת הסטודיו AI", **status()}
        py = pys[0]
        log_dir.mkdir(parents=True, exist_ok=True)
        out = open(log_dir / "aistudio.log", "ab")
        argv = [str(py), str(sc.relative_to(sc.parent.parent))]
        proc = subprocess.Popen(argv, cwd=str(sc.parent.parent), stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        security.audit("user", "aistudio.start", str(sc), {"python": str(py), "pid": proc.pid})
        for _ in range(40):
            if reachable(1.0):
                return {"ok": True, "started": True, **status()}
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        return {"ok": False, "error": "הסטודיו AI לא עלה. הפרטים ביומן: studio-data/logs/aistudio.log", **status()}


def _listeners() -> List[int]:
    """PIDs listening on the AI studio's port whose command is that same script — nothing else is touched."""
    try:
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{port()}", "-sTCP:LISTEN", "-t"], capture_output=True,
                             text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for tok in out.split():
        if not tok.isdigit():
            continue
        try:
            cmd = subprocess.run(["ps", "-p", tok, "-o", "command="], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        if is_studio_command(cmd):
            pids.append(int(tok))
    return pids


def is_studio_command(cmd: str) -> bool:
    parts = cmd.strip().split()
    return len(parts) >= 2 and parts[-1].replace("\\", "/").endswith("scripts/" + NAME) and "python" in parts[0].lower()


def stop() -> Dict[str, Any]:
    import signal
    pids = _listeners()
    if not pids:
        return {"ok": True, "he": "הסטודיו AI לא פועל."}
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    security.audit("user", "aistudio.stop", "", {"pids": pids})
    return {"ok": True, "he": "הסטודיו AI נכבה."}
