"""Adapter for MiniMax H3 video (with sound) through MLX-Serve (github.com/ddalcu/mlx-serve), a local server.

H3 makes video and its sound together: text-to-video, or from a first frame (the approved frame from the visual
look). LoRAs made for H3 are passed with the request (lora_paths / lora_scales), and the optional Turbo LoRA
of the model pack makes a shot in 8 steps instead of 30.

Safety:
  - the server is reached only on this computer (127.0.0.1 / localhost); any other address is refused;
  - when the studio starts the server itself, it runs the binary the user chose with a fixed argument list:
    serve --host 127.0.0.1 --port N --no-plugins (its own default is 0.0.0.0, open to the network);
  - nothing is installed or downloaded here; the model must already be in the model folder;
  - the answer (raw frames + PCM sound) is muxed to MP4 by ffmpeg through tools.run.
The model is the MiniMax H3 model; its license asks a product to say so ("MiniMax H3") and has its own use policy.
"""
import base64
import glob
import json
import os
import signal
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import config, security, tools

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
PID_FILE = "h3-server.pid"
FPS = 24
_lock = threading.Lock()


def _home() -> Path:
    return Path(os.environ.get("HOME") or str(Path.home()))


def configured() -> Dict[str, Any]:
    return dict(config.load_settings().get("h3") or {})


def valid_url(url: str) -> bool:
    try:
        u = urllib.parse.urlparse(url or "")
    except ValueError:
        return False
    return u.scheme == "http" and (u.hostname or "") in LOCAL_HOSTS and not u.path.strip("/")


def valid_command(path: str) -> bool:
    return bool(path) and os.path.isabs(path) and os.path.basename(path) == "mlx-serve" and \
        os.path.isfile(path) and os.access(path, os.X_OK)


def valid_model_dir(path: str) -> bool:
    return bool(path) and os.path.isabs(path) and os.path.isfile(os.path.join(path, "config.json")) and \
        os.path.isfile(os.path.join(path, "transformer.safetensors"))


def discover() -> Dict[str, str]:
    """The binary and the model pack in their usual places (read-only)."""
    cmds = sorted(glob.glob(str(_home() / "ai-tools" / "mlx-serve" / "*" / "mlx-serve"))) + \
        sorted(glob.glob(str(_home() / "ai-tools" / "mlx-serve" / "mlx-serve")))
    cmd = next((c for c in cmds if valid_command(c)), "")
    packs = sorted(glob.glob(str(_home() / ".mlx-serve" / "models" / "*" / "*[Hh]3*")))
    pack = next((p for p in packs if valid_model_dir(p)), "")
    return {"command": cmd, "model_dir": pack}


def base_url() -> str:
    u = configured().get("url") or "http://127.0.0.1:11234"
    return u.rstrip("/")


