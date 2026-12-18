"""Starts the user's own ComfyUI in the background when the studio needs it (no Terminal window), and stops it
again with the studio. Only the ComfyUI folder the user has (found once, or chosen in Settings) is run, with a
fixed argument list: python main.py --listen 127.0.0.1 --port N [+ known memory flags]. Nothing is installed.
"""
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import config, security, tools

PID_FILE = "comfyui.pid"
# extra launch flags we keep when ComfyUI was already running with them (memory tuning only, never paths)
SAFE_FLAGS = {"--lowvram", "--normalvram", "--highvram", "--novram", "--cpu-vae", "--disable-smart-memory",
              "--use-split-cross-attention", "--use-pytorch-cross-attention", "--use-quad-cross-attention",
              "--force-fp32", "--fp32-vae", "--bf16-vae", "--fp16-vae", "--bf16-unet", "--fp16-unet", "--fp32-text-enc"}
VALUE_FLAGS = {"--reserve-vram": r"^\d+(\.\d+)?$", "--preview-method": r"^(none|auto|latent2rgb|taesd)$"}
_lock = threading.Lock()


def _home() -> Path:
    return Path(os.environ.get("HOME") or str(Path.home()))


def _cfg() -> Dict[str, Any]:
    return config.load_settings()["comfyui"]


def _port() -> int:
    u = urllib.parse.urlparse(_cfg()["url"])
    return u.port or 8188


def _is_comfy_dir(d: Path) -> bool:
    return (d / "main.py").is_file() and (d / "comfy").is_dir()


def candidate_dirs() -> List[Path]:
    h = _home()
    out = []
    for d in (h / "ComfyUI", h / "ai-video-agent" / "ComfyUI", h / "Documents" / "ComfyUI", h / "comfy" / "ComfyUI"):
        if _is_comfy_dir(d) and d not in out:
            out.append(d)
    return out


def candidate_pythons(d: Path) -> List[Path]:
    h = _home()
    c = [d / "venv" / "bin" / "python", d / ".venv" / "bin" / "python", d / "env" / "bin" / "python"]
    for conda in (h / "miniconda3", h / "anaconda3", h / "miniforge3", Path("/opt/homebrew/Caskroom/miniconda/base")):
        c.append(conda / "bin" / "python")
        envs = conda / "envs"
        if envs.is_dir():
            c += sorted(e / "bin" / "python" for e in envs.iterdir())
    c += [Path("/opt/homebrew/bin/python3"), Path("/usr/local/bin/python3")]
    return [p for p in c if p.is_file() and os.access(p, os.X_OK)]


def _python_ok(py: Path, d: Path) -> bool:
    try:
        r = subprocess.run([str(py), "-c", "import torch, aiohttp, yaml, safetensors"], cwd=str(d),
                           capture_output=True, timeout=120)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def remember_running() -> None:
    """While ComfyUI is running (started by the user), remember its folder and python for next time."""
    c = _cfg()
    if c.get("dir") and c.get("python"):
        return
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return
    for line in ps.splitlines():
        parts = line.strip().split()
        if len(parts) < 3 or not any(p.endswith("main.py") for p in parts[1:3]) or "python" not in parts[1].lower():
            continue
        pid, exe = parts[0], parts[1]
        d: Optional[Path] = None
        if parts[2].startswith("/") and parts[2].endswith("main.py"):
            d = Path(parts[2]).parent
        else:
            try:
                out = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"], capture_output=True, text=True,
                                     timeout=5).stdout
                n = [l[1:] for l in out.splitlines() if l.startswith("n")]
                d = Path(n[0]) if n else None
            except (OSError, subprocess.SubprocessError):
                d = None
        if d and _is_comfy_dir(d) and Path(exe).is_absolute() and Path(exe).is_file():
            flags = [p for p in parts[3:] if p in SAFE_FLAGS]
            config.save_settings({"comfyui": {"dir": str(d), "python": exe, "extra_args": flags}})
            security.audit("system", "comfyui.remember", str(d), {"python": exe, "flags": flags})
            return


def resolve() -> Dict[str, Any]:
    """Which ComfyUI would be started: {"ok", "dir", "python", "why"}. Probes pythons once and remembers the answer."""
    c = _cfg()
    d = Path(c["dir"]).expanduser() if c.get("dir") else None
    if d and not _is_comfy_dir(d):
        return {"ok": False, "why": f"בתיקייה {d} אין ComfyUI (חסר main.py)"}
    dirs = [d] if d else candidate_dirs()
    if not dirs:
        return {"ok": False, "why": "לא מצאתי תיקיית ComfyUI (חיפשתי ב־~/ComfyUI ועוד). בחר אותה בהגדרות."}
    py = Path(c["python"]).expanduser() if c.get("python") else None
    if py and py.is_file() and os.access(py, os.X_OK):
        return {"ok": True, "dir": str(dirs[0]), "python": str(py)}
    for dd in dirs:
        for p in candidate_pythons(dd):
            if _python_ok(p, dd):
                config.save_settings({"comfyui": {"dir": str(dd), "python": str(p)}})
                security.audit("system", "comfyui.found", str(dd), {"python": str(p)})
                return {"ok": True, "dir": str(dd), "python": str(p)}
    return {"ok": False, "why": "מצאתי את ComfyUI אבל לא python שמותקן בו torch. בחר את ה־python בהגדרות."}


