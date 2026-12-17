"""The editor: builds an editable multi-track timeline from the shot list and
the selected takes, renders it with FFmpeg exactly as stored, and verifies
the delivered file.

Editorial choices (in/out points, transitions, exposure matching) are made
here as explicit, recorded decisions with a reason. FFmpeg only executes the
timeline; it does not choose the cuts.
"""
import json
import math
import statistics
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import db, media, planner, projects, security, tools

Log = Callable[[str], None]


class EditError(RuntimeError):
    pass


def _asset(doc, aid):
    return next((a for a in doc.get("assets", []) if a["id"] == aid), None)


def _take(doc, tid):
    return next((t for t in doc.get("takes", []) if t["id"] == tid), None)


def take_usable(t: Dict[str, Any]) -> bool:
    qc = t.get("qc") or {}
    return qc.get("verdict") == "pass" or t.get("user_approved") is True or t.get("auto_accepted") is True


def stale_report(doc: Dict[str, Any]) -> Dict[str, List[Dict[str, str]]]:
    """Which shots are "not up to date": the selected take was made from an older prompt,
    reference or start frame than the shot has now, or the timeline still holds another take.
    Only compares fields that are already recorded; a take with no record of an input is not flagged."""
    refs = {r["id"]: r for r in doc.get("references", [])}
    clips = {c.get("shot_id"): c for c in (doc.get("timeline") or {}).get("video") or [] if c.get("shot_id")}
    out: Dict[str, List[Dict[str, str]]] = {}
    for s in doc.get("shots", []):
        why: List[Dict[str, str]] = []
        t = _take(doc, s.get("selected_take")) if s.get("selected_take") else None
        if t:
            st = t.get("settings") or {}
            pv, now = t.get("prompt_version"), (s.get("prompt") or {}).get("version")
            if pv is not None and now is not None and pv != now:
                why.append({"kind": "prompt", "he": f"הפרומפט עודכן (גרסה {now}) אחרי הטייק (גרסה {pv})"})
            elif "prompt_version" in t and pv is None and now is not None and t.get("origin") != "footage":
                why.append({"kind": "prompt", "he": "הפרומפט עודכן אחרי הטייק (הטייק נוצר בלי פרומפט)"})
            used = st.get("image_ref_used")
            if used:
                first = (s.get("ref_ids") or [None])[0]
                if first != used:
                    why.append({"kind": "ref", "he": "הרפרנס של השוט הוחלף אחרי הטייק"})
                elif st.get("image_ref_asset") and (refs.get(used) or {}).get("asset_id") != st["image_ref_asset"]:
                    why.append({"kind": "ref", "he": "התמונה של הרפרנס הוחלפה אחרי הטייק"})
            sf = st.get("start_frame_used")
            if sf and s.get("start_frame") != sf:
                why.append({"kind": "start_frame", "he": "פריים הפתיחה הוחלף אחרי הטייק"})
        c = clips.get(s["id"])
        if c and not c.get("locked") and c.get("take_id") and c["take_id"] != s.get("selected_take"):
            why.append({"kind": "timeline", "he": "בציר הזמן עדיין יש טייק קודם — לבנות מחדש את העריכה"})
        if why:
            out[s["id"]] = why
    return out