def _get(path: str, timeout: float = 3) -> Any:
    if not valid_url(base_url()):
        raise tools.ToolError("כתובת שרת H3 חייבת להיות במחשב הזה (127.0.0.1)", "not_allowed")
    with urllib.request.urlopen(base_url() + path, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def _post(path: str, body: Dict[str, Any], timeout: float) -> Any:
    if not valid_url(base_url()):
        raise tools.ToolError("כתובת שרת H3 חייבת להיות במחשב הזה (127.0.0.1)", "not_allowed")
    req = urllib.request.Request(base_url() + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def _up() -> bool:
    try:
        _get("/health", 2)
        return True
    except Exception:  # noqa: BLE001 — not running
        return False


def _is_ref(name: str) -> bool:
    return "ref2va" in name.lower()


def _h3_names() -> List[str]:
    """H3 video packs: the ones the server lists, else the ones pulled into ~/.mlx-serve/models.
    The H3 *Image* pack (stills) is not a video model and is left out."""
    try:
        names = [m.get("id") or "" for m in (_get("/v1/models").get("data") or [])]
    except Exception:  # noqa: BLE001 — server off: look on disk
        names = ["/".join(Path(p).parts[-2:]) for p in sorted(glob.glob(str(_home() / ".mlx-serve" / "models" / "*" / "*")))]
    return [n for n in names if "h3" in n.lower() and "h3-image" not in n.lower()]


def model_id() -> str:
    """The name the server lists for the H3 pack (it loads models by name): the first-frame/text pack, never
    the reference pack, which only follows reference pictures."""
    s = configured()
    if s.get("model"):
        return s["model"]
    pick = next((n for n in _h3_names() if not _is_ref(n)), "")
    if pick:
        return pick
    d = s.get("model_dir") or ""
    return "/".join(Path(d).parts[-2:]) if d else ""


def ref_model() -> str:
    """The H3 reference pack (ref2va: the same characters from up to 4 approved pictures), if one is pulled."""
    s = configured()
    if s.get("ref_model"):
        return s["ref_model"]
    return next((n for n in _h3_names() if _is_ref(n)), "")


def turbo_ready() -> bool:
    d = configured().get("model_dir") or ""
    return bool(d) and os.path.isfile(os.path.join(d, "turbo_lora.safetensors"))


def can_launch() -> bool:
    s = configured()
    return bool(s.get("autostart", True)) and valid_command(s.get("command") or "") and \
        valid_model_dir(s.get("model_dir") or "")


def _pidfile() -> Path:
    return config.DATA_DIR / PID_FILE


def ours_running() -> Optional[int]:
    try:
        pid = int(_pidfile().read_text().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def launch_args() -> List[str]:
    s = configured()
    port = urllib.parse.urlparse(base_url()).port or 11234
    return [s["command"], "serve", "--host", "127.0.0.1", "--port", str(port), "--no-plugins"]


def ensure(log: Callable[[str], None] = lambda s: None, cancel: Callable[[], bool] = lambda: False,
           wait_s: float = 180) -> None:
    """The server answers; start the user's own mlx-serve in the background if it does not."""
    if _up():
        return
    if not can_launch():
        raise tools.ToolError(f"שרת H3 (MLX-Serve) לא פועל ב־{base_url()}. הפעל אותו, או סמן בהגדרות "
                              "״להפעיל אוטומטית״ ובחר את קובץ mlx-serve ואת תיקיית המודל.", "unavailable")
    with _lock:
        if not _up():
            if not ours_running():
                args = launch_args()
                config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
                logf = open(config.LOGS_DIR / "h3-server.log", "ab")
                env = tools.child_env()
                env.pop("STUDIO_TOKEN", None)
                p = subprocess.Popen(args, cwd=str(Path(args[0]).parent), stdout=logf, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True, env=env)
                logf.close()
                _pidfile().write_text(str(p.pid))
                security.audit("system", "h3.start", args[0], {"args": args[1:], "pid": p.pid})
                log("מפעיל את שרת MiniMax H3 ברקע (רק במחשב הזה)…")
            t0 = time.time()
            while time.time() - t0 < wait_s:
                if cancel():
                    raise tools.ToolError("בוטל", "cancelled")
                if _up():
                    log(f"שרת H3 מוכן ({int(time.time() - t0)} שניות)")
                    return
                if not ours_running():
                    raise tools.ToolError("שרת H3 נסגר מיד אחרי ההפעלה. פרטים ביומן: "
                                          + str(config.LOGS_DIR / "h3-server.log"), "unavailable")
                time.sleep(1)
            raise tools.ToolError("שרת H3 לא עלה בזמן. פרטים ביומן: " + str(config.LOGS_DIR / "h3-server.log"),
                                  "unavailable")


def stop_ours() -> bool:
    """Stop the server the studio started (never one the user started by hand)."""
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
    if "mlx-serve" not in cmd:
        return False
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return False
    security.audit("system", "h3.stop", str(pid))
    return True


def unload(log: Optional[Callable[[str], None]] = None) -> bool:
    """Free the H3 model's memory (about 26GB) before another big model needs it. Only when it is running."""
    if not _up():
        return False
    try:
        for m in [model_id(), ref_model()]:
            if m:
                try:
                    _post("/v1/unload-model", {"model": m}, 60)
                except Exception:  # noqa: BLE001 — that one was not loaded
                    pass
        if log:
            log("שחררתי זיכרון: מודל H3 פורק (ייטען שוב לבד בשוט הבא)")
        return True
    except Exception:  # noqa: BLE001
        return False


def test_connection() -> Dict[str, Any]:
    s = configured()
    if not valid_url(base_url()):
        return {"ok": False, "kind": "not_allowed", "error": "כתובת השרת חייבת להיות 127.0.0.1"}
    if _up():
        return {"ok": True, "running": True, "model": model_id(), "turbo": turbo_ready(),
                "capabilities": ["t2v", "i2v", "audio", "lora"],
                "note_he": "MiniMax H3: וידאו עם סאונד, מקומי, עם LoRA ו־Turbo."}
    if not s.get("command") and not s.get("model_dir"):
        return {"ok": False, "kind": "not_configured", "error": "H3 לא הוגדר. לחץ ״חבר אוטומטית״.",
                "found": discover()}
    if not valid_command(s.get("command") or ""):
        return {"ok": False, "kind": "missing", "error": f"קובץ mlx-serve לא נמצא: {s.get('command') or '—'}"}
    if not valid_model_dir(s.get("model_dir") or ""):
        return {"ok": False, "kind": "missing_model", "error": f"המודל לא נמצא או לא הורד עד הסוף: {s.get('model_dir') or '—'}"}
    if not s.get("autostart", True):
        return {"ok": False, "kind": "unavailable", "error": "השרת כבוי, וההפעלה האוטומטית כבויה"}
    return {"ok": True, "running": False, "model": model_id(), "turbo": turbo_ready(),
            "capabilities": ["t2v", "i2v", "audio", "lora"],
            "note_he": "השרת יופעל לבד בשוט הראשון (רק במחשב הזה)."}


def render_size(width: int, height: int, cap: int) -> tuple:
    """Sides in multiples of 32 (H3 needs that), the delivery's aspect, about `cap` pixels."""
    aspect = width / max(1, height)
    h = (cap / aspect) ** 0.5
    w = h * aspect
    w, h = max(256, int(round(w / 32)) * 32), max(256, int(round(h / 32)) * 32)
    return w, h


def frames_for(duration: float) -> int:
    """The smallest 17k+5 frame count (the model's ladder) that covers the shot at 24 fps."""
    n = max(22, int(round(duration * FPS)))
    k = max(1, -(-(n - 5) // 17))
    return 17 * k + 5


def _frame_b64(image: Path, w: int, h: int, tmp: Path, job_id: str, log) -> str:
    """The start frame at the render size (scaled to cover, then centre-cropped), as base64 PNG."""
    out = tmp / "first.png"
    rc, so, se = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(image), "-vf",
                            f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-frames:v", "1",
                            str(out)], job_id=job_id, timeout=60, actor="h3")
    if rc != 0 or not out.exists():
        raise tools.ToolError("הכנת פריים הפתיחה נכשלה: " + (se or so)[-300:], "bad_input")
    return base64.b64encode(out.read_bytes()).decode()


MAX_REFS = 4
_REF_WHAT = {"character": "the person", "location": "the place", "lighting": "the light and colour",
             "style": "the look", "object": "the object", "color": "the colours", "composition": "the framing",
             "motion": "the movement"}


def ref_prompt(prompt: str, roles: List[str]) -> str:
    """The REF2VA pack reads six labelled sections and names its pictures <Picture 1>…; the shot's own prompt
    goes in whole as the description (built here, never rewritten by a model)."""
    subj, keep = [], []
    for i, r in enumerate(roles, 1):
        what = _REF_WHAT.get(r or "", "the subject")
        if what == "the person":
            subj.append(f"<Subject {len(subj) + 1}> is {what} in <Picture {i}>.")
            keep.append(f"<Picture {i}>: keep the face, hair, body and clothes exactly.")
        else:
            keep.append(f"<Picture {i}>: keep {what} as shown.")
    first = prompt.strip().split(". ")[0][:300]
    return "\n".join([
        "subject_definitions: " + (" ".join(subj) or "The subjects are the ones shown in the pictures."),
        "summary: " + first,
        "retention_analysis: " + " ".join(keep),
        "detailed_description: " + prompt.strip(),
        "overall_soundscape: natural sound of the scene.",
        "non_diegetic_music: none.",
    ])


# ---------------------------------------------------------------- music (ACE-Step through the same server)

def music_model() -> str:
    """The ACE-Step pack the server lists (it makes songs and instrumentals), if one is pulled."""
    s = configured()
    if s.get("music_model"):
        return s["music_model"]
    try:
        data = _get("/v1/models").get("data") or []
    except Exception:  # noqa: BLE001
        return ""
    return next((m.get("id") or "" for m in data
                 if m.get("modality") == "music" or "ace-step" in (m.get("id") or "").lower()), "")


MUSIC_MAX_S = 240


def make_music(prompt: str, out: Path, *, lyrics: str, duration: float, seed: Optional[int],
               log: Callable[[str], None], cancel: Callable[[], bool]) -> Path:
    """A song or instrumental from a style description (and lyrics, or "[instrumental]"), saved as WAV."""
    if not valid_url(base_url()):
        raise tools.ToolError("כתובת שרת MLX-Serve חייבת להיות במחשב הזה (127.0.0.1)", "not_allowed")
    ensure(log, cancel)
    model = music_model()
    if not model:
        raise tools.ToolError("מודל המוזיקה ACE-Step לא נמצא ב־MLX-Serve. מורידים אותו פעם אחת בטרמינל: "
                              "mlx-serve pull ddalcu/ACE-Step-1.5-XL-Turbo-MLX-Serve-4bit", "not_configured")
    dur = max(5, min(MUSIC_MAX_S, int(round(duration))))
    body: Dict[str, Any] = {"model": model, "prompt": prompt[:1000], "lyrics": (lyrics or "[instrumental]")[:4000],
                            "duration_seconds": dur}
    if seed is not None:
        body["seed"] = int(seed)
    security.audit("agent:music", "ace.music", base_url(), {"model": model, "duration_seconds": dur,
                                                            "lyrics": bool(lyrics and lyrics != "[instrumental]")})
    log(f"ACE-Step: {dur} שניות" + (" עם מילים" if lyrics and lyrics != "[instrumental]" else " בלי מילים"))
    box: Dict[str, Any] = {}

    def run():
        try:
            req = urllib.request.Request(base_url() + "/v1/audio/music-generations", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=1800) as r:
                box["wav"] = r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode() or "{}").get("error")
                msg = msg.get("message") if isinstance(msg, dict) else msg
            except Exception:  # noqa: BLE001
                msg = ""
            box["err"] = tools.ToolError(f"ACE-Step נכשל ({e.code}): {str(msg or e.reason)[:300]}", "render_failed")
        except Exception as e:  # noqa: BLE001
            box["err"] = tools.ToolError(f"ACE-Step נכשל: {str(e)[:300]}", "render_failed")

    th = threading.Thread(target=run, daemon=True)
    th.start()
    while th.is_alive():
        th.join(1)
        if cancel():
            raise tools.ToolError("בוטל", "cancelled")
    if "err" in box:
        raise box["err"]
    wav = box.get("wav") or b""
    if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE" or len(wav) < 1000:
        raise tools.ToolError("ACE-Step החזיר תשובה שאינה קובץ שמע", "render_failed")
    out.write_bytes(wav)
    return out


def _ref_b64(image: Path, i: int, tmp: Path, job_id: str) -> str:
    """A reference picture as base64 PNG, whole (not cropped), its long side at most 1024."""
    out = tmp / f"ref{i}.png"
    rc, so, se = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(image), "-vf",
                            "scale='min(1024,iw)':'min(1024,ih)':force_original_aspect_ratio=decrease",
                            "-frames:v", "1", str(out)], job_id=job_id, timeout=60, actor="h3")
    if rc != 0 or not out.exists():
        raise tools.ToolError("הכנת תמונת רפרנס נכשלה: " + (se or so)[-300:], "bad_input")
    return base64.b64encode(out.read_bytes()).decode()


