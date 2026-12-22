"""Non-invasive environment check. Reads versions and probes local ports;
installs nothing, changes nothing. Only looks in the relevant paths."""
import glob
import json
import os
import platform
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, tools

HOME = Path.home()


def _run(args: List[str], timeout: float = 8) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return (r.stdout or r.stderr).strip()
    except Exception:
        return ""


def _http_json(url: str, timeout: float = 2.0) -> Optional[Any]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}),
                                    timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace") or "null")
    except Exception:
        return None


def system_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {"os": platform.system(), "machine": platform.machine()}
    if platform.system() == "Darwin":
        info["macos_version"] = _run(["/usr/bin/sw_vers", "-productVersion"])
        info["chip"] = _run(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"])
        mem = _run(["/usr/sbin/sysctl", "-n", "hw.memsize"])
        info["memory_gb"] = round(int(mem) / 1024 ** 3) if mem.isdigit() else None
    else:
        info["macos_version"] = None
        info["chip"] = platform.processor() or platform.machine()
        try:
            with open("/proc/meminfo") as f:
                kb = int(f.readline().split()[1])
            info["memory_gb"] = round(kb / 1024 ** 2)
        except Exception:
            info["memory_gb"] = None
    du = shutil.disk_usage(str(config.DATA_DIR))
    info["disk_free_gb"] = round(du.free / 1024 ** 3, 1)
    info["disk_total_gb"] = round(du.total / 1024 ** 3, 1)
    info["data_dir"] = str(config.DATA_DIR)
    info["note_he"] = "הבדיקה רצה על המחשב שבו השרת פועל." if platform.system() == "Darwin" else \
        "השרת לא רץ על macOS כרגע — הנתונים מתייחסים למחשב הנוכחי."
    return info


def pythons() -> List[Dict[str, Any]]:
    out = []
    for name in ("python3", "python3.13", "python3.12", "python3.11", "python3.10", "python3.9"):
        for p in tools.find_all(name):
            rp = os.path.realpath(p)
            if any(os.path.realpath(o["path"]) == rp for o in out):
                continue
            out.append({"path": p, "version": _run([p, "--version"])})
    return out


def node() -> List[Dict[str, Any]]:
    return [{"path": p, "version": _run([p, "--version"])} for p in tools.find_all("node")]


def ffmpeg_tools() -> Dict[str, Any]:
    res: Dict[str, Any] = {}
    for name in ("ffmpeg", "ffprobe"):
        items = []
        for p in tools.find_all(name):
            v = _run([p, "-version"]).splitlines()
            items.append({"path": p, "version": v[0] if v else ""})
        res[name] = {"options": items, "selected": tools.tool_path(name)}
    if res["ffmpeg"]["selected"]:
        f = tools.ffmpeg_filters()
        res["ffmpeg"]["features"] = {k: (k in f) for k in
                                     ("xfade", "drawtext", "subtitles", "blackdetect", "freezedetect", "alimiter",
                                      "scdet", "showwavespic")}
    return res


def comfyui(url: Optional[str] = None) -> Dict[str, Any]:
    s = config.load_settings()
    url = (url or s["comfyui"]["url"]).rstrip("/")
    stats = _http_json(url + "/system_stats")
    found_dirs = [str(p) for p in (HOME / "ComfyUI", HOME / "Documents" / "ComfyUI", Path("/Applications/ComfyUI.app"))
                  if p.exists()]
    if stats is None:
        return {"status": "unavailable", "url": url, "installs_seen": found_dirs,
                "hint_he": "השרת לא עונה בכתובת זו. הפעל את ComfyUI בעצמך (האולפן לא מתקין ולא מפעיל אותו), "
                           "ובדוק את הכתובת בהגדרות."}
    sysinfo = stats.get("system", {}) if isinstance(stats, dict) else {}
    devs = stats.get("devices", []) if isinstance(stats, dict) else []
    return {"status": "connected", "url": url, "installs_seen": found_dirs,
            "version": sysinfo.get("comfyui_version") or "",
            "python": sysinfo.get("python_version", ""), "devices": [d.get("name") for d in devs]}


def _pkg_version(py: str, pkgs: List[str]) -> Dict[str, str]:
    code = ("import json,importlib.metadata as m\nr={}\n"
            f"for n in {pkgs!r}:\n"
            "  try: r[n]=m.version(n)\n  except Exception: pass\nprint(json.dumps(r))")
    out = _run([py, "-I", "-c", code], timeout=15)
    try:
        return json.loads(out.splitlines()[-1]) if out else {}
    except Exception:
        return {}


def mlx_envs() -> List[Dict[str, Any]]:
    """Look for MLX / MFLUX installs in the usual tool locations only."""
    cands: List[Path] = []
    for pat in ("~/.local/pipx/venvs/*/bin/python", "~/.local/share/uv/tools/*/bin/python",
                "~/.pyenv/versions/*/bin/python", "~/miniforge3/bin/python", "~/miniforge3/envs/*/bin/python",
                "~/miniconda3/bin/python", "~/miniconda3/envs/*/bin/python", "~/anaconda3/envs/*/bin/python",
                "~/.venv/bin/python", "~/mflux/.venv/bin/python", "~/mlx/.venv/bin/python"):
        for p in glob.glob(os.path.expanduser(pat)):
            cands.append(Path(p))
    for b in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
        if os.path.exists(b):
            cands.append(Path(b))
    seen = set()
    envs = []
    for py in cands:
        rp = os.path.realpath(py)
        if rp in seen:
            continue
        seen.add(rp)
        vers = _pkg_version(str(py), ["mlx", "mflux", "mlx-lm", "mlx-vlm", "mlx-video"])
        if not vers:
            continue
        bindir = py.parent
        cmds = sorted(os.path.basename(c) for c in glob.glob(str(bindir / "mflux-generate*")))
        caps = []
        if "mflux" in vers:
            caps.append("image")
        if any(k in vers for k in ("mlx-video",)):
            caps.append("video (לא אומת)")
        envs.append({"python": str(py), "bin": str(bindir), "packages": vers, "commands": cmds,
                     "capabilities": caps,
                     "z_image_turbo": any("z-image" in c for c in cmds)})
    return envs


def local_llms() -> List[Dict[str, Any]]:
    res = []
    tags = _http_json("http://127.0.0.1:11434/api/tags")
    if tags is not None:
        res.append({"name": "Ollama", "base_url": "http://127.0.0.1:11434/v1",
                    "models": [m.get("name") for m in tags.get("models", [])]})
    lm = _http_json("http://127.0.0.1:1234/v1/models")
    if lm is not None:
        res.append({"name": "LM Studio", "base_url": "http://127.0.0.1:1234/v1",
                    "models": [m.get("id") for m in lm.get("data", [])]})
    return res


def full_check() -> Dict[str, Any]:
    return {
        "system": system_info(),
        "python": pythons(),
        "node": node(),
        "ffmpeg": ffmpeg_tools(),
        "comfyui": comfyui(),
        "mlx": mlx_envs(),
        "llm": local_llms(),
        "policy_he": "הבדיקה קוראת גרסאות ובודקת פורטים מקומיים בלבד. לא הותקן ולא שונה דבר.",
    }
