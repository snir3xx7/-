"""Approved local tools only. Every external program is called with a fixed
argument list (never through a shell) and every call is logged.

Allowed executables: ffmpeg, ffprobe, the configured MLX command, the
macOS ``open`` command for the Finder bridge, and the configured speech Python
running only the studio's own whisper_run.py. Nothing else can be started.
"""
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import config, security

SEARCH_DIRS = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/opt/local/bin"]

_procs: Dict[str, subprocess.Popen] = {}
_procs_lock = threading.Lock()


class ToolError(RuntimeError):
    def __init__(self, msg: str, kind: str = "tool_failed"):
        super().__init__(msg)
        self.kind = kind


class Cancelled(RuntimeError):
    pass


def find_all(name: str) -> List[str]:
    found: List[str] = []
    for d in SEARCH_DIRS:
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            rp = os.path.realpath(p)
            if rp not in [os.path.realpath(f) for f in found]:
                found.append(p)
    w = shutil.which(name)
    if w and os.path.realpath(w) not in [os.path.realpath(f) for f in found]:
        found.append(w)
    return found


def tool_path(name: str) -> Optional[str]:
    s = config.load_settings()
    chosen = (s.get("tools") or {}).get(name) or ""
    if chosen and os.path.isfile(chosen) and os.access(chosen, os.X_OK) and os.path.basename(chosen).startswith(name):
        return chosen
    allf = find_all(name)
    return allf[0] if allf else None


def ffmpeg() -> str:
    p = tool_path("ffmpeg")
    if not p:
        raise ToolError("FFmpeg לא נמצא. ראה מסך ״חיבורים״.", "tool_missing")
    return p


def ffprobe() -> str:
    p = tool_path("ffprobe")
    if not p:
        raise ToolError("FFprobe לא נמצא. ראה מסך ״חיבורים״.", "tool_missing")
    return p


_filters_cache: Optional[set] = None


def ffmpeg_filters() -> set:
    global _filters_cache
    if _filters_cache is None:
        try:
            out = subprocess.run([ffmpeg(), "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20).stdout
            names = set()
            # " TSC name  V->V  description": FFmpeg ≤7 prints 3 flag characters, FFmpeg 8 prints 2
            for line in out.splitlines():
                m = re.match(r"^\s*[.A-Z|]{2,4}\s+(\w+)\s+\S*->\S*", line)
                if m:
                    names.add(m.group(1))
            _filters_cache = names
        except Exception:
            _filters_cache = set()
    return _filters_cache


def child_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment for a tool the studio starts. Opened by a double click, the studio gets macOS's bare PATH
    (/usr/bin:/bin:...), so a tool that looks for ffmpeg itself (LTX) would not find the one the studio uses:
    the folders of the studio's own ffmpeg/ffprobe and the usual install folders go on its PATH."""
    env = {**os.environ, **(extra or {})}
    have = [d for d in (env.get("PATH") or "").split(os.pathsep) if d]
    add: List[str] = []
    for name in ("ffmpeg", "ffprobe"):
        try:
            t = tool_path(name)
        except Exception:  # noqa: BLE001
            t = None
        if t:
            add.append(os.path.dirname(t))
    add += [d for d in SEARCH_DIRS if os.path.isdir(d)]
    for d in add:
        if d and d not in have:
            have.append(d)
    env["PATH"] = os.pathsep.join(have)
    return env


def run(args: List[str], *, job_id: Optional[str] = None, timeout: float = 3600,
        log: Optional[Callable[[str], None]] = None, actor: str = "tool",
        cancel_check: Optional[Callable[[], bool]] = None, cwd: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        on_err: Optional[Callable[[str], None]] = None) -> Tuple[int, str, str]:
    """on_err: called with each piece of the tool's stderr AS IT COMES (pieces end at a newline or a carriage
    return, so a progress bar redrawn in place arrives step by step, not all at the end)."""
    exe = args[0]
    base = os.path.basename(exe)
    s = config.load_settings()
    allowed = {"ffmpeg", "ffprobe", "open"}
    mlx_cmd = (s.get("mlx") or {}).get("command") or ""
    ltx_cmd = (s.get("ltx") or {}).get("command") or ""
    speech_ok = False
    if base.startswith("python"):
        from . import speech  # only the configured speech Python running the studio's own runner script
        speech_ok = speech.is_runner_call(args)
    if not (base in allowed or speech_ok or (mlx_cmd and os.path.realpath(exe) == os.path.realpath(mlx_cmd))
            or (ltx_cmd and os.path.realpath(exe) == os.path.realpath(ltx_cmd))):
        security.audit(actor, "tool.refused", base, {"reason": "not on approved tool list"}, ok=False)
        raise ToolError(f"הכלי {base} אינו ברשימת הכלים המאושרים", "not_allowed")
    for a in args:
        if not isinstance(a, str) or "\x00" in a:
            raise ToolError("ארגומנט לא חוקי", "bad_args")
    t0 = time.time()
    if log:
        log("$ " + " ".join(_short(a) for a in args))
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd,
                         stdin=subprocess.DEVNULL, errors="replace", env=child_env(env))
    if job_id:
        with _procs_lock:
            _procs[job_id] = p
    out_chunks: List[str] = []
    err_chunks: List[str] = []

    def reader(stream, sink):
        for line in iter(stream.readline, ""):
            sink.append(line)
        stream.close()

    def live_reader(stream, sink):
        import codecs
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        raw = stream.buffer
        pend = ""
        while True:
            b = raw.read1(4096)
            if not b:
                break
            t = dec.decode(b)
            sink.append(t)
            pend += t
            parts = re.split(r"[\r\n]", pend)
            pend = parts.pop()
            for piece in parts:
                if piece.strip():
                    try:
                        on_err(piece)
                    except Exception:  # noqa: BLE001 - a display helper never breaks the render
                        pass
        if pend.strip():
            try:
                on_err(pend)
            except Exception:  # noqa: BLE001
                pass
        stream.close()

    th1 = threading.Thread(target=reader, args=(p.stdout, out_chunks), daemon=True)
    th2 = threading.Thread(target=live_reader if on_err else reader, args=(p.stderr, err_chunks), daemon=True)
    th1.start(); th2.start()
    cancelled = False
    try:
        while p.poll() is None:
            if time.time() - t0 > timeout:
                p.kill()
                raise ToolError(f"{base}: חרג מזמן מוקצב ({int(timeout)} שניות)", "timeout")
            if cancel_check and cancel_check():
                p.terminate()
                try:
                    p.wait(5)
                except Exception:
                    p.kill()
                cancelled = True
                break
            time.sleep(0.1)
    finally:
        th1.join(2); th2.join(2)
        if job_id:
            with _procs_lock:
                _procs.pop(job_id, None)
    out, err = "".join(out_chunks), "".join(err_chunks)
    security.audit(actor, "tool.run", base, {"args": [_short(a) for a in args[1:40]], "rc": p.returncode,
                                             "seconds": round(time.time() - t0, 2)}, ok=(p.returncode == 0))
    if cancelled:
        raise Cancelled("בוטל על ידי המשתמש")
    return p.returncode, out, err


def kill(job_id: str) -> bool:
    with _procs_lock:
        p = _procs.get(job_id)
    if p and p.poll() is None:
        p.terminate()
        return True
    return False


def _short(a: str) -> str:
    try:
        dd = str(config.DATA_DIR)
        if a.startswith(dd):
            a = "<data>" + a[len(dd):]
    except Exception:
        pass
    return a if len(a) < 300 else a[:300] + "…"


def rel(p: Path) -> str:
    return str(Path(p).resolve().relative_to(config.DATA_DIR))