def _call(body: Dict[str, Any], timeout: float, cancel: Callable[[], bool], log) -> Dict[str, Any]:
    """POST the render; the answer comes when the video is done. Waits in a thread so a cancel is noticed."""
    box: Dict[str, Any] = {}

    def run():
        try:
            box["res"] = _post("/v1/video/generations", body, timeout)
        except urllib.error.HTTPError as e:  # the server's own message (in English) is kept short
            try:
                msg = json.loads(e.read().decode() or "{}").get("error")
                msg = msg.get("message") if isinstance(msg, dict) else msg
            except Exception:  # noqa: BLE001
                msg = ""
            box["err"] = tools.ToolError(f"H3 נכשל ({e.code}): {str(msg or e.reason)[:300]}", "render_failed")
        except Exception as e:  # noqa: BLE001
            box["err"] = tools.ToolError(f"H3 נכשל: {str(e)[:300]}", "render_failed")

    th = threading.Thread(target=run, daemon=True)
    th.start()
    t0 = time.time()
    last = t0
    while th.is_alive():
        th.join(1)
        if cancel():
            raise tools.ToolError("בוטל", "cancelled")
        if time.time() - last >= 60:
            last = time.time()
            log(f"H3 מרנדר… {int((last - t0) / 60)} דק׳")
    if "err" in box:
        raise box["err"]
    return box.get("res") or {}


