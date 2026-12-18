"""Adapter for LTX-2.3 video through the ltx-2-mlx CLI (github.com/dgrauet/ltx-2-mlx).

It is a VIDEO engine with sound: text-to-video, and image-to-video when the
shot has a reference image. It runs the weights that are already in the
Hugging Face cache (the same ones Turbo MLX uses), with HF_HUB_OFFLINE=1 so
a render never downloads anything. The adapter never installs packages.
"""
import glob
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import config, tools

HF_HUB = Path(os.environ.get("HF_HUB_CACHE") or Path.home() / ".cache" / "huggingface" / "hub")
DEFAULT_COMMAND = str(Path.home() / "ai-video-agent" / "ltx-2-mlx" / ".venv" / "bin" / "ltx-2-mlx")
MODES = ("distilled", "two-stage", "one-stage")


def _snapshot(repo_dir: str) -> str:
    snaps = sorted(glob.glob(str(HF_HUB / repo_dir / "snapshots" / "*" / "config.json")))
    return str(Path(snaps[-1]).parent) if snaps else ""


GUIDE_REPO = "models--Lightricks--LTX-2.3-22b-IC-LoRA-Union-Control"


def _lora_in_cache() -> str:
    files = sorted(glob.glob(str(HF_HUB / GUIDE_REPO / "snapshots" / "*" / "*.safetensors")))
    return files[-1] if files else ""


def discover() -> Dict[str, str]:
    """Find the CLI and cached weights in their usual places (read-only)."""
    return {
        "command": DEFAULT_COMMAND if os.access(DEFAULT_COMMAND, os.X_OK) else "",
        "model": _snapshot("models--dgrauet--ltx-2.3-mlx-q4"),
        "gemma": _snapshot("models--mlx-community--gemma-3-12b-it-4bit"),
    }


def valid_lora(p: str) -> bool:
    return bool(p) and os.path.isabs(p) and p.endswith(".safetensors") and os.path.isfile(p)


_ic_cache: Dict[str, bool] = {}


def guide_status() -> Dict[str, Any]:
    """Can a render follow the grey sketch? Needs the IC-LoRA Union Control file (depth / edges / pose guide)
    and an ltx-2-mlx that has the ic-lora command. Nothing is downloaded or installed here."""
    s = configured()
    if not test_connection().get("ok"):
        return {"ok": False, "why": "LTX לא מחובר"}
    lora = s.get("ic_lora") or _lora_in_cache()
    if not valid_lora(lora):
        return {"ok": False, "why": "חסר קובץ ה־IC-LoRA (Union Control) של LTX-2.3 — בלעדיו המצלמה מתוארת רק במילים",
                "missing": "ic_lora"}
    cmd = s["command"]
    if cmd not in _ic_cache:
        try:
            rc, _o, _e = tools.run([cmd, "ic-lora", "--help"], timeout=60, actor="ltx")
            _ic_cache[cmd] = rc == 0
        except tools.ToolError:
            _ic_cache[cmd] = False
    if not _ic_cache[cmd]:
        return {"ok": False, "why": "הגרסה המותקנת של ltx-2-mlx לא כוללת את הפקודה ic-lora"}
    return {"ok": True, "lora": lora, "strength": float(s.get("guide_strength") or 0.9)}


def configured() -> Dict[str, Any]:
    return config.load_settings()["ltx"]


_help_cache: Dict[str, str] = {}


def has_option(cmd: str, sub: str, flag: str) -> bool:
    """Does the installed ltx-2-mlx offer this option? Read once from its own --help (nothing is installed)."""
    key = f"{cmd}|{sub}"
    if key not in _help_cache:
        try:
            rc, so, se = tools.run([cmd, sub, "--help"], timeout=60, actor="ltx")
            _help_cache[key] = (so or "") + (se or "") if rc == 0 else ""
        except tools.ToolError:
            _help_cache[key] = ""
    return flag in _help_cache[key]


# what a render should not draw (through --nag on the distilled model, a few percent per step): the garbled
# letters seen on badges and signs, and the flicker seen in the first one-photo film on the Mac
NAG_NEGATIVE = ("garbled text, distorted letters, unreadable writing, misspelled sign, watermark, subtitles, "
                "flicker, morphing face, extra fingers")


