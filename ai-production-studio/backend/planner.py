"""Templates (no model), Hebrew request parsing and prompt building.

Everything produced here is marked ``source: "template"`` so the UI never
presents it as the work of a real model-backed agent."""
import re
from typing import Any, Dict, List, Optional, Tuple

from . import db

FRAME_SIZES = ["Extreme wide shot", "Wide shot", "Medium wide shot", "Medium shot", "Medium close-up", "Close-up",
               "Extreme close-up", "Insert"]
ANGLES = ["Eye level", "Low angle", "High angle", "Top-down", "Dutch angle", "Over-the-shoulder"]
MOVES = ["Static", "Slow dolly-in", "Dolly-out", "Pan left", "Pan right", "Tilt up", "Tilt down", "Tracking",
         "Handheld", "Crane up", "Orbit"]
LIGHTING = ["Soft key light", "Low-key, high contrast", "Golden hour backlight", "Night, practical lights",
            "Neon accents", "Overcast daylight", "Match lighting reference"]

ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350),
           "2.39:1": (1920, 804), "21:9": (1920, 822)}

MODEL_PROFILES: Dict[str, Dict[str, Any]] = {
    "generic-video": {"label": "מודל וידאו כללי", "kind": "video", "negative": False, "seed": False,
                      "aspect": True, "image_ref": False, "style": "natural", "max_words": 120},
    "comfyui-video": {"label": "ComfyUI — workflow וידאו ממופה", "kind": "video", "negative": "mapped",
                      "seed": "mapped", "aspect": "mapped", "image_ref": "mapped", "style": "natural",
                      "max_words": 150},
    "comfyui-image": {"label": "ComfyUI — workflow תמונה ממופה", "kind": "image", "negative": "mapped",
                      "seed": "mapped", "aspect": "mapped", "image_ref": "mapped", "style": "natural",
                      "max_words": 150},
    "mflux-z-image-turbo": {"label": "Z-Image-Turbo דרך MFLUX (סטילס בלבד)", "kind": "image", "negative": False,
                            "seed": True, "aspect": True, "image_ref": False, "style": "natural", "max_words": 200},
}


def wh_for(aspect: str, base: Optional[str] = None) -> Tuple[int, int]:
    if base and re.match(r"^\d+x\d+$", base):
        w, h = base.split("x")
        return int(w), int(h)
    return ASPECTS.get(aspect, (1920, 1080))


# ---------------------------------------------------------------- request parsing

HEB_NUM = {"אחד": 1, "אחת": 1, "שניים": 2, "שתיים": 2, "שני": 2, "שתי": 2, "שלושה": 3, "שלוש": 3, "ארבעה": 4,
           "ארבע": 4, "חמישה": 5, "חמש": 5, "שישה": 6, "שש": 6, "שבעה": 7, "שבע": 7, "שמונה": 8, "תשעה": 9,
           "תשע": 9, "עשרה": 10, "עשר": 10}


def _num(tok: str) -> Optional[float]:
    tok = tok.strip()
    if re.match(r"^\d+(\.\d+)?$", tok):
        return float(tok)
    return HEB_NUM.get(tok)