def _mux(res: Dict[str, Any], out: Path, tmp: Path, job_id: str, log) -> None:
    w, h, n = int(res.get("width") or 0), int(res.get("height") or 0), int(res.get("frames") or 0)
    if res.get("format", "rgb8") != "rgb8" or not (w and h and n) or not res.get("data"):
        raise tools.ToolError("H3 החזיר תשובה בלי וידאו", "render_failed")
    rgb = tmp / "video.rgb"
    raw = base64.b64decode(res["data"])
    if len(raw) != w * h * 3 * n:
        raise tools.ToolError("H3 החזיר וידאו חלקי", "render_failed")
    rgb.write_bytes(raw)
    del raw
    fps = str(int(res.get("fps") or FPS))
    args = [tools.ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps,
            "-i", str(rgb)]
    if res.get("audio_data"):
        pcm = tmp / "audio.pcm"
        pcm.write_bytes(base64.b64decode(res["audio_data"]))
        args += ["-f", "s16le", "-ar", str(int(res.get("audio_sample_rate") or 32000)),
                 "-ac", str(int(res.get("audio_channels") or 2)), "-i", str(pcm)]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "medium"]
    if res.get("audio_data"):
        args += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    args.append(str(out))
    rc, so, se = tools.run(args, job_id=job_id, timeout=600, actor="h3")
    if rc != 0 or not out.exists():
        raise tools.ToolError("שמירת הווידאו של H3 נכשלה: " + (se or so)[-400:], "render_failed")
    log(f"H3: {n} פריימים {w}x{h}" + (" עם סאונד" if res.get("audio_data") else " בלי סאונד"))