def build_timeline(pid: str, doc: Dict[str, Any], log: Optional[Log] = None,
                   keep_locked: bool = True) -> Dict[str, Any]:
    brief = doc["brief"]
    w, h = planner.wh_for(brief.get("aspect", "16:9"), brief.get("resolution"))
    fps = int(brief.get("fps") or 24)
    old = doc.get("timeline") or {}
    old_locked = {c["shot_id"]: c for c in old.get("video", []) if c.get("locked")} if keep_locked else {}
    music = doc.get("music") or {}
    analysis = music.get("analysis") or {}
    sections = analysis.get("sections") or []
    decisions: List[str] = []
    issues: List[Dict[str, Any]] = []
    clips: List[Dict[str, Any]] = []
    lumas: Dict[str, float] = {}
    shots = sorted(doc.get("shots", []), key=lambda s: s.get("start", 0))
    for s in shots:
        if s["id"] in old_locked:
            c = dict(old_locked[s["id"]])
            c["start"] = s["start"]
            clips.append(c)
            decisions.append(f"{s['id']}: נשמר כפי שננעל בציר הזמן")
            continue
        tid = s.get("selected_take")
        t = _take(doc, tid) if tid else None
        if not t:
            issues.append({"shot": s["id"], "kind": "no_take", "he": f"לשוט {s['id']} אין טייק נבחר"})
            continue
        if not take_usable(t):
            issues.append({"shot": s["id"], "kind": "take_not_approved",
                           "he": f"הטייק הנבחר לשוט {s['id']} לא עבר בקרת איכות ולא אושר ידנית"})
            continue
        a = _asset(doc, t["asset_id"])
        src_dur = float((a.get("meta") or {}).get("duration") or 0) if a else 0
        is_still = a and a["type"] == "image"
        slot = float(s["duration"])
        if is_still:
            src_dur = slot + 2.0
        base_in = float(t.get("src_in") or 0)
        src_abs = src_dur
        src_dur = max(0.0, src_abs - base_in)
        handle_in = 0.0
        if src_dur >= slot + 0.6:
            handle_in = round(min(0.4, (src_dur - slot) / 2), 3)
            why = f"נקודת כניסה {handle_in} ש׳ — מדלג על תחילת הטייק ומשאיר חומר משני צדי החיתוך"
        elif src_dur >= slot:
            why = "הטייק באורך הנדרש בדיוק — אין עודף לחיתוך"
        else:
            issues.append({"shot": s["id"], "kind": "short_take",
                           "he": f"הטייק של {s['id']} קצר ב־{slot - src_dur:.2f} ש׳ מהמשך המתוכנן. "
                                 f"לא נמתח אוטומטית: בחר טייק חלופי, הפק טייק ארוך יותר או קצר את השוט."})
            slot = round(src_dur, 3)
            why = "קוצר לאורך הטייק בפועל (ללא מתיחה)"
        clip = {"id": "v_" + s["id"], "shot_id": s["id"], "take_id": t["id"], "asset_id": t["asset_id"],
                "origin": t.get("origin"), "start": s["start"], "dur": round(slot, 3), "in": round(base_in + handle_in, 3), "speed": 1.0,
                "src_dur": round(src_abs, 3), "still": bool(is_still),
                "transition_in": {"type": "cut", "dur": 0, "reason": "חיתוך נקי (ברירת מחדל)"},
                "exposure": 0.0, "reason": why, "locked": False, "reframe_x": s.get("reframe_x", 0.5),
                "reframe_reviewed": False}
        if t.get("luma") is not None:
            lumas[clip["id"]] = t["luma"]
        clips.append(clip)
    # transitions: fade in from black at start if the music opens quietly; dissolve into quiet sections
    if clips:
        first_quiet = bool(sections) and sections[0].get("label") in ("פתיחה",)
        clips[0]["transition_in"] = {"type": "fade_from_black", "dur": 0.5 if first_quiet else 0.3,
                                     "reason": "כניסה מהשחור — פתיחה שקטה" if first_quiet else "כניסה רכה לסרט"}
    sec_by_start = {round(s_["start"], 2): s_ for s_ in sections}
    emax = max([s_["energy"] for s_ in sections] or [1]) or 1
    for i in range(1, len(clips)):
        c, prev = clips[i], clips[i - 1]
        sec = None
        for s_ in sections:
            if abs(s_["start"] - c["start"]) < 0.4:
                sec = s_
        if sec and sec["energy"] / emax < 0.5 and sec.get("label") in ("סיום", "גשר", "בית"):
            tail_avail = prev["src_dur"] - (prev["in"] + prev["dur"])
            d = 0.6 if prev.get("still") else round(min(0.6, tail_avail - 0.02), 3)
            if prev.get("still") or d >= 0.3:
                c["transition_in"] = {"type": "dissolve", "dur": d,
                                      "reason": f"מעבר רך לכניסה ל{sec.get('label')} שקט יותר (ירידת אנרגיה)"}
            else:
                c["transition_in"]["reason"] = "חיתוך — אין מספיק חומר בסוף השוט הקודם למעבר רך"
    # user-chosen transition style (edit_prefs.transition); "auto" keeps the rules above
    prefs = doc.get("edit_prefs") or {}
    style = prefs.get("transition", "auto")
    if style != "auto" and clips:
        sec_starts = [s_["start"] for s_ in sections[1:]]
        # each section change gets its transition on the cut closest to it
        near = {}
        for x in sec_starts:
            j = min(range(1, len(clips)), key=lambda k: abs(clips[k]["start"] - x)) if len(clips) > 1 else None
            if j is not None:
                near[j] = next(s_ for s_ in sections if s_["start"] == x)
        for i in range(1, len(clips)):
            c, prev = clips[i], clips[i - 1]
            at_section = i in near
            tail_avail = 0.6 if prev.get("still") else prev["src_dur"] - (prev["in"] + prev["dur"]) - 0.02
            if style == "cut":
                c["transition_in"] = {"type": "cut", "dur": 0, "reason": "חיתוכים נקיים בלבד (בחירת סגנון)"}
                continue
            boundary = at_section or (not sections and i % 4 == 0)
            if not boundary:
                continue
            sec = near.get(i)
            loud = bool(sec) and sec["energy"] / emax >= 0.75
            if style == "flash" and loud:
                xs, d, why = "fadewhite", 0.25, "הבזק לבן קצר בכניסה לחלק אנרגטי"
            elif style == "dip":
                xs, d, why = "fadeblack", 0.5, "מעבר דרך שחור בין חלקים"
            elif style == "slide":
                xs, d, why = "smoothleft", 0.4, "החלקה בין חלקים"
            else:
                xs, d, why = "fade", 0.5, "דיזולב בין חלקים"
            d = round(min(d, tail_avail), 3)
            if d >= 0.2:
                c["transition_in"] = {"type": "dissolve", "style": xs, "dur": d, "reason": why}
            else:
                c["transition_in"] = {"type": "cut", "dur": 0,
                                      "reason": "חיתוך — אין מספיק חומר בסוף השוט הקודם למעבר"}
    # exposure match toward the median
    if len(lumas) >= 2:
        med = statistics.median(lumas.values())
        for c in clips:
            y = lumas.get(c["id"])
            if y is not None and abs(y - med) > 14:
                adj = max(-0.12, min(0.12, (med - y) / 255.0 * 0.8))
                c["exposure"] = round(adj, 3)
                decisions.append(f"{c['shot_id']}: תיקון חשיפה {adj:+.3f} (YAVG {y:.0f} מול חציון {med:.0f})")
    total = round(sum(c["dur"] for c in clips), 3) if clips else 0.0
    # audio
    audio = []
    if music.get("asset_id"):
        ma = _asset(doc, music["asset_id"])
        if ma:
            sd = analysis.get("duration") or (ma.get("meta") or {}).get("duration") or total
            audio.append({"id": "a_song", "asset_id": ma["id"], "role": "song", "start": 0.0, "in": 0.0,
                          "dur": round(float(sd), 3), "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0,
                          "duck_under_vo": False, "mute": False,
                          "note": "השיר המקורי ללא שינוי (ללא דעיכות/עיבוד). כל שינוי הוא בחירה נפרדת."})
    for old_a in (old.get("audio") or []):
        if old_a.get("role") in ("vo", "sfx") or (old_a.get("role") == "song" and not audio):
            audio.append(old_a)
        elif old_a.get("role") == "song" and audio:
            # keep the user's mix choices for the song
            for k in ("volume", "fade_in", "fade_out", "duck_under_vo", "mute", "in", "start"):
                if k in old_a:
                    audio[0][k] = old_a[k]
    # no song and no narration: the takes' own sound (e.g. LTX-2 renders with audio) carries the film
    if not any(a.get("role") in ("song", "vo") and not a.get("mute") for a in audio):
        with_sound = [c for c in clips if not c.get("still")
                      and ((_asset(doc, c["asset_id"]) or {}).get("meta") or {}).get("has_audio")]
        for c in with_sound:
            c["use_audio"] = True
        if with_sound:
            decisions.append(f"אין שיר או קריינות — נשמר הסאונד המקורי של {len(with_sound)} מתוך {len(clips)} קליפים"
                             + (" (בשאר: שקט)" if len(with_sound) < len(clips) else ""))
    tl = {"version": 1, "fps": fps, "width": w, "height": h, "aspect": brief.get("aspect", "16:9"),
          "video": clips, "audio": audio, "text": _texts(old, prefs, total), "end_fade": 0.8,
          "duration": total, "decisions": decisions, "issues": issues, "built": db.now(),
          "subtitles": old.get("subtitles") or {"enabled": False, "burn": False},
          "locked_ranges": old.get("locked_ranges") or []}
    tl["origin_summary"] = origin_summary(clips)
    return tl


