"""Paths and persistent settings for the studio.

All data lives in an explicitly chosen data folder. By default that is
``studio-data`` next to the app itself, so nothing is written to the rest of
the user's home folder. ``STUDIO_DATA`` overrides it (used by tests).
"""
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("STUDIO_DATA", str(APP_DIR / "studio-data"))).resolve()
PROJECTS_DIR = DATA_DIR / "projects"
SKILLS_DIR = DATA_DIR / "skills"
TEMPLATES_DIR = DATA_DIR / "templates"
LOGS_DIR = DATA_DIR / "logs"
DB_PATH = DATA_DIR / "studio.db"
SETTINGS_PATH = DATA_DIR / "connections.json"
FRONTEND_DIST = APP_DIR / "frontend" / "dist"

HOST = "127.0.0.1"
PORT = int(os.environ.get("STUDIO_PORT", "8765"))

DEFAULT_SETTINGS: Dict[str, Any] = {
    "comfyui": {"url": "http://127.0.0.1:8188", "enabled": True, "timeout_s": 900,
                # a prompt missing from both ComfyUI's queue and history this long is lost (ComfyUI restarted)
                "lost_after_s": 30,
                # start the user's own ComfyUI in the background when needed (no Terminal window); stop it with the studio
                "autostart": True, "dir": "", "python": "", "extra_args": []},
    "llm": {
        "enabled": False,
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "",
        "chat_model": "",
        "vision": False,
        "unload_before_heavy": True,
        # optional smaller vision model for the identity check only (e.g. a 7B vision model): less memory at once
        "qc_vision_model": "",  # free the chat model's memory (Ollama) before a local image/video render
        "timeout_s": 120,
    },
    # optional ChatGPT / Grok for chosen agents: text only, needs consent + the user's own key (kept apart, 0600)
    "cloud": {"enabled": False, "consent_at": "", "timeout_s": 120,
              "providers": {"openai": {"model": ""}, "xai": {"model": ""}, "inferway": {"model": ""},
                            "malibu": {"model": ""}},
              "provider": "", "base_url": "", "model": "", "note": "כבוי כברירת מחדל"},
    "mlx": {"python": "", "command": "", "model": "", "label": "", "steps": 9},
    "ltx": {"command": "", "model": "", "gemma": "", "mode": "distilled", "low_ram": False,
            "max_pixels": 393216, "timeout_s": 3600, "ic_lora": "", "guide_strength": 0.9},
    # MiniMax H3 (video + sound) through the user's own MLX-Serve, only on this computer
    "h3": {"url": "http://127.0.0.1:11234", "command": "", "model_dir": "", "model": "", "turbo": True, "steps": 8,
           "max_pixels": 522240, "timeout_s": 5400, "autostart": True},
    "tools": {"ffmpeg": "", "ffprobe": ""},
    # transcription for talking shorts: an already-installed Python with faster-whisper / mlx-whisper + a model on disk
    "speech": {"python": "", "engine": "", "model": "", "label": "", "language": "he"},
    "queue": {"heavy_concurrency": 1, "light_concurrency": 2, "max_attempts": 3, "paused": False},
    "approval_mode": "concept_test_roughcut",
    # standing approval for automatic runs (the user asked for full automation with no limits).
    # Installs, cloud, deleting files and system access are never covered by it and still ask.
    "automation": {"enabled": True, "unlimited": True, "lookbook": True, "max_shots": 50, "max_minutes": 120, "max_gb": 20,
                   "min_free_gb": 10, "quick_max_s": 10},  # milestones | concept_test_roughcut | auto
    # visual look: a frame whose character scores below min_identity (vision check, 0–10) is drawn again,
    # up to max_attempts in all; the closest version is kept
    "look": {"min_identity": 7, "max_attempts": 3},
    # one photo -> video quality gates (0-10 likeness to the uploaded photo, local vision model). They never block a
    # film: a take under the bar is drawn again (when retry_low_likeness), then the closest try is kept and flagged.
    # angle_min_identity: the bar for S02's new camera angle (None = look.min_identity); under it the crop stays.
    "photo_video": {"min_likeness": 6, "max_tries": 2, "retry_low_likeness": True, "angle_min_identity": None},
    "uploads": {"max_mb": 4096},
    "allowed_folders": [],
    # the user's own "AI studio" (ai-video-agent), shown inside this studio and started when that screen opens
    "ai_studio": {"enabled": True, "script": "", "python": "", "port": 8770, "autostart": False},
    "notifications": {"enabled": True},
    # access from the user's phone through Tailscale (their own devices only); off until they turn it on
    "remote": {"enabled": False, "host": "", "aistudio": False, "keep_awake": True, "devices": []},  # a Mac notification when a production is ready or stopped
    "video_engine": "auto",  # "auto" (what is connected) | "" (ask) | "comfyui" | "mlx" | "demo"
}

_lock = threading.Lock()


def ensure_dirs() -> None:
    for d in (DATA_DIR, PROJECTS_DIR, SKILLS_DIR / "active", SKILLS_DIR / "review", SKILLS_DIR / "versions",
              TEMPLATES_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> Dict[str, Any]:
    with _lock:
        if SETTINGS_PATH.exists():
            try:
                data = json.loads(SETTINGS_PATH.read_text("utf-8"))
            except Exception:
                data = {}
        else:
            data = {}
        return _merge(DEFAULT_SETTINGS, data)


def save_settings(patch: Dict[str, Any]) -> Dict[str, Any]:
    current = load_settings()
    merged = _merge(current, patch)
    with _lock:
        tmp = SETTINGS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, SETTINGS_PATH)
    return merged