def can_launch() -> bool:
    c = _cfg()
    return bool(c.get("autostart", True)) and bool(c.get("enabled", True)) and (
        bool(c.get("dir")) or bool(candidate_dirs()))


def _args(port: int) -> List[str]:
    c = _cfg()
    extra: List[str] = []
    xs = list(c.get("extra_args") or [])
    i = 0
    while i < len(xs):
        a = str(xs[i])
        if a in SAFE_FLAGS:
            extra.append(a)
        elif a in VALUE_FLAGS and i + 1 < len(xs) and re.match(VALUE_FLAGS[a], str(xs[i + 1])):
            extra += [a, str(xs[i + 1])]
            i += 1
        i += 1
    return ["main.py", "--listen", "127.0.0.1", "--port", str(port)] + extra


def _pidfile() -> Path:
    return config.DATA_DIR / PID_FILE


def ours_running() -> Optional[int]:
    try:
        pid = int(_pidfile().read_text().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def _up() -> bool:
    from . import comfy
    return comfy.test_connection().get("ok", False)


def ensure(log: Callable[[str], None] = lambda s: None, cancel: Callable[[], bool] = lambda: False,
           wait_s: float = 240) -> None:
    """Make sure ComfyUI answers; start the user's own copy in the background if it does not. Raises ComfyError."""
    from . import comfy
    if _up():
        return
    if not can_launch():
        raise comfy.ComfyError(f"שרת ComfyUI לא זמין ב־{comfy.base_url()}. הפעל אותו, או סמן בהגדרות "
                               "״להפעיל את ComfyUI אוטומטית״.", "unavailable")
    with _lock:
        if not _up():
            if not ours_running():
                r = resolve()
                if not r["ok"]:
                    raise comfy.ComfyError("לא הצלחתי להפעיל את ComfyUI: " + r["why"], "unavailable")
                port = _port()
                args = _args(port)
                config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
                logf = open(config.LOGS_DIR / "comfyui.log", "ab")
                env = tools.child_env()
                env.pop("STUDIO_TOKEN", None)
                env["PYTORCH_ENABLE_MPS_FALLBACK"] = env.get("PYTORCH_ENABLE_MPS_FALLBACK", "1")
                p = subprocess.Popen([r["python"]] + args, cwd=r["dir"], stdout=logf, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True, env=env)
                logf.close()
                _pidfile().write_text(str(p.pid))
                security.audit("system", "comfyui.start", r["dir"], {"python": r["python"], "args": args, "pid": p.pid})
                log(f"מפעיל את ComfyUI ברקע ({r['dir']}) — טעינה ראשונה לוקחת עד דקה או שתיים…")
            t0 = time.time()
            while time.time() - t0 < wait_s:
                if cancel():
                    raise comfy.ComfyError("בוטל", "cancelled")
                if _up():
                    log(f"ComfyUI מוכן ({int(time.time() - t0)} שניות)")
                    return
                if not ours_running():
                    raise comfy.ComfyError("ComfyUI נסגר מיד אחרי ההפעלה. פרטים ביומן: "
                                           + str(config.LOGS_DIR / "comfyui.log"), "unavailable")
                time.sleep(2)
            raise comfy.ComfyError("ComfyUI לא עלה תוך 4 דקות. פרטים ביומן: " + str(config.LOGS_DIR / "comfyui.log"),
                                   "unavailable")


def stop_ours() -> bool:
    """Stop the ComfyUI the studio started (never one the user started by hand)."""
    pid = ours_running()
    try:
        _pidfile().unlink()
    except OSError:
        pass
    if not pid:
        return False
    try:
        cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True,
                             timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        cmd = ""
    if "main.py" not in cmd:
        return False
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return False
    security.audit("system", "comfyui.stop", str(pid))
    return True


def status() -> Dict[str, Any]:
    c = _cfg()
    return {"autostart": bool(c.get("autostart", True)), "dir": c.get("dir") or "", "python": c.get("python") or "",
            "candidates": [str(d) for d in candidate_dirs()], "started_by_studio": bool(ours_running()),
            "running": _up()}