def parse_request(text: str) -> Dict[str, Any]:
    t = (text or "").strip()
    low = t.lower()
    res: Dict[str, Any] = {"raw": t}
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:שניות|שנ׳|ש׳|sec|seconds|s\b)", t)
    if m:
        res["duration"] = float(m.group(1))
    elif "שנייה" in t or "שניה" in t:
        res["duration_word"] = 1.0
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*[:/]\s*(\d{1,2})", t)
    if m:
        res["aspect"] = f"{m.group(1)}:{m.group(2)}"
    if "duration" not in res:
        m = re.search(r"(\d+(?:\.\d+)?)\s*דקות", t)
        if m:
            res["duration"] = float(m.group(1)) * 60
        elif re.search(r"דקה\s+וחצי", t):
            res["duration"] = 90.0
        elif re.search(r"חצי\s+דקה", t):
            res["duration"] = 30.0
        elif re.search(r"(?:^|\s)(?:של\s+)?דקה(?:\s|$|[.,])", t):
            res["duration"] = 60.0
    if "aspect" not in res:   # where it will be shown says the format
        if re.search(r"טיקטוק|טיק\s*טוק|רילס|ריילס|רילז|שורטס|סטורי|לאורך|אנכי", t):
            res["aspect"] = "9:16"
        elif re.search(r"ריבוע|מרובע", t):
            res["aspect"] = "1:1"
        elif re.search(r"פיד\s+(?:של\s+)?אינסטגרם|אינסטגרם\s+פיד|פוסט\s+(?:ל|ב)?אינסטגרם", t):
            res["aspect"] = "4:5"
        elif re.search(r"יוטיוב|אופקי|מסך\s+רחב", t):
            res["aspect"] = "16:9"
    m = re.search(r"(\d+|\S+)\s+שוטים", t)
    if m and _num(m.group(1)):
        res["shots"] = int(_num(m.group(1)))
    m = re.search(r"שוט\s*(?:מספר\s*)?#?(\d+)", t)
    if m:
        res["shot_n"] = int(m.group(1))
    if re.search(r"מה\s+המצב|מה\s+קורה|סטטוס|התקדמות|איפה\s+(?:אתה|זה)\s+עומד|כמה\s+זמן|מתי\s+(?:זה\s+)?"
                 r"(?:יסתיים|ייגמר|יגמר|תסיים|יהיה\s+מוכן|מוכן)|כמה\s+(?:עוד\s+)?נשאר|סיימת", t):
        res["intent"] = "status"
    elif not re.search(r"^(?:תפיק|הפק|תייצר|צור|תיצור)\s+(?:לי\s+)?מאפס", t) and re.search(r"שורט|ריל(?:ס)?\b|טיקטוק|רילז|מדבר\s+למצלמה|דיבור\s+למצלמה|תחתוך\s+(?:את\s+)?(?:ה)?שתיקות|"
                   r"(?:הוצא|תוציא|תוריד|הורד|חתוך|תחתוך)\s+(?:את\s+)?(?:ה)?(?:שתיקות|טייקים|גמגומים)", t) and not (
            re.search(r"\?\s*$", t) and not re.search(r"תעשה|תכין|הכן|צור|תחתוך|תוציא|תוריד", t)):
        res["intent"] = "talking_short"
        opts: Dict[str, Any] = {}
        if re.search(r"בלי\s+(?:ה)?תמלול|ללא\s+(?:ה)?תמלול|לא\s+(?:צריך\s+)?(?:ל)?תמלל", t):
            opts.update({"transcribe": False, "captions": False})
        if re.search(r"בלי\s+(?:ה)?כתוביות|ללא\s+(?:ה)?כתוביות|לא\s+(?:צריך\s+)?כתוביות", t):
            opts["captions"] = False
        if re.search(r"(?:עם|ו?תוסיף|הוסף)\s+(?:ה)?מוזיקה|(?:עם|ו?תוסיף|הוסף)\s+(?:את\s+)?(?:ה)?שיר", t):
            opts["music"] = True
        if re.search(r"ריבוע|1:1", t):
            opts["aspect"] = "1:1"
        elif re.search(r"אופקי|16:9|יוטיוב", t):
            opts["aspect"] = "16:9"
        elif re.search(r"4:5|אינסטגרם\s+פיד", t):
            opts["aspect"] = "4:5"
        if re.search(r"(?:בלי|ללא)\s+(?:רקע\s+)?(?:מטושטש|טשטוש)|חיתוך\s+מלא|תמלא\s+את\s+המסך", t):
            opts["fill"] = "crop"
        if re.search(r"פסים\s+שחורים", t):
            opts["fill"] = "pad"
        if re.search(r"(?:תשאיר|השאר|בלי\s+להוריד)\s+(?:את\s+)?(?:ה)?טייקים", t):
            opts["remove_retakes"] = False
        res["options"] = opts
    elif re.search(r"לוק\s*ויזואלי|לוקבוק|איך\s+(?:ה)?(?:דמויות|דמות|לוקיישן|סצנה|אביזרים)\s+(?:נראות|נראית|נראה|נראים|ייראו|ייראה|יראו)|"
                   r"(?:תמונות?|תמונה)\s+(?:ל|של\s+)(?:ה)?(?:דמויות|דמות|לוקיישנים|לוקיישן|אביזרים|שוטים|סצנה)|"
                   r"פריים(?:ים)?\s+לכל\s+(?:ה)?שוט|סטוריבורד\s+(?:מצויר|עם\s+תמונות)|קדם\s*הפקה\s+(?:חזותי|ויזואלי)", t):
        res["intent"] = "lookbook"
    elif re.search(r"מאפס|עד\s+(?:ל)?(?:ה)?מוצר\s+(?:ה)?מוגמר|מההתחלה\s+(?:ו)?עד\s+הסוף|באוטומציה\s+מלאה|"
                   r"(?:תפיק|הפק|תייצר|צור|תיצור)\s+(?:לי\s+)?(?:קליפ|סרט|סרטון|פרסומת)\s+(?:על|של|עם|ש)", t) and not (
            re.search(r"\?\s*$", t) and not re.search(r"תפיק|הפק|תייצר|צור|תיצור", t)):
        res["intent"] = "auto_produce"
    elif re.search(r"הפק\s+(?:סרט|קליפ)\s+מוגמר|הפק\s+מזה\s+קליפ|קליפ\s+מלא|סרט\s+מוגמר", t):
        res["intent"] = "produce_film"
    elif re.search(r"(קצר|הארך|קיצור|הארכה).{0,12}(פתיחה|סיום|התחלה)", t):
        res["intent"] = "trim_edit"
        m2 = re.search(r"(קצר|הארך)", t)
        res["direction"] = -1 if m2 and m2.group(1) == "קצר" else 1
        res["part"] = "opening" if re.search(r"פתיחה|התחלה", t) else "ending"
        mm = re.search(r"ב[־-]?\s*(\d+(?:\.\d+)?)\s*(?:שניות|שנ)", t)
        res["seconds"] = float(mm.group(1)) if mm else 1.0
    elif "shot_n" in res and re.search(r"נעל", t) and not re.search(r"בטל", t):
        res["intent"] = "lock_shot"
    elif "shot_n" in res and re.search(r"בטל\s+נעילה|שחרר", t):
        res["intent"] = "unlock_shot"
    elif "shot_n" in res and re.search(r"שנה|תשנה|עדכן|תעדכן|תקן|תהפוך|הפוך|רק", t):
        res["intent"] = "edit_shot"
        res["instruction"] = re.sub(r".*?שוט\s*(?:מספר\s*)?#?\d+\s*[:,\-–]?\s*", "", t, count=1)
    elif re.search(r"רגעים|הכי טוב|הקטעים הטובים|הטובים ביותר|בחר.{0,20}(קטעים|סרטונים)", t):
        res["intent"] = "moments"
    elif re.search(r"נתח|ניתוח", t) and re.search(r"וידאו|סרטון|קליפ|חומר", t):
        res["intent"] = "analyze_video"
    elif re.search(r"נתח|ניתוח", t) and re.search(r"שיר|אודיו|מוזיקה|פסקול", t):
        res["intent"] = "analyze_audio"
    elif re.search(r"תכנן|תכנון|בנה לוח|צור לוח|סטוריבורד|קדם[־-]?הפקה|תסריט|קליפ|סרטון|פרסומת", t) and not (
            # a question that merely mentions a clip is conversation, not a command to re-plan
            (re.search(r"\?\s*$", t) or re.match(r"(?:מה|איך|למה|האם|מי|איפה|תגיד|תסביר)\b", t))
            and not re.search(r"תכנן|בנה|צור|תכין|תעשה|הכן", t)):
        res["intent"] = "plan"
    elif re.search(r"אנימטיק", t):
        res["intent"] = "animatic"
    elif re.search(r"פרומפט", t):
        res["intent"] = "prompts"
    else:
        res["intent"] = "chat"
    return res


