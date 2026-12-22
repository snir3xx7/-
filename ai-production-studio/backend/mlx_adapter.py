"""Adapter for an MLX image tool that is already installed (for example
MFLUX with Z-Image-Turbo). It is an IMAGE engine: stills, references and
storyboard frames — never presented as video.

The command and its Python environment are whatever the user selected on
the Connections screen from what the system check found. The adapter never
installs or upgrades packages and passes only structured flags that the
command's own --help lists.
"""
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import config, tools

KNOWN_FLAGS = ["--prompt", "--seed", "--width", "--height", "--steps", "--output", "--model", "--quantize"]


def configured() -> Dict[str, Any]:
    return config.load_settings()["mlx"]


def help_flags(command: str) -> List[str]:
    try:
        r = subprocess.run([command, "--help"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        txt = r.stdout + r.stderr
    except Exception:
        return []
    return sorted(set(re.findall(r"(--[a-z][a-z0-9\-]+)", txt)))


def test_connection() -> Dict[str, Any]:
    """Reads --help only. Does not load a model or render."""
    s = configured()
    cmd = s.get("command") or ""
    if not cmd:
        return {"ok": False, "kind": "not_configured",
                "error": "לא נבחרה פקודת MLX. בחר מהרשימה שנמצאה בבדיקת המערכת."}
    if not (os.path.isfile(cmd) and os.access(cmd, os.X_OK)):
        return {"ok": False, "kind": "missing", "error": f"הפקודה לא נמצאה: {cmd}"}
    flags = help_flags(cmd)
    if not flags:
        return {"ok": False, "kind": "no_help", "error": "הפקודה לא החזירה --help קריא"}
    return {"ok": True, "command": cmd, "flags": [f for f in flags if f in KNOWN_FLAGS],
            "capabilities": ["image"], "model": s.get("model") or "(ברירת המחדל של הפקודה)",
            "note_he": "מנוע תמונות בלבד (סטילס/רפרנסים/סטוריבורד). לא מנוע וידאו."}


def family() -> str:
    from . import loras
    s = configured()
    return loras.family_of(" ".join(str(s.get(k) or "") for k in ("model", "label", "command")))


def generate(prompt: str, out: Path, *, seed: Optional[int], width: int, height: int,
             log: Callable[[str], None], cancel: Callable[[], bool], job_id: str,
             loras: Optional[List[Dict[str, Any]]] = None) -> Path:
    s = configured()
    cmd = s.get("command") or ""
    if not cmd:
        raise tools.ToolError("מנוע MLX לא הוגדר", "not_configured")
    flags = set(help_flags(cmd))
    args = [cmd]
    if "--model" in flags and s.get("model"):
        args += ["--model", s["model"]]
    args += ["--prompt", prompt]
    if "--seed" in flags and seed is not None:
        args += ["--seed", str(int(seed))]
    if "--width" in flags:
        args += ["--width", str(int(width // 16 * 16))]
    if "--height" in flags:
        args += ["--height", str(int(height // 16 * 16))]
    if "--steps" in flags and s.get("steps"):
        args += ["--steps", str(int(s["steps"]))]
    if loras:
        if "--lora-paths" in flags:
            args += ["--lora-paths", *[x["path"] for x in loras]]
            if "--lora-scales" in flags:
                args += ["--lora-scales", *[f"{float(x['strength']):.2f}" for x in loras]]
            log("LoRA: " + ", ".join(f"{x['name']} ({x['strength']})" for x in loras))
        else:
            log("LoRA לא הופעל: פקודת ה־MLX הזו לא מציעה --lora-paths")
    args += ["--output", str(out)]
    rc, so, se = tools.run(args, job_id=job_id, timeout=3600, log=log, cancel_check=cancel, actor="mlx")
    if rc != 0 or not out.exists():
        raise tools.ToolError("MLX נכשל: " + (se or so)[-600:], "render_failed")
    return out
