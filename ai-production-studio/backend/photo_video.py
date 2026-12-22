"""One photo -> a short vertical video (fixed code, no agent).

Path: uploaded picture -> check (size, sharpness, how many people) -> the user picks a person when there are
several -> two 9:16 crops of the ORIGINAL picture become the start frames (a close-up and a wider frame) ->
two shots of about 5 s -> the usual producer renders, checks, edits and exports them (pipeline.start), so
retries, "already rendering", resume and the final file check are the ones every production uses.

The start frames are cut from the picture itself, not redrawn by an image model: the face in the first frame
is the user's face, pixel for pixel. The second shot differs by framing and camera move.

Two optional parts, each off unless asked for and available:
  - fast draft: both shots are drawn first with LTX; any shot can then be upgraded to Wan 2.2 from the same start
    frame (pipeline.upgrade: the draft take stays, the film is edited and exported again).
  - a new camera angle for the second shot: with a Multiple-Angles LoRA for Qwen-Image-Edit in the library and the
    ready-made Qwen-Image-Edit workflow, S02's start frame is redrawn from the wide crop with the camera turned.
    The new frame is compared with the uploaded photo and used only when the person is still the same (the crop
    stays otherwise). A camera-angle LoRA made for the video model itself (Wan / LTX) goes on S02's render only.
"""
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config, db, llm, projects, security, tools

BLUR_LIMIT = 8.0     # ffmpeg blurdetect: a sharp test picture measures ~4, a soft one ~10, a very soft one ~20
MIN_SIDE = 512       # shorter side, in pixels, below which the video comes out soft
SMALL_FACE = 0.12    # face height / picture height below which identity is hard to keep
SHOT_SECONDS = 5.0
FRAME_W, FRAME_H = 720, 1280
ANGLE_SHOT = "S02"                   # the shot that gets the new camera angle
ANGLE_WORKFLOW = "qwen_edit_2511"    # the ready-made image-edit workflow (builtin_wf.BUILTIN)
# The Multiple-Angles LoRA was trained on Chinese camera instructions; English follows for the edit model's
# own understanding. A trigger set on the library entry is put first (loras.add_triggers).
ANGLE_PROMPT = ("将镜头向左旋转45度。 Rotate the camera 45 degrees to the left around the person in Picture 1. "
                "Keep exactly the same person: same face, hair, skin, clothes, body and light. Vertical photo, "
                "photorealistic, natural skin texture.")
ANGLE_NEGATIVE = "different person, changed face, extra people, text, watermark, deformed, extra limbs, blurry"

SHOTS = [
    {"id": "S01", "title": "תקריב סלפי", "frame_size": "Close-up", "angle": "Eye level, selfie",
     "camera_move": "Slow push-in, slight hand-held selfie motion",
     "action": "האדם מחייך ומסובב מעט את הראש",
     "en": ("Vertical selfie close-up of the same person as in the start frame. {extra}The person smiles softly "
            "and turns the head slightly, natural blinking, subtle hand-held selfie camera motion, slow push-in. "
            "Keep exactly the same face, hair and clothes. Photorealistic, natural skin texture, soft light.")},
    {"id": "S02", "title": "זווית רחבה יותר", "frame_size": "Medium shot", "angle": "Slightly to the side",
     "camera_move": "Slow arc to the side with a gentle push-in",
     "action": "האדם מסתכל הצידה ואז חוזר למצלמה",
     "en": ("Vertical medium shot of the same person as in the start frame. {extra}Slow camera arc to the side "
            "with a gentle push-in, the person looks aside and then back to the camera. Keep exactly the same "
            "face, hair and clothes. Photorealistic, cinematic, natural motion.")},
]

_PEOPLE_SYS = (
    "You look at one photo and find every real person in it. Answer JSON only: "
    '{"people":[{"box":[x0,y0,x1,y1],"face":[x0,y0,x1,y1],"who":"3-6 English words"}]}. '
    "box = the whole visible person, face = the face only. Coordinates are fractions of the image width and "
    "height between 0 and 1, left to right. No people: {\"people\":[]}. At most 8 people.")


class PhotoError(ValueError):
    pass


def _image(doc: Dict[str, Any], asset_id: str) -> Dict[str, Any]:
    a = next((x for x in doc.get("assets") or [] if x["id"] == asset_id), None)
    if not a or a.get("type") != "image":
        raise PhotoError("לא נמצאה תמונה בפרויקט")
    return a


def blur_score(path: Path, box: Optional[List[float]] = None, size: Tuple[int, int] = (0, 0)) -> Optional[float]:
    """ffmpeg's blur measure (higher = softer), on the face when its box is known. None when it cannot run."""
    vf = "format=gray,"
    if box and size[0] and size[1]:
        w, h = size
        x0, y0, x1, y1 = box
        cw, ch = max(16, int((x1 - x0) * w)), max(16, int((y1 - y0) * h))
        vf += f"crop={cw}:{ch}:{int(x0 * w)}:{int(y0 * h)},"
    vf += "scale='min(800,iw)':-2,blurdetect=block_width=32:block_height=32,metadata=print"
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", "-i", str(path), "-frames:v", "1", "-vf", vf,
                            "-f", "null", "-"], timeout=60)
    m = re.findall(r"blur=([0-9.]+)", err or "")
    return round(float(m[-1]), 2) if rc == 0 and m else None