def _preview_dir(out: Path, job_id: str) -> Path:
    """Where the in-progress previews of a render go: the project's analysis folder, one folder per job."""
    return out.parent.parent / "analysis" / f"live_{job_id}"


def _latest_preview(d: Path) -> Optional[str]:
    try:
        xs = sorted(d.glob("*.webp"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return None
    return xs[-1].name if xs else None


def valid_command(cmd: str) -> bool:
    return bool(cmd) and os.path.basename(cmd) == "ltx-2-mlx" and os.path.isfile(cmd) and os.access(cmd, os.X_OK)


def valid_weights_dir(p: str) -> bool:
    return bool(p) and os.path.isabs(p) and os.path.isfile(os.path.join(p, "config.json"))


def test_connection() -> Dict[str, Any]:
    """Checks the command and the weight folders. Does not load a model or render."""
    s = configured()
    if not s.get("command"):
        return {"ok": False, "kind": "not_configured", "error": "LTX לא הוגדר. לחץ ״חבר אוטומטית״.",
                "found": discover()}
    if not valid_command(s["command"]):
        return {"ok": False, "kind": "missing", "error": f"הפקודה לא נמצאה: {s['command']}"}
    for key, label in (("model", "משקולות LTX"), ("gemma", "מקודד הטקסט Gemma")):
        if not valid_weights_dir(s.get(key) or ""):
            return {"ok": False, "kind": "missing_model", "error": f"{label} לא נמצאו: {s.get(key) or '—'}"}
    return {"ok": True, "command": s["command"], "model": s["model"], "gemma": s["gemma"],
            "mode": s.get("mode") or "distilled", "capabilities": ["t2v", "i2v", "audio"],
            "note_he": "מנוע וידאו עם סאונד (LTX-2.3). רץ מקומית בלי הורדות."}


def _round(v: int, step: int, lo: int) -> int:
    return max(lo, int(round(v / step)) * step)


def render_size(width: int, height: int, cap: int) -> tuple:
    """Pick a size in multiples of 64 (LTX needs that) that keeps the requested aspect ratio
    as exactly as possible, near the pixel cap. 16:9 → 1024x576, 9:16 → 576x1024, 1:1 → 576x576/640x640."""
    aspect = width / max(1, height)
    best = None
    for h in range(256, 1089, 64):
        w = _round(h * aspect, 64, 256)
        px = w * h
        if px > cap * 1.6 or w > 2048:
            continue
        err = abs(w / h - aspect) / aspect
        key = (round(err, 3), abs(px - cap))
        if best is None or key < best[0]:
            best = (key, w, h)
    if best is None:
        return _round(width, 64, 256), _round(height, 64, 256)
    return best[1], best[2]


def frames_for(duration: float, fps: int) -> int:
    """LTX needs 8k+1 frames."""
    n = max(9, int(round(duration * fps)))
    return ((n - 1 + 7) // 8) * 8 + 1


# ltx-2-mlx writes "[stage] ...", "[stage] done in 3.2s", "[estimate] ...: ~2m 10s remaining" and a tqdm bar
# ("Denoising:  38%|###   | 3/8 [...]") to stderr. These become the live view of a render (stage, step, time left).
STAGES_HE = [("loading text encoder", "טוען את מודל השפה של התיאור"), ("encoding", "מקודד את התיאור"),
             ("loading transformer", "טוען את מודל הווידאו"), ("loading decoders", "טוען את המפענחים"),
             ("loading the temporal upsampler", "טוען את משפר התנועה"), ("attaching", "מחבר LoRA"),
             ("denois", "מצייר את הווידאו"), ("decoding", "מפענח לווידאו"), ("upsampl", "מגדיל ומחדד"),
             ("saving", "שומר את הקובץ"), ("writing", "שומר את הקובץ")]
_BAR = re.compile(r"^\s*([A-Za-z][A-Za-z ()-]*?)\s*:\s*(\d+)%\|[^|]*\|\s*(\d+)/(\d+)")
_PHASE = re.compile(r"^\[([^\]]+)\]\s*(\.\.\.|done in ([0-9.]+)s)")
_LEFT = re.compile(r"~\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?\s*remaining")


def stage_he(label: str) -> str:
    low = label.lower()
    return next((he for k, he in STAGES_HE if low.startswith(k) or k in low), label)


class Progress:
    """Reads ltx-2-mlx stderr pieces into a small state for the live view. feed() returns True when it changed."""

    def __init__(self) -> None:
        self.state: Dict[str, Any] = {"engine": "LTX", "stage": "מתחיל", "done": []}

    def feed(self, piece: str) -> bool:
        st = self.state
        m = _PHASE.match(piece.strip())
        if m:
            label = m.group(1).strip()
            if label.lower() == "estimate":
                return False
            if m.group(3):
                st["done"] = (st["done"] + [{"stage": stage_he(label), "seconds": float(m.group(3))}])[-12:]
                st.pop("step", None), st.pop("steps", None)
            else:
                st["stage"] = stage_he(label)
            return True
        if piece.strip().startswith("[estimate]"):
            m = _LEFT.search(piece)
            if m and any(m.groups()):
                h, mi, se = (int(x or 0) for x in m.groups())
                st["left_s"] = h * 3600 + mi * 60 + se
                st["left_at"] = time.time()
                return True
            return False
        m = _BAR.match(piece)
        if m:
            st["stage"] = stage_he(m.group(1))
            st["step"], st["steps"], st["percent"] = int(m.group(3)), int(m.group(4)), int(m.group(2))
            return True
        return False


def generate(prompt: str, out: Path, *, seed: Optional[int], width: int, height: int, duration: float, fps: int,
             image: Optional[Path], log: Callable[[str], None], cancel: Callable[[], bool], job_id: str,
             guide: Optional[Path] = None, loras: Optional[List[Dict[str, Any]]] = None,
             progress: Optional[Callable[[Dict[str, Any]], None]] = None) -> Path:
    s = configured()
    t = test_connection()
    if not t["ok"]:
        raise tools.ToolError(t["error"], t.get("kind", "not_configured"))
    w, h = render_size(width, height, int(s.get("max_pixels") or 768 * 512))
    mode = s.get("mode") if s.get("mode") in MODES else "distilled"
    common = ["--prompt", prompt, "-W", str(w), "-H", str(h), "-f", str(frames_for(duration, fps)),
              "--frame-rate", str(int(fps)), "--model", s["model"], "--gemma", s["gemma"], "-o", str(out)]
    g = guide_status() if guide is not None else {"ok": False}
    if g["ok"]:
        # the grey sketch (a depth video) guides camera and movement; the prompt gives the look
        args: List[str] = [s["command"], "ic-lora", *common, "--lora", g["lora"], "1.0",
                           "--video-conditioning", str(guide), f"{g['strength']:.2f}"]
        log(f"LTX עם סרטון מדריך מהסקיצה (חוזק {g['strength']:.2f})")
        if loras:
            log("LoRA לא הופעל בשוט הזה: סרטון המדריך של הסקיצה כבר משתמש בחריץ ה־LoRA")
    else:
        if guide is not None:
            log("סרטון הסקיצה לא בשימוש: " + g.get("why", ""))
        args = [s["command"], "generate", *common[:2], f"--{mode}", *common[2:]]
        if loras:
            from . import loras as _lo
            if _lo.ltx_supports(s["command"]):
                for x in loras:
                    args += ["--lora", x["path"], f"{float(x['strength']):.2f}"]
                log("LoRA: " + ", ".join(f"{x['name']} ({x['strength']})" for x in loras))
            else:
                log("LoRA לא הופעל: גרסת ltx-2-mlx הזו לא מציעה --lora ב־generate")
    if seed is not None:
        args += ["--seed", str(int(seed))]
    if image is not None:
        args += ["--image", str(image), "0", "1.0"]
    if s.get("low_ram"):
        args.append("--low-ram")
    sub = args[1]
    if s.get("nag", True) and sub == "generate" and mode == "distilled" and has_option(s["command"], "generate", "--nag"):
        args += ["--nag", "--negative-prompt", NAG_NEGATIVE]
        log("LTX: הנחיה שלילית פעילה (בלי טקסט משובש והבהוב)")
    pdir = _preview_dir(out, job_id)
    live_preview = bool(progress and s.get("live_preview", True)
                        and has_option(s["command"], sub, "--stepwise-image-output-dir"))
    if live_preview:
        # an animated preview of the clip every second step while it is drawn (shown in "behind the scenes")
        pdir.mkdir(parents=True, exist_ok=True)
        args += ["--stepwise-image-output-dir", str(pdir), "--stepwise-interval", "2", "--stepwise-frames", "4"]
    pr, last = Progress(), [0.0, ""]

    def on_err(piece: str) -> None:
        if not pr.feed(piece):
            return
        st = pr.state
        if live_preview:
            name = _latest_preview(pdir)
            if name:
                st["preview"] = f"analysis/{pdir.name}/{name}"
        if st["stage"] != last[1]:
            log(f"LTX: {st['stage']}")
        # a bar redraws many times a second: the job row is written at most once a second (or on a new stage)
        if progress and (st["stage"] != last[1] or time.time() - last[0] >= 1.0):
            last[0], last[1] = time.time(), st["stage"]
            progress(dict(st))
        last[1] = st["stage"]

    rc, so, se = tools.run(args, job_id=job_id, timeout=float(s.get("timeout_s") or 3600), log=log,
                           cancel_check=cancel, actor="ltx", env={"HF_HUB_OFFLINE": "1"}, on_err=on_err)
    if rc != 0 or not out.exists():
        raise tools.ToolError("LTX נכשל: " + (se or so)[-600:], "render_failed")
    return out


def retake(prompt: str, video: Path, out: Path, *, start: float, end: float, seed: Optional[int],
           log: Callable[[str], None], cancel: Callable[[], bool], job_id: str,
           progress: Optional[Callable[[Dict[str, Any]], None]] = None) -> Path:
    """Draw seconds start..end of an existing clip again; the frames before and after stay. The sound of the clip
    is kept (--no-regen-audio) where the installed version offers it."""
    s = configured()
    t = test_connection()
    if not t["ok"]:
        raise tools.ToolError(t["error"], t.get("kind", "not_configured"))
    if not has_option(s["command"], "retake", "--start"):
        raise tools.ToolError("הגרסה המותקנת של ltx-2-mlx לא כוללת תיקון של קטע (retake)", "not_configured")
    if not 0 <= start < end:
        raise tools.ToolError("טווח הזמן לתיקון לא תקין", "bad_input")
    args = [s["command"], "retake", "--prompt", prompt, "--video", str(video), "--start", f"{start:.2f}",
            "--end", f"{end:.2f}", "--model", s["model"], "--gemma", s["gemma"], "-o", str(out)]
    if (s.get("mode") or "distilled") == "distilled" and has_option(s["command"], "retake", "--distilled"):
        args.append("--distilled")
    if has_option(s["command"], "retake", "--no-regen-audio"):
        args.append("--no-regen-audio")
    if seed is not None:
        args += ["--seed", str(int(seed))]
    if s.get("low_ram"):
        args.append("--low-ram")
    pdir = _preview_dir(out, job_id)
    live_preview = bool(progress and s.get("live_preview", True)
                        and has_option(s["command"], "retake", "--stepwise-image-output-dir"))
    if live_preview:
        pdir.mkdir(parents=True, exist_ok=True)
        args += ["--stepwise-image-output-dir", str(pdir), "--stepwise-interval", "2", "--stepwise-frames", "4"]
    log(f"LTX: מתקן רק את הקטע {start:.1f}–{end:.1f} שניות")
    pr, last = Progress(), [0.0, ""]

    def on_err(piece: str) -> None:
        if not pr.feed(piece):
            return
        st = pr.state
        if live_preview:
            name = _latest_preview(pdir)
            if name:
                st["preview"] = f"analysis/{pdir.name}/{name}"
        if st["stage"] != last[1]:
            log(f"LTX: {st['stage']}")
        if progress and (st["stage"] != last[1] or time.time() - last[0] >= 1.0):
            last[0] = time.time()
            progress(dict(st))
        last[1] = st["stage"]

    rc, so, se = tools.run(args, job_id=job_id, timeout=float(s.get("timeout_s") or 3600), log=log,
                           cancel_check=cancel, actor="ltx", env={"HF_HUB_OFFLINE": "1"}, on_err=on_err)
    if rc != 0 or not out.exists():
        raise tools.ToolError("תיקון הקטע ב־LTX נכשל: " + (se or so)[-600:], "render_failed")
    return out