# ---------------------------------------------------------------- shot edits from Hebrew

EDIT_RULES: List[Tuple[str, str, str]] = [
    (r"אקסטרים\s*קלוז|תקריב\s+קיצוני", "frame_size", "Extreme close-up"),
    (r"קלוז[\s־-]*אפ|תקריב", "frame_size", "Close-up"),
    (r"מדיום|בינוני", "frame_size", "Medium shot"),
    (r"רחב|כללי|ווייד", "frame_size", "Wide shot"),
    (r"מלמטה|זווית נמוכה", "angle", "Low angle"),
    (r"מלמעלה|זווית גבוהה", "angle", "High angle"),
    (r"מבט על|דרון|אווירי", "angle", "Top-down"),
    (r"גובה עיניים", "angle", "Eye level"),
    (r"מתקרבת|דולי[\s־-]*אין|התקרבות", "camera_move", "Slow dolly-in"),
    (r"מתרחקת|דולי[\s־-]*אאוט|התרחקות", "camera_move", "Dolly-out"),
    (r"סטטי|נייח|בלי תנועה", "camera_move", "Static"),
    (r"מצלמה ביד|הנדהלד|רועדת", "camera_move", "Handheld"),
    (r"מעקב|עוקבת", "camera_move", "Tracking"),
    (r"מסתובבת סביב|אורביט|מקיפה", "camera_move", "Orbit"),
    (r"לילה", "lighting", "Night, practical lights"),
    (r"שקיעה|שעת זהב|זריחה", "lighting", "Golden hour backlight"),
    (r"ניאון", "lighting", "Neon accents"),
    (r"דרמטי|קונטרסט|חשוך", "lighting", "Low-key, high contrast"),
    (r"תאורה רכה|רך", "lighting", "Soft key light"),
]