def _box(v: Any, w: int, h: int) -> Optional[List[float]]:
    """Four numbers as fractions 0..1, or None. Pixel answers (some vision models give pixels) are divided."""
    if not isinstance(v, (list, tuple)) or len(v) != 4:
        return None
    try:
        x0, y0, x1, y1 = (float(n) for n in v)
    except (TypeError, ValueError):
        return None
    if max(x0, y0, x1, y1) > 1.5:          # pixels of the copy that was sent
        x0, x1, y0, y1 = x0 / w, x1 / w, y0 / h, y1 / h
    x0, y0, x1, y1 = (min(1.0, max(0.0, n)) for n in (x0, y0, x1, y1))
    if x1 - x0 < 0.02 or y1 - y0 < 0.02:
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def find_people(path: Path) -> Optional[List[Dict[str, Any]]]:
    """People in the picture from the LOCAL vision model; None when there is none or its answer is not usable
    (then nothing is claimed about people: the frame is centred and the user is told)."""
    s = config.load_settings()["llm"]
    if not s.get("enabled") or not s.get("model") or not s.get("vision"):
        return None
    with tempfile.TemporaryDirectory() as td:
        small = Path(td) / "look.jpg"
        rc, _, _ = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(path), "-frames:v", "1",
                              "-vf", "scale='min(1024,iw)':-2", str(small)], timeout=60)
        if rc != 0:
            return None
        sw, sh = 1024, 1024
        try:
            from . import media
            m = media.probe(small)
            sw, sh = int(m.get("width") or 1024), int(m.get("height") or 1024)
            o = llm.chat_json(_PEOPLE_SYS, "Find the people in this photo.", images=[small], actor="producer",
                              timeout=120, model=(s.get("qc_vision_model") or "").strip() or None)
        except Exception:  # noqa: BLE001 — no answer, a bad answer: no claim about people
            return None
    raw = o.get("people") if isinstance(o, dict) else None
    if not isinstance(raw, list):
        return None
    people = []
    for p in raw[:8]:
        if not isinstance(p, dict):
            continue
        box = _box(p.get("box"), sw, sh)
        if not box:
            continue
        face = _box(p.get("face"), sw, sh)
        if not face or not (box[0] - 0.05 <= face[0] and face[2] <= box[2] + 0.05):
            # no usable face box: the top of the person, about a fifth of their height
            bw, bh = box[2] - box[0], box[3] - box[1]
            face = [round(box[0] + bw * 0.25, 4), box[1], round(box[2] - bw * 0.25, 4), round(box[1] + bh * 0.22, 4)]
            guessed = True
        else:
            guessed = False
        who = re.sub(r"[^\w\s,.'-]", "", str(p.get("who") or ""))[:60]
        people.append({"box": box, "face": face, "face_guessed": guessed, "who": who})
    people.sort(key=lambda p: p["box"][0])
    return people


def check(pid: str, asset_id: str) -> Dict[str, Any]:
    """Technical checks of the picture, remembered on the project (same picture: not asked again)."""
    doc = projects.get(pid)
    a = _image(doc, asset_id)
    path = projects.asset_path(pid, a)
    w, h = int((a.get("meta") or {}).get("width") or 0), int((a.get("meta") or {}).get("height") or 0)
    people = find_people(path)
    warn: List[str] = []
    if min(w, h) and min(w, h) < MIN_SIDE:
        warn.append(f"התמונה קטנה ({w}x{h}). הסרטון ייצא רך. עדיף תמונה שהצד הקצר שלה לפחות {MIN_SIDE} פיקסלים.")
    face = people[0]["face"] if people and len(people) == 1 else None
    blur = blur_score(path, face if face and not people[0]["face_guessed"] else None, (w, h))
    if blur is not None and blur > BLUR_LIMIT:
        warn.append("התמונה נראית מטושטשת" + (" באזור הפנים" if face else "") + ". הפנים עלולות לצאת לא דומות.")
    if people is None:
        warn.append("לא נבדק כמה אנשים יש בתמונה (מודל הראייה המקומי לא מחובר או לא ענה תשובה תקינה). המסגור יהיה במרכז התמונה.")
    elif not people:
        warn.append("לא זוהה אדם בתמונה. אפשר להמשיך, והמסגור יהיה במרכז התמונה.")
    else:
        for i, p in enumerate(people):
            if p["face"][3] - p["face"][1] < SMALL_FACE:
                warn.append(("הפנים" if len(people) == 1 else f"הפנים של אדם {i + 1}") +
                            " קטנות בתמונה. קשה לשמור על דמיון. עדיף תמונה קרובה יותר.")
    res = {"asset_id": asset_id, "width": w, "height": h, "blur": blur, "people": people,
           "need_pick": bool(people and len(people) > 1), "warnings": warn, "checked": db.now()}

    def mut(d):
        d["photo_video"] = {**(d.get("photo_video") or {}), "check": res}
    projects.mutate(pid, mut, "תמונה לסרטון: בדיקת התמונה", "producer")
    return res


def crop_box(w: int, h: int, cx: float, cy: float, want_h: float) -> Tuple[int, int, int, int]:
    """A 9:16 box inside the picture, as close to the wanted height and centre as the picture allows."""
    max_h = min(float(h), w * 16.0 / 9.0)
    ch = max(16.0, min(want_h, max_h))
    cw = ch * 9.0 / 16.0
    x = min(max(cx - cw / 2, 0.0), w - cw)
    y = min(max(cy - ch / 2, 0.0), h - ch)
    cw_i, ch_i = int(cw) // 2 * 2, int(ch) // 2 * 2
    return int(x), int(y), cw_i, ch_i