def _texts(old: Dict[str, Any], prefs: Dict[str, Any], total: float) -> List[Dict[str, Any]]:
    items = [t for t in (old.get("text") or []) if t.get("kind") != "title" or not prefs.get("title")]
    if prefs.get("title") and total > 2:
        items.insert(0, {"text": prefs["title"], "start": 0.4, "end": round(min(3.4, total - 0.5), 2),
                         "kind": "title", "burn": True})
    return items


XFADE_STYLES = {"fade", "fadewhite", "fadeblack", "smoothleft", "smoothright", "circleopen", "wipeleft",
                "slideleft", "dissolve"}


def write_ass(items: List[Dict[str, Any]], path: Path, W: int, H: int) -> None:
    """Burned-in text via libass (handles Hebrew right-to-left shaping)."""
    def ts(t):
        cs = int(round(t * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"

    def clean(x):
        return str(x).replace("{", "(").replace("}", ")").replace("\\", "/").replace("\n", "\\N")
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Title,Arial,{max(24, H // 11)},&H00FFFFFF,&H00FFFFFF,&H64000000,&H80000000,1,0,0,0,100,100,1,0,1,"
        f"{max(2, H // 300)},{max(1, H // 400)},5,40,40,40,1",
        f"Style: Caption,Arial,{max(18, H // 20)},&H00FFFFFF,&H00FFFFFF,&H96000000,&H80000000,0,0,0,0,100,100,0,0,1,"
        f"{max(2, H // 360)},1,2,60,60,{max(20, H // 14)},1",
        # talking shorts: big bold words, white with a dark outline, a little below the middle (under the chin)
        f"Style: Short,Arial,{max(24, min(W, H) // 11)},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,1,0,0,0,100,100,0,0,1,"
        f"{max(3, min(W, H) // 120)},0,2,60,60,{int(H * 0.30)},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    ev = []
    for it in sorted(items, key=lambda x: x["start"]):
        st = "Title" if it.get("kind") == "title" else ("Short" if it.get("style") == "short" else "Caption")
        fade = {"Title": "{\\fad(500,500)}", "Short": "", "Caption": "{\\fad(150,150)}"}[st]
        body = it["rich"] if it.get("rich") else clean(it["text"])  # rich: word captions, already escaped
        ev.append(f"Dialogue: 0,{ts(it['start'])},{ts(it['end'])},{st},,0,0,0,,{fade}{body}")
    path.write_text("\n".join(head + ev) + "\n", "utf-8")


def origin_summary(clips: List[Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for c in clips:
        k = c.get("origin") or "unknown"
        out[k] = out.get(k, 0) + 1
    return out


def retime(tl: Dict[str, Any]) -> None:
    t = 0.0
    for c in tl["video"]:
        c["start"] = round(t, 3)
        t += c["dur"]
    tl["duration"] = round(t, 3)


def propose_trim(tl: Dict[str, Any], part: str, seconds: float) -> Tuple[Dict[str, Any], List[str]]:
    """'Shorten the opening by 1 s, keep everything else': trims the first clip's
    head (or the last clip's tail) and keeps the song in sync."""
    new = json.loads(json.dumps(tl))
    lines: List[str] = []
    if not new["video"]:
        raise EditError("ציר הזמן ריק")
    clip = new["video"][0] if part == "opening" else new["video"][-1]
    if clip.get("locked"):
        raise EditError(f"הקליפ {clip['shot_id']} נעול בציר הזמן — לא שיניתי דבר")
    if seconds >= clip["dur"] - 0.3:
        raise EditError("הקיצור ארוך מהשוט — לא שיניתי דבר")
    if part == "opening":
        clip["in"] = round(clip["in"] + seconds, 3)
        clip["dur"] = round(clip["dur"] - seconds, 3)
        lines.append(f"{clip['shot_id']}: נקודת כניסה {clip['in'] - seconds:.2f}→{clip['in']:.2f}, "
                     f"משך {clip['dur'] + seconds:.2f}→{clip['dur']:.2f}")
        for a in new["audio"]:
            if a["role"] == "song" and not a.get("locked"):
                a["in"] = round(a.get("in", 0) + seconds, 3)
                a["dur"] = round(a["dur"] - seconds, 3)
                lines.append(f"השיר יתחיל מ־{a['in']:.2f} ש׳ כדי לשמור על סנכרון החיתוכים (הקובץ המקורי לא משתנה)")
    else:
        clip["dur"] = round(clip["dur"] - seconds, 3)
        lines.append(f"{clip['shot_id']}: משך {clip['dur'] + seconds:.2f}→{clip['dur']:.2f}")
        for a in new["audio"]:
            if a["role"] == "song":
                a["dur"] = round(a["dur"] - seconds, 3)
                a["fade_out"] = max(a.get("fade_out", 0), 1.0)
                lines.append("השיר יקוצר באותה מידה עם דעיכה של שנייה בסוף")
    retime(new)
    lines.append(f"שאר {len(new['video']) - 1} הקליפים ללא שינוי בתוכן; זמני ההתחלה שלהם זזים ב־{seconds} ש׳.")
    lines.append(f"אורך חדש: {new['duration']:.2f} ש׳ (היה {tl['duration']:.2f}).")
    return new, lines


# ---------------------------------------------------------------- rendering

TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
           "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def _fill_blur(src_lab: str, w: int, h: int, fps: int, out_lab: str, n: int) -> str:
    """The whole frame fitted in the middle over a blurred, enlarged copy of itself (no black bars)."""
    return (f"{src_lab}split=2[bg{n}][fg{n}];"
            f"[bg{n}]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"scale={max(2, w // 8) // 2 * 2}:{max(2, h // 8) // 2 * 2},boxblur=8:2,scale={w}:{h},eq=brightness=-0.08[bgb{n}];"
            f"[fg{n}]scale={w}:{h}:force_original_aspect_ratio=decrease[fgs{n}];"
            f"[bgb{n}][fgs{n}]overlay=(W-w)/2:(H-h)/2,fps={fps},setsar=1,format=yuv420p{out_lab}")


def _norm_chain(w: int, h: int, fps: int, vertical_from: Optional[float] = None) -> str:
    if vertical_from is not None:
        rx = max(0.0, min(1.0, vertical_from))
        return (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}:(iw-{w})*{rx:.3f}:(ih-{h})/2,"
                f"fps={fps},setsar=1,format=yuv420p")
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"fps={fps},setsar=1,format=yuv420p")


def render(pid: str, doc: Dict[str, Any], tl: Dict[str, Any], out: Path, *, aspect: Optional[str] = None,
           preview: bool = False, label: str = "", log: Optional[Log] = None, cancel=None,
           job_id: Optional[str] = None) -> Dict[str, Any]:
    clips = tl["video"]
    if not clips:
        raise EditError("אין קליפים בציר הזמן")
    if tl.get("issues"):
        blocking = [i for i in tl["issues"] if i["kind"] in ("short_take",)]
        if blocking and not preview:
            raise EditError("יש בעיות פתוחות בציר הזמן: " + "; ".join(i["he"] for i in blocking))
    fps = int(tl["fps"])
    W, H = int(tl["width"]), int(tl["height"])
    vertical = aspect == "9:16" and tl.get("aspect") != "9:16"
    if vertical:
        not_reviewed = [c["shot_id"] for c in clips if not c.get("reframe_reviewed")]
        if not_reviewed:
            raise EditError("לא אושר מסגור אנכי לשוטים: " + ", ".join(not_reviewed) +
                            ". פתח ״ייצוא אנכי״, בדוק את החיתוך ואשר.")
        W, H = 1080, 1920
    if preview:
        scale = 640 / max(W, H) if max(W, H) > 640 else 1
        W, H = int(W * scale) // 2 * 2, int(H * scale) // 2 * 2
    args = [tools.ffmpeg(), "-y", "-hide_banner", "-v", "error"]
    filters: List[str] = []
    inputs = 0
    vlabels: List[Tuple[str, Dict[str, Any], float]] = []
    for i, c in enumerate(clips):
        a = _asset(doc, c["asset_id"])
        if not a:
            raise EditError(f"נכס חסר לקליפ {c['shot_id']}")
        src = projects.asset_path(pid, a)
        nxt = clips[i + 1] if i + 1 < len(clips) else None
        ext = nxt["transition_in"]["dur"] if nxt and nxt["transition_in"]["type"] == "dissolve" else 0.0
        seg = c["dur"] + ext
        if c.get("still"):
            args += ["-loop", "1", "-framerate", str(fps), "-t", f"{seg + 0.5:.3f}", "-i", str(src)]
        else:
            args += ["-i", str(src)]
        idx = inputs
        inputs += 1
        chain = f"[{idx}:v]trim=start={c['in']:.3f}:duration={seg:.3f},setpts=PTS-STARTPTS"
        if c.get("hdr"):
            if "zscale" in tools.ffmpeg_filters() and "tonemap" in tools.ffmpeg_filters():
                chain += "," + TONEMAP
            elif log and i == 0:
                log("אזהרה: הסרטון מצולם ב־HDR ול־FFmpeg אין zscale — הצבעים עלולים לצאת דהויים")
        if c.get("speed", 1.0) != 1.0:
            chain += f",setpts=PTS/{float(c['speed']):.4f}"
        fill = tl.get("fill") if tl.get("kind") == "talking" else None
        if fill == "blur":
            filters.append(_fill_blur(chain + ",", W, H, fps, f"[n{i}]", i))
            chain = f"[n{i}]null"
        elif fill == "crop":
            chain += "," + _norm_chain(W, H, fps, c.get("reframe_x", 0.5))
        else:
            chain += "," + _norm_chain(W, H, fps, c.get("reframe_x", 0.5) if vertical else None)
        if c.get("still"):
            chain += f",zoompan=z='min(zoom+0.0006,1.08)':d=1:s={W}x{H}:fps={fps}"
        if c.get("exposure"):
            chain += f",eq=brightness={c['exposure']:.3f}"
        chain += ",settb=AVTB"
        lab = f"v{i}"
        filters.append(chain + f"[{lab}]")
        vlabels.append((lab, c, seg))
    cur = vlabels[0][0]
    cur_len = vlabels[0][2]
    for i in range(1, len(vlabels)):
        lab, c, seg = vlabels[i]
        out_lab = f"x{i}"
        tr = c["transition_in"]
        if tr["type"] == "dissolve" and tr["dur"] > 0:
            off = c["start"]
            xs = tr.get("style") if tr.get("style") in XFADE_STYLES else "fade"
            filters.append(f"[{cur}][{lab}]xfade=transition={xs}:duration={tr['dur']:.3f}:offset={off:.3f}[{out_lab}]")
            cur_len = off + seg
        else:
            filters.append(f"[{cur}][{lab}]concat=n=2:v=1:a=0[{out_lab}]")
            cur_len = cur_len + seg
        cur = out_lab
    total = float(tl["duration"])
    post = []
    first = clips[0]["transition_in"]
    if first["type"] == "fade_from_black" and first["dur"] > 0:
        post.append(f"fade=t=in:st=0:d={first['dur']:.3f}")
    if tl.get("end_fade"):
        post.append(f"fade=t=out:st={max(0, total - tl['end_fade']):.3f}:d={tl['end_fade']:.3f}")
    burn = [t for t in (tl.get("text") or []) if t.get("burn") and t.get("text") and t["end"] > t["start"]]
    ass_path = None
    if burn and "ass" in tools.ffmpeg_filters():
        ass_path = out.with_name(out.stem + "_text.ass")
        out.parent.mkdir(parents=True, exist_ok=True)
        write_ass(burn, ass_path, W, H)
        post.append(f"ass={ass_path.name}")  # ffmpeg runs with cwd = output folder: no path escaping needed
    elif burn and log:
        log("אזהרה: ל־FFmpeg אין מסנן ass — הטקסט לא נצרב בווידאו (נשמר כקובץ SRT בלבד)")
    if label and "drawtext" in tools.ffmpeg_filters():
        post.append(media._label_filter(label, max(16, H // 30), "20").lstrip(","))
    post.append(f"trim=duration={total:.3f}")
    filters.append(f"[{cur}]" + ",".join(p for p in post if p) + "[vout]")
    # audio
    alabels = []
    own = any(c.get("use_audio") for c in clips)
    speech_lab = None
    if own:
        # the clips' own sound, cut exactly like the picture; clips without sound get silence of the same length
        parts = []
        for i, c in enumerate(clips):
            d = float(c["dur"])
            sp = float(c.get("speed", 1.0) or 1.0)
            if c.get("use_audio") and not c.get("still"):
                tempo = ""
                if abs(sp - 1.0) > 1e-3:
                    t, steps = sp, []
                    while t > 2.0:
                        steps.append(2.0); t /= 2.0
                    while t < 0.5:
                        steps.append(0.5); t /= 0.5
                    steps.append(t)
                    tempo = "".join(f",atempo={x:.4f}" for x in steps)
                filters.append(f"[{i}:a]atrim=start={c['in']:.3f}:duration={d * sp:.3f},asetpts=PTS-STARTPTS{tempo},"
                               f"aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={d:.3f},"
                               f"afade=t=in:d=0.01,afade=t=out:st={max(0, d - 0.012):.3f}:d=0.012[sp{i}]")
            else:
                filters.append(f"aevalsrc=0:s=48000:c=stereo:d={d:.3f}[sp{i}]")
            parts.append(f"[sp{i}]")
        filters.append("".join(parts) + f"concat=n={len(parts)}:v=0:a=1[speech]")
        speech_lab = "speech"
    vo_ranges = [(a["start"], a["start"] + a["dur"]) for a in tl.get("audio", []) if a["role"] == "vo"
                 and not a.get("mute")]
    for a in tl.get("audio", []):
        if a.get("mute"):
            continue
        asset = _asset(doc, a["asset_id"])
        if not asset:
            raise EditError("קובץ אודיו חסר בציר הזמן")
        args += ["-i", str(projects.asset_path(pid, asset))]
        idx = inputs
        inputs += 1
        ch = (f"[{idx}:a]atrim=start={a.get('in', 0):.3f}:duration={a['dur']:.3f},asetpts=PTS-STARTPTS,"
              f"aresample=48000,aformat=channel_layouts=stereo")
        if abs(float(a.get("volume", 1.0)) - 1.0) > 1e-6:
            ch += f",volume={float(a['volume']):.3f}"
        if a["role"] == "song" and a.get("duck_under_vo") and vo_ranges:
            for s_, e_ in vo_ranges:
                ch += f",volume=enable='between(t\\,{s_:.2f}\\,{e_:.2f})':volume=0.35"
        if a.get("fade_in"):
            ch += f",afade=t=in:st=0:d={a['fade_in']:.3f}"
        if a.get("fade_out"):
            ch += f",afade=t=out:st={max(0, a['dur'] - a['fade_out']):.3f}:d={a['fade_out']:.3f}"
        if a.get("start", 0) > 0:
            ms = int(a["start"] * 1000)
            ch += f",adelay={ms}|{ms}"
        lab = f"a{len(alabels)}"
        filters.append(ch + f"[{lab}]")
        alabels.append((lab, a))
    has_audio = bool(alabels) or bool(speech_lab)
    loud = tl.get("loudness") or {}
    lnorm = (f",loudnorm=I={float(loud['target']):.1f}:TP={float(loud.get('tp', -1.5)):.1f}:LRA=11,aresample=48000"
             if loud.get("target") is not None else "")
    if speech_lab:
        if alabels:
            # music under the voice: it dips automatically while someone speaks
            music = "".join(f"[{l}]" for l, _ in alabels)
            mix = f"{music}amix=inputs={len(alabels)}:normalize=0[mus];" if len(alabels) > 1 else ""
            mlab = "mus" if len(alabels) > 1 else alabels[0][0]
            filters.append(f"{mix}[speech]asplit=2[sp_a][sp_b];[{mlab}][sp_b]sidechaincompress=threshold=0.02:"
                           f"ratio=8:attack=15:release=350[duck];[sp_a][duck]amix=inputs=2:normalize=0:duration=first,"
                           f"apad,atrim=duration={total:.3f}{lnorm},alimiter=limit=0.84:level=disabled[aout]")
        else:
            filters.append(f"[speech]apad,atrim=duration={total:.3f}{lnorm},alimiter=limit=0.84:level=disabled[aout]")
    elif has_audio:
        if len(alabels) == 1:
            only = alabels[0][1]
            ch = f"[{alabels[0][0]}]apad,atrim=duration={total:.3f}"
            if float(only.get("volume", 1)) > 1.0:
                ch += ",alimiter=limit=0.95"
            filters.append(ch + "[aout]")
        else:
            filters.append("".join(f"[{l}]" for l, _ in alabels) +
                           f"amix=inputs={len(alabels)}:normalize=0:duration=longest,apad,"
                           f"atrim=duration={total:.3f},alimiter=limit=0.95[aout]")
    fc = ";".join(filters)
    args += ["-filter_complex", fc, "-map", "[vout]"]
    if has_audio:
        args += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k" if preview else "256k", "-ar", "48000"]
    subs = tl.get("subtitles") or {}
    srt_path = None
    if subs.get("enabled") and tl.get("text"):
        srt_path = out.with_suffix(".srt")
        write_srt(tl["text"], srt_path)
    if preview:
        args += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"]
    else:
        args += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high"]
    args += ["-pix_fmt", "yuv420p", "-r", str(fps), "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)]
    out.parent.mkdir(parents=True, exist_ok=True)
    if log:
        log(f"רנדר {'תצוגה קלה' if preview else 'סופי'} {W}x{H}@{fps} — {len(clips)} קליפים, {len(alabels)} ערוצי אודיו, {total:.2f} ש׳")
    rc, so, se = tools.run(args, job_id=job_id, timeout=7200, log=log, cancel_check=cancel, actor="editor",
                           cwd=str(out.parent))
    if rc != 0 or not out.exists():
        raise tools.ToolError("הרנדר נכשל: " + se[-1200:], "render_failed")
    return {"path": str(out), "width": W, "height": H, "duration": total, "srt": str(srt_path) if srt_path else None,
            "has_audio": has_audio, "vertical": vertical, "filter_complex": fc,
            "burned_text": len(burn) if ass_path else 0}


def write_srt(items: List[Dict[str, Any]], path: Path) -> None:
    def ts(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    lines = []
    for i, it in enumerate(sorted((x for x in items if x.get("srt") is not False), key=lambda x: x["start"]), 1):
        lines += [str(i), f"{ts(it['start'])} --> {ts(it['end'])}", it["text"], ""]
    path.write_text("\n".join(lines), "utf-8")


# ---------------------------------------------------------------- verification

def _gray(src: Path, t: float, tmp: Path, *, crop: Optional[str] = None) -> Optional[bytes]:
    vf = (crop + "," if crop else "") + "scale=32:18,format=gray"
    rc, _, _ = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", str(src),
                          "-frames:v", "1", "-vf", vf, "-f", "rawvideo", str(tmp)], timeout=60)
    if rc != 0 or not tmp.exists():
        return None
    return tmp.read_bytes()


def verify(pid: str, doc: Dict[str, Any], tl: Dict[str, Any], out: Path, *, vertical: bool = False,
           log: Optional[Log] = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []

    def add(name, ok, detail, warn=False):
        checks.append({"name": name, "status": "pass" if ok else ("warn" if warn else "fail"), "detail": detail})

    meta = media.probe(out)
    add("הקובץ נפתח", True, f"{meta.get('vcodec')} {meta.get('width')}x{meta.get('height')} @ {meta.get('fps')}")
    exp = float(tl["duration"])
    add("משך", abs((meta.get("duration") or 0) - exp) <= 0.12, f"{meta.get('duration'):.2f} ש׳ (צפוי {exp:.2f})")
    errs = media.decode_check(out, log)
    add("פענוח מלא של וידאו ואודיו", not errs, "ללא שגיאות" if not errs else "; ".join(errs[:3]))
    has_audio_tracks = any(not a.get("mute") for a in tl.get("audio", [])) or any(c.get("use_audio")
                                                                                  for c in tl["video"])
    if has_audio_tracks:
        add("ערוץ אודיו קיים", bool(meta.get("has_audio")), meta.get("acodec") or "חסר")
        if meta.get("audio_duration"):
            add("סנכרון אורך אודיו/וידאו", abs(meta["audio_duration"] - (meta.get("duration") or 0)) <= 0.1,
                f"אודיו {meta['audio_duration']:.2f} / קובץ {meta.get('duration'):.2f}")
        rc, _, se = tools.run([tools.ffmpeg(), "-v", "info", "-hide_banner", "-i", str(out), "-vn", "-af",
                               "volumedetect", "-f", "null", "-"], timeout=600)
        peak = None
        for line in se.splitlines():
            if "max_volume" in line:
                try:
                    peak = float(line.split("max_volume:")[1].split("dB")[0])
                except Exception:
                    pass
        add("ללא עיוות מעוצמה (שיא < 0dBFS)", peak is not None and peak < -0.05, f"שיא {peak} dBFS")
    else:
        add("אודיו", True, "לא הוגדר פסקול — הקובץ ללא אודיו", warn=True)
    # every clip is present: compare a frame mid-clip with the source frame
    tmpdir = projects.assets_dir(pid, "analysis")
    present = 0
    missing = []
    for c in tl["video"]:
        mid_tl = c["start"] + c["dur"] / 2
        a = _asset(doc, c["asset_id"])
        if not a or c.get("still"):
            present += 1
            continue
        src_t = c["in"] + (mid_tl - c["start"]) * c.get("speed", 1.0)
        # compare like with like: the source frame gets the same fit (bars) the render applied
        crop = (f"scale={int(tl['width'])}:{int(tl['height'])}:force_original_aspect_ratio=decrease,"
                f"pad={int(tl['width'])}:{int(tl['height'])}:(ow-iw)/2:(oh-ih)/2")
        out_crop = None
        fill = tl.get("fill") if tl.get("kind") == "talking" else None
        if c.get("hdr"):
            crop = None  # tone-mapped output vs. HDR source: skip pixel comparison below
        if fill == "crop":
            vertical_c = True
        else:
            vertical_c = vertical
        if fill == "blur" and crop:
            # compare only the sharp middle picture; the blurred sides are expected to differ
            sw, sh = (a.get("meta") or {}).get("width") or 16, (a.get("meta") or {}).get("height") or 9
            k = min(tl["width"] / sw, tl["height"] / sh)
            fw, fh = int(sw * k) // 2 * 2, int(sh * k) // 2 * 2
            out_crop = f"crop={fw}:{fh}:({int(tl['width'])}-{fw})/2:({int(tl['height'])}-{fh})/2"
            crop = f"scale={fw}:{fh}"
        if crop is None:
            present += 1
            continue
        if vertical_c and fill == "crop":
            W_, H_ = int(tl["width"]), int(tl["height"])
            crop = (f"scale={W_}:{H_}:force_original_aspect_ratio=increase,"
                    f"crop={W_}:{H_}:(iw-{W_})*{c.get('reframe_x', 0.5):.3f}:(ih-{H_})/2")
        elif vertical:
            crop = (f"scale=1080:1920:force_original_aspect_ratio=increase,"
                    f"crop=1080:1920:(iw-1080)*{c.get('reframe_x', 0.5):.3f}:(ih-1920)/2")
        g1 = _gray(out, mid_tl, tmpdir / "_o.gray", crop=out_crop)
        g2 = _gray(projects.asset_path(pid, a), src_t, tmpdir / "_s.gray", crop=crop)
        if g1 and g2 and len(g1) == len(g2):
            diff = sum(abs(x - y) for x, y in zip(g1, g2)) / len(g1)
            if diff - abs(c.get("exposure", 0)) * 255 < 28:
                present += 1
            else:
                missing.append(f"{c['shot_id']} (הפרש {diff:.0f})")
        else:
            missing.append(c["shot_id"])
    add("כל הקטעים בציר הזמן קיימים בקובץ", not missing,
        f"{present}/{len(tl['video'])} אומתו בהשוואת פריים" + (": חסר " + ", ".join(missing) if missing else ""))
    srt = out.with_suffix(".srt")
    if (tl.get("subtitles") or {}).get("enabled"):
        add("כתוביות", srt.exists(), "קובץ SRT נוצר" if srt.exists() else "חסר")
    blacks = media.detect_intervals(out, "black")
    unintended = [b for b in blacks if b["start"] > 1.0 and b["end"] < exp - 1.2]
    add("ללא שחור לא מתוכנן", not unintended, "לא נמצא" if not unintended else
        ", ".join(f"{b['start']:.1f}-{b['end']:.1f}" for b in unintended), warn=True)
    status = "fail" if any(c["status"] == "fail" for c in checks) else "pass"
    return {"status": status, "checks": checks, "meta": meta}


def poster(pid: str, doc: Dict[str, Any], tl: Dict[str, Any], out: Path, dst: Path) -> Path:
    # a frame from the strongest musical moment, else one third in
    t = tl["duration"] / 3
    secs = ((doc.get("music") or {}).get("analysis") or {}).get("sections") or []
    if secs:
        best = max(secs, key=lambda s: s["energy"])
        t = min(tl["duration"] - 0.5, best["start"] + 1.0)
    return media.frame_at(out, t, dst, width=1280)


def reframe_previews(pid: str, doc: Dict[str, Any], tl: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Frame per clip with the 9:16 window drawn on it, for review before export."""
    out = []
    d = projects.assets_dir(pid, "thumbs")
    for c in tl["video"]:
        a = _asset(doc, c["asset_id"])
        if not a:
            continue
        src = projects.asset_path(pid, a)
        t = c["in"] + c["dur"] / 2 if not c.get("still") else 0
        dst = d / f"reframe_{c['shot_id']}.jpg"
        rx = c.get("reframe_x", 0.5)
        vf = (f"scale=-2:480,drawbox=x=(iw-ih*9/16)*{rx:.3f}:y=0:w=ih*9/16:h=ih:color=yellow@0.9:t=4,"
              f"drawbox=x=0:y=0:w=(iw-ih*9/16)*{rx:.3f}:h=ih:color=black@0.55:t=fill,"
              f"drawbox=x=(iw-ih*9/16)*{rx:.3f}+ih*9/16:y=0:w=iw:h=ih:color=black@0.55:t=fill")
        args = [tools.ffmpeg(), "-y", "-v", "error"]
        if not c.get("still"):
            args += ["-ss", f"{t:.3f}"]
        args += ["-i", str(src), "-frames:v", "1", "-vf", vf, str(dst)]
        tools.run(args, timeout=60)
        out.append({"shot_id": c["shot_id"], "reframe_x": rx, "reviewed": c.get("reframe_reviewed", False),
                    "path": tools.rel(dst)})
    return out


def export_edl(tl: Dict[str, Any], doc: Dict[str, Any]) -> str:
    fps = int(tl["fps"])

    def tc(t):
        f = int(round(t * fps))
        return f"{f // (3600 * fps):02d}:{f // (60 * fps) % 60:02d}:{f // fps % 60:02d}:{f % fps:02d}"
    lines = [f"TITLE: {doc.get('name', 'studio')}", "FCM: NON-DROP FRAME", ""]
    for i, c in enumerate(tl["video"], 1):
        a = _asset(doc, c["asset_id"]) or {}
        reel = (c["shot_id"] + "        ")[:8]
        tr = "C   " if c["transition_in"]["type"] != "dissolve" else f"D {int(c['transition_in']['dur'] * fps):03d}"
        lines.append(f"{i:03d}  {reel} V     {tr}  {tc(c['in'])} {tc(c['in'] + c['dur'])} {tc(c['start'])} "
                     f"{tc(c['start'] + c['dur'])}")
        lines.append(f"* FROM CLIP NAME: {a.get('filename', '')}")
    return "\n".join(lines) + "\n"