def edit_from_instruction(shot: Dict[str, Any], instruction: str) -> Tuple[Dict[str, Any], List[str]]:
    patch: Dict[str, Any] = {}
    notes: List[str] = []
    for pat, field, val in EDIT_RULES:
        if field in patch:
            continue
        if re.search(pat, instruction):
            if shot.get(field) != val:
                patch[field] = val
                notes.append(f"{field}: {shot.get(field)} → {val}")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:שניות|שנ)", instruction)
    if m:
        patch["duration"] = float(m.group(1))
        notes.append(f"duration: {shot.get('duration')} → {patch['duration']}")
    if not patch:
        existing = shot.get("notes") or ""
        patch["notes"] = (existing + "\n" if existing else "") + "הערת במאי: " + instruction.strip()
        notes.append("לא זוהה שדה מובנה — ההוראה נשמרה כהערת במאי לשוט (ללא מודל שיחה)")
    return patch, notes


# ---------------------------------------------------------------- templates

def tmpl_brief(req: Dict[str, Any], current: Dict[str, Any], refs: List[Dict[str, Any]]) -> Dict[str, Any]:
    dur = req.get("duration") or current.get("duration") or 20
    aspect = req.get("aspect") or current.get("aspect") or "16:9"
    w, h = wh_for(aspect)
    assumptions = []
    if not req.get("duration"):
        assumptions.append({"text": f"משך {dur} שניות (לא צוין)", "field": "duration"})
    if not req.get("aspect"):
        assumptions.append({"text": f"יחס מסך {aspect} (לא צוין)", "field": "aspect"})
    assumptions.append({"text": "24 FPS", "field": "fps"})
    assumptions.append({"text": f"רזולוציה {w}x{h}", "field": "resolution"})
    if not current.get("audience"):
        assumptions.append({"text": "קהל: צופים ברשת, צפייה ראשונה ללא סאונד אפשרית", "field": "audience"})
    return {**current,
            "concept": current.get("concept") or (req.get("raw") or ""),
            "logline": current.get("logline") or "פתיחה חזותית שמציגה את החפץ המרכזי באווירה של רפרנס התאורה",
            "audience": current.get("audience") or "צופים ברשת",
            "tone": current.get("tone") or "קולנועי, מסתורי, מאופק",
            "aspect": aspect, "resolution": f"{w}x{h}", "fps": current.get("fps") or 24, "duration": dur,
            "constraints": current.get("constraints") or ["לשמור על מראה החפץ מהרפרנס", "בלי טקסט על המסך"],
            "deliverables": current.get("deliverables") or ["MP4 מוגמר", "לוח שוטים", "פרומפטים"],
            "schedule": current.get("schedule") or "קדם־הפקה → טייק מבחן → הפקה → עריכה גסה → מסירה",
            "assumptions": assumptions, "source": "template"}