def frame_boxes(w: int, h: int, person: Optional[Dict[str, Any]]) -> List[Tuple[int, int, int, int]]:
    """Close-up around the face, then the widest 9:16 frame around the person."""
    full = min(float(h), w * 16.0 / 9.0)
    if person:
        f, b = person["face"], person["box"]
        fcx, fcy, fh = (f[0] + f[2]) / 2 * w, (f[1] + f[3]) / 2 * h, (f[3] - f[1]) * h
        close = crop_box(w, h, fcx, fcy + fh * 0.35, max(fh * 3.2, full * 0.45))
        wide = crop_box(w, h, (b[0] + b[2]) / 2 * w, (b[1] + b[3]) / 2 * h, full)
    else:
        close = crop_box(w, h, w / 2, h * 0.42, full * 0.7)
        wide = crop_box(w, h, w / 2, h / 2, full)
    return [close, wide]


def _cut(src: Path, out: Path, box: Tuple[int, int, int, int]) -> None:
    x, y, cw, ch = box
    out.parent.mkdir(parents=True, exist_ok=True)
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(src), "-frames:v", "1", "-vf",
                            f"crop={cw}:{ch}:{x}:{y},scale={FRAME_W}:{FRAME_H}:flags=lanczos,setsar=1", str(out)],
                           timeout=60)
    if rc != 0 or not out.exists():
        raise tools.ToolError("חיתוך תמונת הפתיחה נכשל: " + (err or "")[-200:], "decode_error")


def _english(text: str) -> Tuple[str, str]:
    """The user's optional words for the video model. Hebrew is translated by the LOCAL model; without one the
    words are left out and the user is told."""
    t = (text or "").strip()[:400]
    if not t:
        return "", ""
    if not re.search(r"[\u0590-\u05FF]", t):
        return t, ""
    try:
        out = llm.chat([{"role": "system", "content": "Translate the user's Hebrew into one short English sentence "
                                                      "for a video model. Output only the sentence."},
                        {"role": "user", "content": t}], actor="producer", timeout=60, effort="low")
        out = re.sub(r"\s+", " ", out).strip().strip('"')[:300]
        if out and not re.search(r"[\u0590-\u05FF]", out):
            return out, ""
    except Exception:  # noqa: BLE001
        pass
    return "", "התיאור שכתבת לא תורגם לאנגלית (אין מודל מקומי זמין), אז הסרטון נוצר בלי התיאור."


def video_workflow() -> Optional[str]:
    """A ComfyUI video workflow that starts from a picture and needs nothing else (not the motion-video one)."""
    from . import lookbook
    best = None
    for w in db.q("SELECT id, data FROM workflows ORDER BY created DESC"):
        d = db.jload(w["data"], {})
        m = d.get("mapping") or {}
        if d.get("format") != "api" or "prompt" not in m or "image" not in m or "motion_video" in m \
                or lookbook._is_image_workflow(d) or not d.get("video"):
            continue
        if d.get("builtin"):
            return w["id"]
        best = best or w["id"]
    return best


def _pick_engine(doc: Dict[str, Any]) -> Tuple[str, Optional[str], str]:
    from . import comfy, comfylaunch, h3_adapter, ltx_adapter
    wid = video_workflow()
    if wid and (comfy.test_connection().get("ok") or comfylaunch.can_launch()):
        return "comfyui", wid, ""
    if h3_adapter.test_connection().get("ok"):
        return "h3", None, ""
    if ltx_adapter.test_connection().get("ok"):
        return "ltx", None, ""
    return "", None, "לא מצאתי מנוע וידאו שמתחיל מתמונה: ComfyUI עם Wan, MiniMax H3 או LTX."


def angle_workflow() -> Optional[str]:
    from . import builtin_wf
    return builtin_wf.registered().get(ANGLE_WORKFLOW)


def angle_status() -> Dict[str, Any]:
    """Can the second shot get a new camera angle, and how. Reads the library and the workflows only."""
    from . import loras
    edit = loras.by_role("angles", ("qwen",))
    video = loras.by_role("angles", ("wan", "ltx"))
    wid = angle_workflow()
    frame = bool(edit and wid)
    why = ""
    if not edit and not video:
        why = "אין בספריית ה־LoRA קובץ Multiple-Angles"
    elif edit and not wid:
        why = "ה־LoRA של Multiple-Angles נמצא, אבל ה־workflow של Qwen-Image-Edit לא נוסף לאולפן (חיבורים ← דמויות זהות)"
    return {"available": frame or bool(video), "frame": frame, "lora_id": edit[0]["id"] if frame else None,
            "lora_name": edit[0]["name"] if frame else None, "video_lora_ids": [x["id"] for x in video],
            "video_lora_names": [x["name"] for x in video], "why": why}