def request_body(prompt: str, *, seed: Optional[int], width: int, height: int, duration: float,
                 loras: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    s = configured()
    w, h = render_size(width, height, int(s.get("max_pixels") or 960 * 544))
    turbo = bool(s.get("turbo", True)) and turbo_ready()
    steps = int(s.get("steps") or (8 if turbo else 30))
    steps = max(4, steps) if turbo else max(10, steps)
    body: Dict[str, Any] = {"model": model_id(), "prompt": prompt, "width": w, "height": h,
                            "num_frames": frames_for(duration), "steps": steps, "turbo": turbo, "stream": False}
    if seed is not None:
        body["seed"] = int(seed)
    if loras:
        body["lora_paths"] = [str(x["path"]) for x in loras][:8]
        body["lora_scales"] = [round(float(x.get("strength", 1.0)), 3) for x in loras][:8]
    return body


def generate(prompt: str, out: Path, *, seed: Optional[int], width: int, height: int, duration: float,
             image: Optional[Path], log: Callable[[str], None], cancel: Callable[[], bool], job_id: str,
             loras: Optional[List[Dict[str, Any]]] = None, refs: Optional[List[Path]] = None,
             ref_roles: Optional[List[str]] = None, report: Optional[Dict[str, Any]] = None) -> Path:
    """report: filled with what was actually sent (size, frames, steps), for the take's settings.
    refs: approved reference pictures (characters, place). Used only without a first frame and only when the
    reference pack is pulled; then that pack draws the same faces and clothes from them."""
    t = test_connection()
    if not t["ok"]:
        raise tools.ToolError(t["error"], t.get("kind", "not_configured"))
    ensure(log, cancel)
    s = configured()
    body = request_body(prompt, seed=seed, width=width, height=height, duration=duration, loras=loras)
    log(f"H3: {body['width']}x{body['height']}, {body['num_frames']} פריימים, {body['steps']} צעדים"
        + (" (Turbo)" if body["turbo"] else ""))
    if loras:
        log("LoRA: " + ", ".join(f"{x['name']} ({x['strength']})" for x in loras))
    with tempfile.TemporaryDirectory(prefix="h3-") as td:
        tmp = Path(td)
        if image is not None:
            body["first_frame_image"] = _frame_b64(image, body["width"], body["height"], tmp, job_id, log)
            log("תמונת פתיחה: נשלחה ל־H3")
        elif refs and ref_model():
            body["model"] = ref_model()
            pack = _home() / ".mlx-serve" / "models" / body["model"]
            if body["turbo"] and not (pack / "turbo_lora.safetensors").is_file():
                # the reference pack has no Turbo of its own: its full step count, never the 8 Turbo steps
                body["turbo"] = False
                body["steps"] = max(10, int(configured().get("ref_steps") or 30))
                log(f"חבילת הרפרנסים בלי Turbo: {body['steps']} צעדים (איטי יותר)")
            body["ref_images"] = [_ref_b64(r, i, tmp, job_id) for i, r in enumerate(refs[:MAX_REFS])]
            body["prompt"] = ref_prompt(prompt, (list(ref_roles or []) + [""] * MAX_REFS)[:len(body["ref_images"])])
            log(f"H3 רפרנסים: {len(body['ref_images'])} תמונות מאושרות נשלחו (אותן דמויות בכל שוט)")
        security.audit("agent:video_operator", "h3.render", base_url(),
                       {**{k: v for k, v in body.items() if k not in ("first_frame_image", "ref_images", "prompt")},
                        "ref_images": len(body.get("ref_images") or [])})
        if report is not None:
            report.update({"sent_width": body["width"], "sent_height": body["height"],
                           "sent_frames": body["num_frames"], "steps": body["steps"], "turbo": bool(body["turbo"])})
        res = _call(body, float(s.get("timeout_s") or 5400), cancel, log)
        _mux(res, out, tmp, job_id, log)
    return out