SHOT_PATTERN = [
    ("Wide shot", "Eye level", "Slow dolly-in", "Establishing view of the space, the object small in frame",
     "הצגת המרחב, החפץ קטן בפריים"),
    ("Medium shot", "Low angle", "Static", "The object on a surface, light rakes across it",
     "החפץ על משטח, האור מחליק עליו"),
    ("Close-up", "Eye level", "Slow dolly-in", "Detail of the object's surface and edges",
     "פרט מקרוב של פני החפץ והקצוות"),
    ("Medium close-up", "High angle", "Orbit", "Camera circles the object, revealing its shape",
     "המצלמה מקיפה את החפץ וחושפת את צורתו"),
    ("Wide shot", "Eye level", "Dolly-out", "Pull back to reveal the full scene, closing image",
     "התרחקות שחושפת את הסצנה כולה, תמונת סיום"),
]


MIN_SHOT = 1.5


def quick_shots(duration: float) -> int:
    """Quick mode (short clips): about one shot per 4 seconds, at most 3."""
    return max(1, min(3, int(round(float(duration or 3) / 4.0)), int(float(duration or 3) // MIN_SHOT) or 1))   # seconds: the shortest shot planned when the user did not ask for a number of shots


def _split(total: float, n: int) -> List[float]:
    base = round(total / n, 2)
    ds = [base] * n
    ds[-1] = round(total - base * (n - 1), 3)
    return ds


def tmpl_board(doc: Dict[str, Any], req: Dict[str, Any]) -> Dict[str, Any]:
    """Characters, scene, shots and continuity from the brief and references."""
    brief = doc["brief"]
    total = float(brief.get("duration") or 20)
    if req.get("shots"):
        n = int(req["shots"])
        n = max(1, min(n, 200, max(1, int(total // 0.5))))
    else:
        # a shot shorter than ~1.5 s flickers past (a 3 s film is 2 shots, not 5 of 0.6 s)
        n = max(1, min(5, int(total // MIN_SHOT)))
    refs = doc.get("references") or []
    obj_refs = [r["id"] for r in refs if r.get("role") in ("object", "character")]
    light_refs = [r["id"] for r in refs if r.get("role") == "lighting"]
    char = {"id": "c1", "kind": "object", "name": "החפץ המרכזי", "look": "כפי שמופיע ברפרנס החפץ",
            "wardrobe": "", "props": "", "constants": ["צורה", "צבע", "חומר", "לוגו ללא שינוי"],
            "name_en": "the hero object", "constants_en": ["same shape", "same color", "same material",
                                                          "logo unchanged"],
            "ref_ids": obj_refs, "shots": [], "locked": False, "source": "template"}
    scene = {"id": "sc1", "title": "פתיחה", "location": "חלל פנימי חשוך", "time": "לילה",
             "action": "החפץ נחשף בהדרגה באור", "emotion": "סקרנות → הבטחה", "sound": "אווירה שקטה, צליל נמוך",
             "transition": "חיתוך נקי", "shots": [], "locked": False, "source": "template"}
    shots = []
    durs = _split(total, n)
    for i in range(n):
        fs, ang, mv, act_en, act_he = SHOT_PATTERN[i % len(SHOT_PATTERN)]
        sid = f"S{i + 1:02d}"
        shots.append({
            "id": sid, "n": i + 1, "order": i + 1, "scene_id": "sc1", "title": act_he,
            "duration": durs[i], "composition": "Rule of thirds, object on the right third" if i % 2 else
            "Centered subject, symmetrical", "frame_size": fs, "angle": ang, "camera_move": mv,
            "lighting": "Match lighting reference" if light_refs else "Low-key, high contrast",
            "character_ids": ["c1"], "action": act_he, "action_en": act_en, "audio": "Ambient room tone",
            "source_assets": [], "start_frame": None, "end_frame": None, "ref_ids": obj_refs + light_refs,
            "model_target": "generic-video", "status": "planned", "priority": 5, "locked": False,
            "takes": [], "selected_take": None, "selection_reason": "", "notes": "", "prompt": None,
            "source": "template"})
        char["shots"].append(sid)
        scene["shots"].append(sid)
    cont = [{"id": "k1", "text": "אותו חפץ בכל השוטים (צורה, צבע, חומר)", "locked": True},
            {"id": "k2", "text": "לא לשנות את הלוגו", "locked": True},
            {"id": "k3", "text": "תאורה לפי רפרנס התאורה" if light_refs else "תאורה עקבית בין השוטים",
             "locked": False}]
    return {"characters": [char], "scenes": [scene], "shots": shots, "continuity": cont}


def tmpl_script(doc: Dict[str, Any]) -> Dict[str, Any]:
    shots = doc.get("shots") or []
    lines = [f"{s['id']} ({s['duration']} ש׳): {s.get('action', '')}" for s in shots]
    return {"structure": "פתיחה ← חשיפה ← פרט ← תנועה ← סיום", "narration": "", "dialogue": "",
            "text": "\n".join(lines), "source": "template"}


def tmpl_music_board(doc: Dict[str, Any], analysis: Dict[str, Any], min_shots: int = 5) -> Dict[str, Any]:
    """Direction map + shots that follow the song: longer shots in quiet parts,
    shorter in high-energy parts, boundaries on beats, total == song length."""
    secs = analysis["sections"]
    beats = analysis.get("beats") or []
    dur = analysis["duration"]
    es = [s["energy"] for s in secs] or [1]
    emax = max(es) or 1
    music_map = []
    shot_bounds: List[Tuple[float, float, str]] = []
    chorus_seen = 0
    for s in secs:
        rel = s["energy"] / emax
        pace = 2.5 if rel > 0.75 else (3.5 if rel > 0.45 else 5.5)
        lab = s.get("label", "")
        if lab == "פזמון":
            chorus_seen += 1
            visuals = "מוטיב חוזר: החפץ במרכז באור חם" + (" — הפעם בתנועה ובקרבה גדולה יותר" if chorus_seen > 1 else "")
        elif lab in ("פתיחה",):
            visuals = "חשיפה איטית של המרחב"
        elif lab in ("סיום",):
            visuals = "התרחקות ושקט, שוט ארוך"
        elif lab == "גשר":
            visuals = "שבירה חזותית: זווית חדשה, צבע קר"
        else:
            visuals = "התקרבות הדרגתית לפרטים"
        music_map.append({"section_id": s["id"], "start": s["start"], "end": s["end"], "label": lab,
                          "emotion": "שיא" if rel > 0.75 else ("בנייה" if rel > 0.45 else "שקט"),
                          "visuals": visuals, "character": "c1", "motion": "דינמית" if rel > 0.75 else "איטית",
                          "color": "חם" if lab == "פזמון" else "קר־ניטרלי", "cut_pace_s": pace,
                          "source": "template"})
        length = s["end"] - s["start"]
        k = max(1, round(length / pace))
        for j in range(k):
            a = s["start"] + length * j / k
            b = s["start"] + length * (j + 1) / k
            shot_bounds.append((a, b, s["id"]))
    # make sure there are at least min_shots by splitting the longest
    while len(shot_bounds) < min_shots:
        i = max(range(len(shot_bounds)), key=lambda k: shot_bounds[k][1] - shot_bounds[k][0])
        a, b, sid = shot_bounds[i]
        mid = (a + b) / 2
        shot_bounds[i:i + 1] = [(a, mid, sid), (mid, b, sid)]
    # snap internal cut points to the nearest beat (within 0.35 s), never to every beat
    cuts = [b for _, b, _ in shot_bounds[:-1]]
    snapped = []
    for c in cuts:
        nb = min(beats, key=lambda x: abs(x - c)) if beats else c
        snapped.append(round(nb if abs(nb - c) <= 0.35 else c, 3))
    edges = [0.0] + snapped + [round(dur, 3)]
    shots = []
    for i in range(len(shot_bounds)):
        fs, ang, mv, act_en, act_he = SHOT_PATTERN[i % len(SHOT_PATTERN)]
        sec = shot_bounds[i][2]
        mm = next(m for m in music_map if m["section_id"] == sec)
        d = round(edges[i + 1] - edges[i], 3)
        shots.append({"id": f"S{i + 1:02d}", "n": i + 1, "order": i + 1, "scene_id": "sc1", "title": act_he,
                      "duration": d, "composition": "Centered subject", "frame_size": fs, "angle": ang,
                      "camera_move": "Static" if mm["motion"] == "איטית" and i % 2 else mv,
                      "lighting": "Golden hour backlight" if mm["color"] == "חם" else "Low-key, high contrast",
                      "character_ids": ["c1"], "action": act_he + f" ({mm['label']})", "action_en": act_en,
                      "audio": "Song", "source_assets": [], "ref_ids": [], "model_target": "generic-video",
                      "status": "planned", "priority": 5, "locked": False, "takes": [], "selected_take": None,
                      "selection_reason": "", "notes": "", "prompt": None, "music_section": sec,
                      "source": "template", "start_frame": None, "end_frame": None})
    starts = [edges[i] for i in range(len(shot_bounds))]
    for sh, st in zip(shots, starts):
        sh["start"] = round(st, 3)
    lines = (doc.get("music") or {}).get("lyrics_lines") or []
    if lines:
        from . import lyrics
        lyrics.attach(shots, lines)
    if (doc.get("brief") or {}).get("reuse_chorus", True):
        reuse_chorus(shots, music_map)
    return {"music_map": music_map, "shots": shots}


def reuse_chorus(shots: List[Dict[str, Any]], music_map: List[Dict[str, Any]]) -> int:
    """A chorus that comes back shows the first chorus's shots again (a real music-video habit, and each
    reused shot is one render fewer). The first shot of every repeat stays new, so the return feels fresh.
    A shot is reused only when its source is at least as long — the edit never stretches a take."""
    chor = [m["section_id"] for m in music_map if m.get("label") == "פזמון"]
    if len(chor) < 2:
        return 0
    first = [s for s in shots if s.get("music_section") == chor[0]]
    n = 0
    for sec in chor[1:]:
        rep = [s for s in shots if s.get("music_section") == sec]
        for j, s in enumerate(rep):
            if j == 0 or not first:
                continue
            src = first[j % len(first)]
            if float(src["duration"]) + 1e-6 >= float(s["duration"]):
                s["reuse_of"] = src["id"]
                s["action"] = src["action"]
                s["action_en"] = src["action_en"]
                n += 1
    return n


# ---------------------------------------------------------------- prompts

def build_prompt(doc: Dict[str, Any], shot: Dict[str, Any], profile_id: str = "generic-video",
                 caps: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    prof = dict(MODEL_PROFILES.get(profile_id, MODEL_PROFILES["generic-video"]))
    if caps:
        prof.update(caps)
    brief = doc.get("brief", {})
    chars = [c for c in doc.get("characters", []) if c["id"] in (shot.get("character_ids") or [])]
    locked_words = []
    prev = shot.get("prompt") or {}
    locked_words = prev.get("locked_words") or []
    subj = "; ".join(f"{c['name_en'] if c.get('name_en') else 'the hero object'}"
                     f" ({c.get('look_en') or ', '.join(c.get('constants_en') or ['same shape, color, material'])})"
                     for c in chars) or "the subject"
    cont = [k["text"] for k in doc.get("continuity", []) if k.get("locked")]
    theme = (brief.get("concept_en") or "").strip().rstrip(".")
    parts = {
        "theme": theme,
        "subject": subj,
        "action": shot.get("action_en") or "",
        "environment": shot.get("environment_en") or next(
            (sc.get("location_en") for sc in doc.get("scenes", []) if sc.get("location_en")
             and (shot["id"] in (sc.get("shots") or []) or sc.get("id") == shot.get("scene_id"))), None)
        or "dark interior space",
        "composition": f"{shot.get('frame_size', '')}, {shot.get('composition', '')}".strip(", "),
        "camera": f"{shot.get('angle', '')}".strip(),
        "motion": shot.get("camera_move", "") if prof["kind"] == "video" else "",
        "lighting": shot.get("lighting", ""),
        "color": shot.get("color_en") or "muted palette with warm highlights",
        "style": (brief.get("style_ref_en") or "").strip().rstrip("."),
        "continuity": "consistent with previous shots" + ("; " + "; ".join(locked_words) if locked_words else ""),
    }
    if (shot.get("blockout") or {}).get("scene"):  # the user directed this camera in the grey sketch
        from . import blockout
        parts["camera"] = ("over-the-shoulder, " if shot.get("angle") == "Over-the-shoulder" else "") + \
            blockout.camera_words(blockout.scene_of(doc, shot))  # replaces angle and move
        parts["motion"] = ""
    if shot.get("lighting") == "Match lighting reference":
        parts["lighting"] = "lighting matching the reference image (direction, softness, color temperature)"
    order = ["theme", "subject", "action", "environment", "composition", "camera", "motion", "lighting", "color",
             "style", "continuity"]
    main = ". ".join(p for p in (parts[k] for k in order) if p) + "."
    conservative = f"{parts['composition']} of {parts['subject']}. {parts['action']}. {parts['lighting']}."
    cinematic = main + " Cinematic, 35mm lens, shallow depth of field, subtle film grain, natural motion blur."
    if prof["kind"] == "image":
        cinematic = cinematic.replace("natural motion blur", "crisp still frame")
    params: Dict[str, Any] = {}
    w, h = wh_for(brief.get("aspect", "16:9"), brief.get("resolution"))
    supported = []
    if prof.get("aspect"):
        params["width"], params["height"] = w, h
        supported.append("aspect")
    if prof.get("seed"):
        params["seed"] = prev.get("params", {}).get("seed") or 1234
        supported.append("seed")
    negative = None
    if prof.get("negative"):
        negative = "text, watermark, logo distortion, extra objects, deformed shape, flicker"
        supported.append("negative")
    if prof.get("image_ref") and shot.get("ref_ids"):
        params["image_ref"] = shot["ref_ids"][0]
        supported.append("image_ref")
    explanation = (f"שוט {shot['n']}: {shot.get('frame_size')} / {shot.get('angle')} / {shot.get('camera_move')}. "
                   f"הפרומפט נבנה ישירות ממפרט השוט, בלי פרטים שאינם בו. "
                   f"המודל היעד: {prof['label']}. פרמטרים נתמכים: {', '.join(supported) or 'טקסט בלבד'}.")
    if cont:
        explanation += " דגשים נעולים: " + "; ".join(cont)
    return {"main": main, "explanation_he": explanation, "parts": parts,
            "variants": [{"name": "שמרנית", "text": conservative, "why_he": "מינימום תוספות — רק מה שבמפרט"},
                         {"name": "קולנועית", "text": cinematic, "why_he": "אותו מפרט + שפת עדשה וטקסטורה"}],
            "negative": negative, "params": params, "profile": profile_id, "locked_words": locked_words,
            "source": "template", "created": db.now()}