def start(pid: str, asset_id: str, *, person: Optional[int] = None, prompt: str = "",
          engine: Optional[str] = None, job_params: Optional[Dict[str, Any]] = None,
          draft: bool = False, angles: bool = True) -> Dict[str, Any]:
    """draft: LTX first, any shot upgraded to Wan later. angles: the second shot gets a new camera angle when a
    Multiple-Angles LoRA is available (nothing changes otherwise)."""
    from . import pipeline
    doc = projects.get(pid)
    if doc.get("shots"):
        raise PhotoError("בפרויקט הזה כבר יש שוטים. ״צור סרטון מתמונה״ עובד בפרויקט חדש, כדי לא לדרוס עבודה קיימת.")
    if (doc.get("production") or {}).get("active"):
        raise PhotoError("ההפקה כבר רצה")
    a = _image(doc, asset_id)
    chk = (doc.get("photo_video") or {}).get("check") or {}
    if chk.get("asset_id") != asset_id:
        chk = check(pid, asset_id)
    people = chk.get("people") or []
    if len(people) > 1 and person is None:
        raise PhotoError("יש בתמונה כמה אנשים. בחר מי יופיע בסרטון.")
    if person is not None and not (0 <= int(person) < len(people)):
        raise PhotoError("האדם שנבחר לא נמצא בתמונה")
    who = people[int(person)] if person is not None else (people[0] if len(people) == 1 else None)
    if draft:
        from . import comfy, comfylaunch, ltx_adapter
        wid = video_workflow()
        if not ltx_adapter.test_connection().get("ok"):
            raise PhotoError("טיוטה מהירה דורשת את LTX, והוא לא מחובר")
        if not wid:
            raise PhotoError("טיוטה מהירה צריכה את Wan 2.2 לשדרוג, וה־workflow שלו לא נמצא (חיבורים ← מפריים לווידאו)")
        if not (comfy.test_connection().get("ok") or comfylaunch.can_launch()):
            raise PhotoError("טיוטה מהירה צריכה את ComfyUI לשדרוג ל־Wan, והוא לא זמין")
        engine, why = "ltx", ""
    elif engine:
        wid = video_workflow() if engine == "comfyui" else None
        why = "" if engine in pipeline.ENGINES and (engine != "comfyui" or wid) else "המנוע לא זמין"
    else:
        engine, wid, why = _pick_engine(doc)
    if why:
        raise PhotoError(why)
    src = projects.asset_path(pid, a)
    w, h = int(chk.get("width") or 0), int(chk.get("height") or 0)
    boxes = frame_boxes(w, h, who)
    extra_en, note = _english(prompt)
    ang = angle_status() if angles else {"available": False, "frame": False, "video_lora_ids": [], "why": ""}
    if engine == "demo":
        ang = {**ang, "frame": False}       # demo takes are synthetic: no image model is run for them
    frames = []
    for i, box in enumerate(boxes):
        out = projects.assets_dir(pid, "refs") / f"photo_{asset_id}_{SHOTS[i]['id']}.png"
        _cut(src, out, box)
        frames.append((out, box))

    def mut(d):
        ref = next((r for r in d.get("references") or [] if r.get("asset_id") == asset_id), None)
        if ref is None:
            ref = {"id": db.new_id("r_"), "asset_id": asset_id, "role": "character", "match": {}, "avoid": "",
                   "notes": "", "shot_ids": [], "used_visually": True, "created": db.now()}
            d.setdefault("references", []).append(ref)
        ref["role"] = "character"
        ref.pop("auto_role", None)
        ref["shot_ids"] = [s["id"] for s in SHOTS]
        b = d["brief"]
        b.update({"aspect": "9:16", "resolution": "1080x1920", "duration": SHOT_SECONDS * len(SHOTS)})
        if prompt.strip():
            b["concept"] = prompt.strip()[:400]
        d["approval_mode"] = "auto"
        d["characters"] = [{"id": "c1", "kind": "person", "name": "האדם מהתמונה", "name_en": "the person",
                            "look": "כמו בתמונה שהועלתה", "wardrobe": "", "props": "",
                            "constants": ["אותן פנים", "אותו שיער", "אותם בגדים"],
                            "constants_en": ["same face", "same hair", "same clothes"], "ref_ids": [ref["id"]],
                            "shots": [s["id"] for s in SHOTS], "locked": False, "source": "photo"}]
        d["scenes"] = [{"id": "sc1", "title": "תמונה לסרטון", "location": "כמו בתמונה", "time": "", "action": "",
                        "emotion": "", "sound": "", "transition": "חיתוך נקי", "shots": [s["id"] for s in SHOTS],
                        "locked": False, "source": "photo"}]
        d["shots"] = []
        for i, sp in enumerate(SHOTS):
            out, box = frames[i]
            fa = projects.add_asset(d, str(out.relative_to(projects.project_dir(pid))), "image", out.name,
                                    "derived", {"width": FRAME_W, "height": FRAME_H, "crop": list(box),
                                                "from_asset": asset_id},
                                    label=f"תמונת פתיחה {sp['id']}: חיתוך 9:16 מהתמונה המקורית")
            fa["thumb"] = fa["path"]
            d["shots"].append({
                "id": sp["id"], "n": i + 1, "order": i + 1, "scene_id": "sc1", "title": sp["title"],
                "duration": SHOT_SECONDS, "composition": "Vertical 9:16, person centred",
                "frame_size": sp["frame_size"], "angle": sp["angle"], "camera_move": sp["camera_move"],
                "lighting": "As in the photo", "character_ids": ["c1"], "action": sp["action"],
                "action_en": sp["en"].format(extra=""), "audio": "", "source_assets": [], "start_frame": fa["id"],
                "end_frame": None, "ref_ids": [ref["id"]], "model_target": "generic-video", "status": "planned",
                "priority": 5, "locked": False, "takes": [], "selected_take": None, "selection_reason": "",
                "notes": "", "source": "photo",
                "prompt": {"main": sp["en"].format(extra=(extra_en.rstrip(".") + ". ") if extra_en else ""),
                           "negative": None, "variants": [], "version": 1}})
            if sp["id"] == ANGLE_SHOT and ang.get("video_lora_ids"):
                d["shots"][-1]["lora_ids"] = list(ang["video_lora_ids"])   # a video-model angle LoRA: this shot only
        d["photo_video"] = {**(d.get("photo_video") or {}), "asset_id": asset_id, "person": person,
                            "started": db.now(), "engine": engine, "note": note, "draft": bool(draft),
                            "angles": {"asked": bool(angles), "frame": bool(ang.get("frame")),
                                       "lora_id": ang.get("lora_id"), "video_lora_ids": ang.get("video_lora_ids") or [],
                                       "why": ang.get("why") or ""}}
        projects.recompute_timing(d)
    projects.mutate(pid, mut, "תמונה לסרטון: 2 שוטים מהתמונה", "producer")
    security.audit("user", "photo_video.start", pid, {"asset_id": asset_id, "engine": engine,
                                                      "people": len(people), "person": person, "draft": bool(draft),
                                                      "angle_frame": bool(ang.get("frame"))})
    opts: Dict[str, Any] = {"workflow_id": wid, "lookbook": False, "photo": True,
                            "job_params": job_params or {}}
    if draft:
        opts.update({"draft": True, "quality_engine": "comfyui"})   # the same draft mechanism as any production
    return pipeline.start(pid, engine, opts)


class _Skip(Exception):
    """The new angle is not made; the crop stays. Never fails the shot."""


def wants_angle_frame(doc: Dict[str, Any], shot: Dict[str, Any], engine: str) -> bool:
    pv = doc.get("photo_video") or {}
    return bool(shot.get("source") == "photo" and shot["id"] == ANGLE_SHOT and engine not in ("demo", "footage")
                and (pv.get("angles") or {}).get("frame") and not (shot.get("new_angle") or {}).get("tried"))


def angle_frame(pid: str, sid: str, ctx) -> Dict[str, Any]:
    """S02's start frame with the camera turned (Qwen-Image-Edit + Multiple-Angles LoRA, from the wide crop), used
    only when the local vision model says the person still looks like the uploaded photo. Runs once per shot,
    inside its render job, before the video model; a redo or upgrade of the shot keeps the frame chosen here."""
    from . import builtin_wf, comfy, comfylaunch, config as cfg, loras, lookbook, media
    doc = projects.get(pid)
    pv = doc.get("photo_video") or {}
    shot = next(s for s in doc["shots"] if s["id"] == sid)
    res: Dict[str, Any] = {"tried": db.now(), "used": False}
    submitted = False
    try:
        lora = next((x for x in loras.library() if x["id"] == (pv.get("angles") or {}).get("lora_id")
                     and x.get("enabled", True)), None)
        if not lora or not os.path.isfile(lora.get("path") or ""):
            raise _Skip("ה־LoRA של Multiple-Angles כבר לא בספרייה או שהקובץ חסר")
        wid = angle_workflow()
        row = db.q1("SELECT * FROM workflows WHERE id=?", (wid,)) if wid else None
        if not row:
            raise _Skip("ה־workflow של Qwen-Image-Edit לא נמצא")
        wf = db.jload(row["data"], {})
        crop = next((a for a in doc["assets"] if a["id"] == shot.get("start_frame")), None)
        photo = next((a for a in doc["assets"] if a["id"] == pv.get("asset_id")), None)
        if not crop or not photo:
            raise _Skip("תמונת הפתיחה או התמונה המקורית לא נמצאו")
        ok, why = lookbook.vision_ready()
        if not ok:
            # without a likeness check there is no way to know the person was kept: the crop stays
            raise _Skip(why.split(" — ")[0] + " — אין בדיקת דמיון, אז נשאר החיתוך מהתמונה")
        ctx.log(f"זווית חדשה ל־{sid}: Qwen-Image-Edit + {lora['name']} מתוך תמונת הפתיחה")
        comfylaunch.ensure(ctx.log, ctx.cancelled)
        values = {"prompt": loras.add_triggers(ANGLE_PROMPT, [lora]), "negative": ANGLE_NEGATIVE,
                  "seed": comfy.random_seed(), "width": FRAME_W, "height": FRAME_H,
                  "image": comfy.upload_image(projects.asset_path(pid, crop))}
        ready = comfy.apply_mapping(wf["api"], wf.get("mapping") or builtin_wf.BUILTIN[ANGLE_WORKFLOW]["mapping"],
                                    values, prune_unset=True)
        v = comfy.validate(ready)
        if not v["ok"]:
            raise _Skip("ל־Qwen-Image-Edit חסרים קבצים ב־ComfyUI: " +
                        ", ".join([str(x) for x in (v.get("missing_nodes") or []) + (v.get("missing_models") or [])][:4]))
        with_lora = loras.comfy_apply(ready, [lora], ctx.log)
        if with_lora is ready:
            raise _Skip("ה־LoRA לא הופעל ב־ComfyUI (הקובץ צריך להיות בתיקיית ה־loras של ComfyUI)")
        comfy.free_memory(ctx.log)       # the video model may still be loaded from the previous shot
        prompt_id = comfy.submit(with_lora, comfy.new_client_id())
        submitted = True
        try:
            h = comfy.wait(prompt_id, ctx.log, ctx.cancelled, cfg.load_settings()["comfyui"]["timeout_s"])
        except Exception:
            comfy.interrupt(prompt_id)
            raise
        outs = [o for o in comfy.outputs_of(h) if o["filename"].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
        if not outs:
            raise _Skip("Qwen-Image-Edit הסתיים בלי תמונה")
        refs = projects.assets_dir(pid, "refs")
        raw = comfy.download(outs[0], refs)
        blank = media.image_blank(raw)
        if blank:
            raise _Skip("התמונה החדשה נפסלה: " + blank)
        out = refs / f"photo_{pv.get('asset_id')}_{sid}_angle_{db.new_id('')[-6:]}.png"
        rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(raw), "-frames:v", "1", "-vf",
                                f"scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=increase:flags=lanczos,"
                                f"crop={FRAME_W}:{FRAME_H},setsar=1", str(out)], timeout=60)
        if rc != 0 or not out.exists():
            raise _Skip("שמירת התמונה החדשה נכשלה: " + (err or "")[-160:])
        idn = lookbook.identity_check(pid, out, [{"role": "character", "name": "the person in the photo",
                                                  "asset": photo, "item_id": "photo"}], ctx.log)
        st = cfg.load_settings()
        bar = (st.get("photo_video") or {}).get("angle_min_identity")
        bar = int(bar if bar is not None else (st.get("look") or {}).get("min_identity", 7))
        score = idn.get("min") if idn.get("checked") else None
        res.update({"score": score, "bar": bar, "lora": lora["name"],
                    "differences": ((idn.get("per") or [{}])[0]).get("differences_he") or ""})
        res["used"] = score is not None and float(score) >= bar
        if not res["used"]:
            res["why"] = (f"הדמיון לתמונה נמוך ({score}/10, צריך {bar}) — נשאר החיתוך מהתמונה" if score is not None
                          else (idn.get("why") or "הדמיון לא נבדק") + " — נשאר החיתוך מהתמונה")
        res["_file"] = out
    except _Skip as e:
        res["why"] = str(e)
    except Exception as e:  # noqa: BLE001 — a failed new angle never fails the shot; a cancel still stops it
        if ctx.cancelled():
            raise
        res["why"] = f"יצירת הזווית החדשה נכשלה: {str(e)[:200]} — נשאר החיתוך מהתמונה"
    finally:
        if submitted:
            comfy.free_memory(ctx.log)   # the image model out of memory before the video model loads
    out_file = res.pop("_file", None)

    def mut(d):
        s = next(x for x in d["shots"] if x["id"] == sid)
        if out_file is not None:
            fa = projects.add_asset(d, str(out_file.relative_to(projects.project_dir(pid))), "image", out_file.name,
                                    "derived", {"width": FRAME_W, "height": FRAME_H, "from_asset": pv.get("asset_id"),
                                                "angle_of": s.get("start_frame"), "identity": res.get("score")},
                                    label=f"תמונת פתיחה {sid}: זווית חדשה (Multiple-Angles)")
            fa["thumb"] = fa["path"]
            res["asset_id"] = fa["id"]
            if res["used"]:
                s["crop_frame"] = s.get("start_frame")
                s["start_frame"] = fa["id"]
        s["new_angle"] = res
    projects.mutate(pid, mut, f"תמונה לסרטון: זווית חדשה ל־{sid}" + (" בשימוש" if res["used"] else " לא בשימוש"),
                    "producer")
    ctx.log(f"זווית חדשה ל־{sid}: " + (f"בשימוש (דמיון {res.get('score')}/10)" if res["used"] else res.get("why", "")))
    return res


def upgrade_shot(pid: str, sid: str) -> Dict[str, Any]:
    """A shot of the LTX draft is made again with Wan 2.2 from the same start frame. The draft take stays in the
    project, the other shot keeps its take, and the film is edited and exported again."""
    from . import pipeline
    doc = projects.get(pid)
    if not doc.get("photo_video"):
        raise PhotoError("אין כאן סרטון מתמונה")
    shot = next((s for s in doc.get("shots") or [] if s["id"] == sid), None)
    if not shot:
        raise PhotoError("השוט לא נמצא")
    if shot.get("locked"):
        raise PhotoError(f"{sid} נעול")
    take = next((t for t in doc.get("takes") or [] if t["id"] == shot.get("selected_take")), None)
    if take and take.get("origin") == "comfyui":
        raise PhotoError(f"{sid} כבר נוצר ב־Wan")
    try:
        pipeline.upgrade(pid, [sid])
    except ValueError as e:
        raise PhotoError(str(e)) from e
    security.audit("user", "photo_video.upgrade", pid, {"shot": sid})
    return status(pid)


def fix_segment(pid: str, sid: str, start: float, end: float) -> Dict[str, Any]:
    """Only seconds start..end of the shot's chosen take are drawn again (LTX retake); the rest of the take, the
    other shot, every earlier take and the earlier film stay. The new take goes through the same check, and the
    film is edited and exported again."""
    from . import ltx_adapter, pipeline
    doc = projects.get(pid)
    shot = next((s for s in doc.get("shots") or [] if s["id"] == sid), None)
    if not doc.get("photo_video") or not shot:
        raise PhotoError("השוט לא נמצא")
    take = next((t for t in doc.get("takes") or [] if t["id"] == shot.get("selected_take")), None)
    ta = next((a for a in doc["assets"] if take and a["id"] == take.get("asset_id")), None)
    if not ta:
        raise PhotoError("לשוט עוד אין טייק לתקן")
    dur = float((ta.get("meta") or {}).get("duration") or 0)
    start, end = round(float(start), 2), round(float(end), 2)
    if not (0 <= start < end <= dur + 0.05) or end - start < 0.3:
        raise PhotoError(f"בחר קטע של לפחות 0.3 שניות בתוך הטייק (0–{dur:.1f} שניות)")
    if not ltx_adapter.test_connection().get("ok"):
        raise PhotoError("תיקון קטע דורש את LTX, והוא לא מחובר")
    cmd = ltx_adapter.configured()["command"]
    if not ltx_adapter.has_option(cmd, "retake", "--start"):
        raise PhotoError("הגרסה המותקנת של LTX לא יודעת לתקן קטע")
    _prepare_again(pid, sid, f"מתקן את {sid}: שניות {start:.1f}–{end:.1f}")
    from . import jobs as jobs_mod
    prod = projects.get(pid).get("production") or {}
    jobs_mod.enqueue(pid, "render_take", f"תיקון קטע {sid} ({start:.1f}–{end:.1f} ש׳)",
                     {"shot_id": sid, "engine": "ltx", "retake": {"take_id": take["id"], "start": start, "end": end}},
                     heavy=True, priority=5, batch_id=prod.get("batch_id") or ("b_" + pid))
    security.audit("user", "photo_video.fix_segment", pid, {"shot": sid, "start": start, "end": end})
    pipeline.advance(pid)
    return status(pid)


def redo_shot(pid: str, sid: str) -> Dict[str, Any]:
    """One shot made again; the other shot keeps its take. Earlier takes stay in the project, and the film is
    edited and exported again (a new file; the earlier export stays)."""
    _prepare_again(pid, sid, f"יוצר מחדש את {sid}")
    security.audit("user", "photo_video.redo", pid, {"shot": sid})
    from . import pipeline
    pipeline.advance(pid)
    return status(pid)


def _prepare_again(pid: str, sid: str, step_note: str) -> None:
    """The production goes back to the rendering stage for this one shot; its current take is kept aside."""
    from . import approvals, pipeline
    doc = projects.get(pid)
    prod = doc.get("production") or {}
    if not doc.get("photo_video") or not prod:
        raise PhotoError("אין כאן סרטון מתמונה")
    shot = next((s for s in doc["shots"] if s["id"] == sid), None)
    if not shot:
        raise PhotoError("השוט לא נמצא")
    if shot.get("locked"):
        raise PhotoError(f"{sid} נעול")
    if prod.get("active") or pipeline.active_render(pid, sid):
        raise PhotoError("ההפקה עדיין רצה. אפשר ליצור שוט מחדש כשהיא נגמרת או נעצרת.")
    sj = pipeline._shot_jobs(pid)

    def mut(d):
        approvals.reset(pid, ["takes_review", "roughcut", "missing_take"])
        p = d["production"]
        base = p.setdefault("retry_base", {})
        s = next(x for x in d["shots"] if x["id"] == sid)
        if s.get("selected_take"):
            s["draft_take"] = s.get("selected_take")
        s["selected_take"] = None
        s["upgrade"] = True     # the rendering stage then ignores this shot's earlier takes
        base[sid] = sum(max(1, int(j.get("attempts") or 1)) for j in sj.get(sid, []) if not j["params"].get("ab"))
        others = [x for x in (p.get("upgrade") or {}).get("shots") or [] if x != sid]
        p.update({"active": True, "stage": "rendering",
                  "upgrade": {"shots": sorted(others + [sid]), "at": db.now(), "from": p.get("engine")}})
        for k in ("preview_job", "final_job", "halted"):
            p.pop(k, None)
        (p.get("options") or {}).get("job_params", {}).pop(sid, None)   # a retry starts clean
        for st in p.get("steps") or []:
            if st["key"] in ("rendering", "takes_review", "edit", "roughcut", "final", "delivered"):
                st["status"] = "pending"
                st.pop("detail", None)
        pipeline._set_step(d, "rendering", "active", step_note)
        p.setdefault("notes", []).append(step_note)
    projects.mutate(pid, mut, f"תמונה לסרטון: {step_note}", "user")


def keep_shot(pid: str, sid: str) -> Dict[str, Any]:
    """The flagged shot stays as it is: the take is marked as kept by the user and the alert goes away."""
    doc = projects.get(pid)
    shot = next((s for s in doc.get("shots") or [] if s["id"] == sid), None)
    if not doc.get("photo_video") or not shot or not shot.get("selected_take"):
        raise PhotoError("השוט לא נמצא או שאין לו טייק")

    def mut(d):
        s = next(x for x in d["shots"] if x["id"] == sid)
        t = next(x for x in d["takes"] if x["id"] == s["selected_take"])
        t["flag_kept"] = db.now()
    projects.mutate(pid, mut, f"תמונה לסרטון: {sid} נשאר כמו שהוא", "user")
    security.audit("user", "photo_video.keep", pid, {"shot": sid})
    return status(pid)


def _can_fix_segment() -> bool:
    from . import ltx_adapter
    try:
        return bool(ltx_adapter.test_connection().get("ok")
                    and ltx_adapter.has_option(ltx_adapter.configured()["command"], "retake", "--start"))
    except Exception:  # noqa: BLE001
        return False


def _issue(take: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the checks found in the chosen take of a shot, unless the user already chose to keep it."""
    if not take or take.get("flag_kept"):
        return None
    qc = take.get("qc") or {}
    f = qc.get("flag")
    if f:
        return {"kind": f.get("kind"), "note": f.get("note") or ""}
    if take.get("auto_accepted"):
        return {"kind": "auto", "note": take.get("auto_note") or ""}
    return None


def _likeness(take: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    idn = ((take or {}).get("qc") or {}).get("identity")
    if not idn:
        return None
    if idn.get("checked"):
        p = (idn.get("per") or [{}])[0]
        return {"score": idn.get("min"), "differences": p.get("differences_he") or ""}
    return {"score": None, "why": idn.get("why") or ""}


def _attempt(j: Dict[str, Any], doc: Dict[str, Any], typical: Optional[float]) -> Dict[str, Any]:
    """One render try of a shot as the live view shows it: times, stage and step while it draws, then the take and
    its check (a rejected take stays visible, so you see why it was drawn again). Technical data only."""
    take = next((t for t in doc.get("takes") or [] if t.get("job_id") == j["id"]), None)
    ta = next((a for a in doc["assets"] if take and a["id"] == take.get("asset_id")), None)
    qc = (take or {}).get("qc") or {}
    live = (j.get("result") or {}).get("live") if j["status"] == "running" else None
    eng = (j.get("params") or {}).get("engine") or ""
    return {"job_id": j["id"], "status": j["status"], "engine": eng, "created": j.get("created"),
            "started": j.get("started"), "finished": j.get("finished"), "typical_s": typical,
            "live": live and {k: live.get(k) for k in ("stage", "step", "steps", "percent", "left_s", "left_at",
                                                        "done", "at")},
            "take": ta and ta["path"], "verdict": qc.get("verdict"), "verdict_he": qc.get("verdict_he"),
            "note": ((qc.get("visual") or {}).get("note") or "")[:240],
            "error": j["status"] == "failed" and (j.get("error") or "")[:200] or ""}


def _live(pid: str, doc: Dict[str, Any], sj: Dict[str, List[Dict[str, Any]]], prod: Dict[str, Any]) -> Dict[str, Any]:
    """The behind-the-scenes panel: every render try per shot, the edit and film jobs, and the clock."""
    from . import jobs, pipeline
    all_j = jobs.list_jobs(pid)
    rates: Dict[str, Optional[float]] = {}

    def typical(engine: str) -> Optional[float]:
        if engine not in rates:
            m, measured = pipeline._rates(engine)["render_take"]
            rates[engine] = m if measured else None
        return rates[engine]

    per = {sid: [_attempt(j, doc, typical((j.get("params") or {}).get("engine") or ""))
                 for j in sorted(js, key=lambda j: j.get("created") or 0)] for sid, js in sj.items()}
    edit = [{"type": j["type"], "status": j["status"], "started": j.get("started"), "finished": j.get("finished")}
            for j in sorted(all_j, key=lambda j: j.get("created") or 0)
            if j["type"] in ("render_preview", "render_film")]
    t0 = min([j["created"] for j in all_j if j.get("created")] or [0]) or None
    ends = [j.get("finished") or 0 for j in all_j]
    busy = any(j["status"] in ("queued", "running", "held", "blocked") for j in all_j)
    return {"now": time.time(), "started": t0, "finished": None if busy or not ends else max(ends),
            "shots": per, "edit": edit}


def _angle_view(a: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not a:
        return None
    return {"used": bool(a.get("used")), "score": a.get("score"), "why": a.get("why") or "",
            "lora": a.get("lora") or ""}


def status(pid: str) -> Dict[str, Any]:
    """What the one-photo screen shows: each stage and each shot from the real queue and project."""
    from . import editor, jobs, pipeline
    doc = projects.get(pid)
    pv = doc.get("photo_video") or {}
    prod = doc.get("production") or {}
    sj = pipeline._shot_jobs(pid)
    draft = bool((prod.get("options") or {}).get("draft"))
    shots = []
    for s in doc.get("shots") or []:
        js = sorted(sj.get(s["id"], []), key=lambda j: j.get("created") or 0)
        last = js[-1] if js else None
        take = next((t for t in doc.get("takes") or [] if t["id"] == s.get("selected_take")), None)
        ta = next((a for a in doc["assets"] if take and a["id"] == take.get("asset_id")), None)
        fa = next((a for a in doc["assets"] if a["id"] == s.get("start_frame")), None)
        if take and editor.take_usable(take):
            st = "done"
        elif last and last["status"] in ("queued", "held", "blocked"):
            st = "queued"
        elif last and last["status"] == "running":
            st = "running"
        elif last and last["status"] in ("failed", "cancelled"):
            st = "failed"
        elif last and last["status"] == "succeeded":
            st = "checking"
        else:
            st = "waiting"
        shots.append({"id": s["id"], "title": s.get("title"), "status": st, "frame": fa and fa["path"],
                      "take": ta and ta["path"], "take_id": take and take["id"],
                      "attempts": sum(max(1, int(j.get("attempts") or 1)) for j in js),
                      "error": last and last["status"] == "failed" and (last.get("error") or "")[:300] or "",
                      "job_id": last and last["id"],
                      # likeness of the person in the take to the uploaded photo (0-10, local vision model)
                      "identity": _likeness(take),
                      # a problem the checks found in the chosen take: shown at the end with redo / keep
                      "issue": _issue(take) if take and st == "done" else None,
                      "take_duration": ta and (ta.get("meta") or {}).get("duration"),
                      # which engine drew the chosen take (ltx = fast draft, comfyui = Wan 2.2)
                      "engine": take and take.get("origin"),
                      "can_upgrade": bool(draft and take and take.get("origin") == "ltx" and st == "done"
                                          and not prod.get("active") and not s.get("locked")),
                      # the new camera angle of the second shot: used, or why the crop stayed
                      "new_angle": _angle_view(s.get("new_angle"))})
    film = prod.get("delivery") if prod.get("stage") == "delivered" else None
    return {"live": _live(pid, doc, sj, prod), "can_fix_segment": _can_fix_segment(), "asset_id": pv.get("asset_id"), "check": pv.get("check"), "note": pv.get("note") or "",
            "draft": draft, "angles": {k: (pv.get("angles") or {}).get(k) for k in ("asked", "frame", "why")},
            "engine": prod.get("engine_label") or prod.get("engine"), "stage": prod.get("stage"),
            "active": bool(prod.get("active")), "halted": prod.get("halted") or "",
            "steps": [{"key": x["key"], "label": x.get("label"), "status": x.get("status"),
                       "detail": x.get("detail", "")} for x in prod.get("steps") or []],
            "shots": shots, "film": film and {"path": film.get("path"), "poster": film.get("poster"),
                                              "duration": film.get("duration")}}
