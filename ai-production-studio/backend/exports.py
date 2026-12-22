"""Document exports: printable storyboard (HTML → PDF via the browser's print),
shot list CSV/JSON, prompts Markdown, timeline JSON and a cuts-only EDL."""
import base64
import csv
import html
import io
import json
from typing import Any, Dict, List

from . import editor, projects

ORIGIN_HE = {"demo": "דמו סינתטי", "comfyui": "נוצר במודל (ComfyUI)", "ltx": "נוצר במודל (LTX-2.3)", "mlx-still": "סטיל ממודל MLX",
             "upload": "חומר שהועלה", "still": "סטיל"}


def shots_csv(doc: Dict[str, Any]) -> str:
    buf = io.StringIO()
    cols = ["id", "start", "end", "duration", "frame_size", "angle", "camera_move", "lighting", "composition",
            "action", "action_en", "audio", "model_target", "status", "locked", "selected_take", "prompt"]
    w = csv.writer(buf)
    w.writerow(cols)
    for s in doc["shots"]:
        row = [s.get(c) if c != "prompt" else (s.get("prompt") or {}).get("main", "") for c in cols]
        w.writerow(row)
    return "﻿" + buf.getvalue()


def shots_json(doc: Dict[str, Any]) -> str:
    keep = {k: doc.get(k) for k in ("name", "brief", "characters", "scenes", "shots", "continuity")}
    return json.dumps(keep, ensure_ascii=False, indent=2)


def prompts_md(doc: Dict[str, Any]) -> str:
    out = [f"# פרומפטים — {doc['name']}", ""]
    for s in doc["shots"]:
        p = s.get("prompt") or {}
        out += [f"## {s['id']} · {s.get('duration')}s · {s.get('frame_size')} / {s.get('angle')} / {s.get('camera_move')}",
                "", f"> {p.get('explanation_he', '')}", "", "**Main**", "", "```", p.get("main", ""), "```", ""]
        for v in p.get("variants") or []:
            out += [f"**{v['name']}** — {v.get('why_he', '')}", "", "```", v["text"], "```", ""]
        if p.get("negative"):
            out += ["**Negative**", "", "```", p["negative"], "```", ""]
        if p.get("params"):
            out += ["Params: `" + json.dumps(p["params"]) + "`", ""]
        out.append(f"_מקור: {'תבנית (ללא מודל)' if p.get('source') == 'template' else p.get('source', '')}_\n")
    return "\n".join(out)


def storyboard_html(pid: str, doc: Dict[str, Any]) -> str:
    def img_for(s):
        aid = None
        t = next((t for t in doc["takes"] if t["id"] == s.get("selected_take")), None)
        if s.get("start_frame"):
            aid = s["start_frame"]
        else:
            lk = next((i for i in doc.get("lookbook") or [] if i["kind"] == "frame" and i.get("ref") == s["id"]
                       and i.get("selected")), None)
            if lk:
                aid = lk["selected"]
            elif s.get("ref_ids"):
                r = next((r for r in doc["references"] if r["id"] == s["ref_ids"][0]), None)
                aid = r and r["asset_id"]
        thumb = None
        if t:
            a = next((a for a in doc["assets"] if a["id"] == t["asset_id"]), None)
            if a and a.get("thumb"):
                thumb = a["thumb"]
        if not thumb and aid:
            a = next((a for a in doc["assets"] if a["id"] == aid), None)
            thumb = a and (a.get("thumb") or (a["path"] if a["type"] == "image" else None))
        if not thumb:
            return ""
        try:
            p = projects.project_dir(pid) / thumb
            b = base64.b64encode(p.read_bytes()).decode()
            mime = "image/png" if str(p).endswith(".png") else "image/jpeg"
            return f'<img src="data:{mime};base64,{b}">'
        except Exception:
            return ""
    e = html.escape
    b = doc["brief"]
    cards = []
    for s in doc["shots"]:
        cards.append(f"""<div class="card"><div class="img">{img_for(s) or '<span>אין תמונה</span>'}</div>
<h3>{e(s['id'])} · {s['start']:.2f}–{s['end']:.2f} ({s['duration']} ש׳){' 🔒' if s.get('locked') else ''}</h3>
<p><b>{e(s.get('frame_size', ''))}</b> · {e(s.get('angle', ''))} · {e(s.get('camera_move', ''))}</p>
<p>{e(s.get('action', ''))}</p><p class="small">תאורה: {e(s.get('lighting', ''))} · אודיו: {e(s.get('audio', ''))}</p>
<p class="prompt" dir="ltr">{e((s.get('prompt') or {}).get('main', ''))}</p></div>""")
    cont = "".join(f"<li>{'🔒 ' if k.get('locked') else ''}{e(k['text'])}</li>" for k in doc.get("continuity", []))

    def look_img(it):
        a = next((a for a in doc["assets"] if a["id"] == it.get("selected")), None)
        if not a:
            return ""
        return img_for({"id": "", "start_frame": a["id"], "selected_take": None})
    looks = []
    for kind, title in (("character", "דמויות"), ("location", "לוקיישנים"), ("prop", "אביזרים")):
        its = [i for i in doc.get("lookbook") or [] if i["kind"] == kind]
        if its:
            looks.append(f"<h2>{title}</h2><div class=\"grid\">" + "".join(
                f'<div class="card"><div class="img">{look_img(i) or "<span>אין תמונה</span>"}</div>'
                f'<h3>{e(i["name"])}{" ✓" if i.get("approved") else ""}</h3><p>{e(i.get("description") or "")}</p></div>'
                for i in its) + "</div>")
    return f"""<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8"><title>{e(doc['name'])} — לוח שוטים</title>
<style>body{{font-family:-apple-system,Arial,sans-serif;margin:24px;color:#111}}h1{{margin:0}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}.card{{border:1px solid #ccc;border-radius:8px;padding:8px;break-inside:avoid}}
.img{{aspect-ratio:16/9;background:#eee;display:flex;align-items:center;justify-content:center;overflow:hidden}}.img img{{width:100%;height:100%;object-fit:cover}}
h3{{font-size:14px;margin:6px 0}}p{{margin:3px 0;font-size:12px}}.small{{color:#555}}.prompt{{font-family:Menlo,monospace;font-size:10px;color:#333;text-align:left}}
@media print{{button{{display:none}}}}</style></head><body>
<button onclick="print()">הדפס / שמור כ־PDF</button><h1>{e(doc['name'])}</h1>
<p>{e(b.get('concept', ''))}</p><p>{e(b.get('aspect', ''))} · {e(b.get('resolution', ''))} · {b.get('fps')}fps · {doc.get('planned_duration')} ש׳ · טון: {e(b.get('tone', ''))}</p>
<h2>דגשי המשכיות</h2><ul>{cont}</ul>{''.join(looks)}<h2>שוטים</h2><div class="grid">{''.join(cards)}</div></body></html>"""


def timeline_json(doc: Dict[str, Any]) -> str:
    tl = doc.get("timeline") or {}
    assets = {a["id"]: {"path": a["path"], "type": a["type"], "origin": a.get("origin")} for a in doc["assets"]}
    return json.dumps({"format": "ai-production-studio.timeline/1", "project": doc["name"], "timeline": tl,
                       "assets": assets, "note_he": "מבנה עריכה לקריאה חוזרת באולפן. הנתיבים יחסיים לתיקיית הפרויקט."},
                      ensure_ascii=False, indent=2)


def edl(doc: Dict[str, Any]) -> str:
    tl = doc.get("timeline")
    if not tl:
        raise ValueError("אין ציר זמן")
    return editor.export_edl(tl, doc)


# ---------------------------------------------------------------- Premiere Pro (FCP7 XML "xmeml")

PREMIERE_TRANSITION = {"fade": "Cross Dissolve", "fadeblack": "Dip to Black", "fadewhite": "Dip to White",
                       "smoothleft": "Cross Dissolve", "circleopen": "Cross Dissolve"}


def _x(s: Any) -> str:
    return html.escape(str(s), quote=False)


def _pathurl(p) -> str:
    from urllib.parse import quote
    return "file://localhost" + quote(str(p))


def _rate(fps: int) -> str:
    return f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"


def _param_kf(pid_: str, name: str, keys, lo: float, hi: float) -> str:
    """A filter parameter with keyframes [(frame, value), ...] — Premiere reads these from FCP XML."""
    kfs = "".join(f"<keyframe><when>{int(w)}</when><value>{v:.4f}</value></keyframe>" for w, v in keys)
    return (f"<parameter><parameterid>{pid_}</parameterid><name>{name}</name><valuemin>{lo}</valuemin>"
            f"<valuemax>{hi}</valuemax><value>{keys[0][1]:.4f}</value>{kfs}</parameter>")


def _audio_levels(keys) -> str:
    """Audio Levels as linear gain (1.0 = 0 dB), with keyframes for fades and ducking."""
    return ("<filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid>"
            "<effectcategory>audiolevels</effectcategory><effecttype>audiolevels</effecttype>"
            "<mediatype>audio</mediatype>" + _param_kf("level", "Level", keys, 0, 3.98) + "</effect></filter>")


def premiere_xml(pid: str, doc: Dict[str, Any]) -> str:
    """A sequence Premiere Pro opens with File → Import: clips on V1 with their in/out points,
    dissolves, the song on A1, titles/captions as markers. Media is linked in place (absolute paths)."""
    tl = doc.get("timeline")
    if not tl or not tl.get("video"):
        raise ValueError("אין עדיין ציר זמן. בנה עריכה גסה בטאב ״עריכה״ ואז ייצא.")
    fps = int(round(float(tl.get("fps") or 24)))
    W, H = int(tl["width"]), int(tl["height"])
    F = lambda t: int(round(float(t) * fps))  # noqa: E731
    assets = {a["id"]: a for a in doc["assets"]}
    files_done: Dict[str, bool] = {}

    def file_el(a: Dict[str, Any], is_audio: bool = False) -> str:
        fid = "file-" + a["id"]
        if fid in files_done:
            return f'<file id="{fid}"/>'
        files_done[fid] = True
        m = a.get("meta") or {}
        p = projects.asset_path(pid, a)
        dur = F(m.get("duration") or 0) or F(3600)
        media = ""
        if a["type"] in ("video", "image"):
            media += (f"<video><samplecharacteristics><width>{m.get('width') or W}</width>"
                      f"<height>{m.get('height') or H}</height></samplecharacteristics></video>")
        if is_audio or m.get("has_audio"):
            media += "<audio><channelcount>2</channelcount></audio>"
        return (f'<file id="{fid}"><name>{_x(a["filename"])}</name><pathurl>{_x(_pathurl(p))}</pathurl>'
                f"{_rate(fps)}<duration>{dur}</duration><media>{media}</media></file>")

    v_items: List[str] = []
    speech: List[str] = []  # the clips' own sound (talking to camera), cut exactly like the picture

    def m_has_audio(a: Dict[str, Any]) -> bool:
        return bool((a.get("meta") or {}).get("has_audio"))
    for i, c in enumerate(tl["video"], 1):
        a = assets.get(c["asset_id"])
        if not a:
            continue
        st, en = F(c["start"]), F(c["start"] + c["dur"])
        tin = F(c["in"])
        tout = tin + (en - st)
        tr = c.get("transition_in") or {}
        d = F(tr.get("dur") or 0)
        if tr.get("type") == "dissolve" and d >= 2 and i > 1:
            name = PREMIERE_TRANSITION.get(tr.get("style") or "fade", "Cross Dissolve")
            v_items.append(f"<transitionitem><start>{st - d // 2}</start><end>{st - d // 2 + d}</end>"
                           f"<alignment>center</alignment>{_rate(fps)}<effect><name>{name}</name>"
                           f"<effectid>{name}</effectid><effectcategory>Dissolve</effectcategory>"
                           "<effecttype>transition</effecttype><mediatype>video</mediatype></effect>"
                           "</transitionitem>")
        elif tr.get("type") == "fade_from_black" and d >= 2:
            v_items.append(f"<transitionitem><start>{st}</start><end>{st + d}</end>"
                           f"<alignment>start-black</alignment>{_rate(fps)}<effect><name>Cross Dissolve</name>"
                           "<effectid>Cross Dissolve</effectid><effectcategory>Dissolve</effectcategory>"
                           "<effecttype>transition</effecttype><mediatype>video</mediatype></effect>"
                           "</transitionitem>")
        still = a["type"] == "image"
        speed = float(c.get("speed") or 1.0)
        if abs(speed - 1.0) > 1e-3 and not still:
            tout = tin + int(round((en - st) * speed))
        filters = ""
        if abs(speed - 1.0) > 1e-3 and not still:
            # Premiere: Clip Speed/Duration
            filters += ("<filter><effect><name>Time Remap</name><effectid>timeremap</effectid>"
                        "<effectcategory>motion</effectcategory><effecttype>motion</effecttype>"
                        "<mediatype>video</mediatype><parameter><parameterid>speed</parameterid><name>speed</name>"
                        f"<valuemin>-100000</valuemin><valuemax>100000</valuemax><value>{speed * 100:.2f}</value>"
                        "</parameter><parameter><parameterid>reverse</parameterid><name>reverse</name>"
                        "<value>FALSE</value></parameter></effect></filter>")
        if still:
            # the slow push-in the studio renders on stills (Effect Controls → Motion → Scale, keyframed)
            filters += ("<filter><effect><name>Basic Motion</name><effectid>basic</effectid>"
                        "<effectcategory>motion</effectcategory><effecttype>motion</effecttype>"
                        "<mediatype>video</mediatype>"
                        + _param_kf("scale", "Scale", [(0, 100.0), (en - st, 108.0)], 0, 1000)
                        + "</effect></filter>")
        link = ""
        if c.get("use_audio") and m_has_audio(a):
            link = (f"<link><linkclipref>clipitem-v{i}</linkclipref><mediatype>video</mediatype>"
                    "<trackindex>1</trackindex><clipindex>" + str(len([x for x in v_items if x.startswith("<clipitem")]) + 1)
                    + "</clipindex></link>"
                    f"<link><linkclipref>clipitem-s{i}</linkclipref><mediatype>audio</mediatype>"
                    "<trackindex>1</trackindex><clipindex>" + str(len(speech) + 1) + "</clipindex></link>")
            speech.append(
                f'<clipitem id="clipitem-s{i}"><name>{_x(c["shot_id"] + " · " + a["filename"])}</name>'
                f"<enabled>TRUE</enabled>{_rate(fps)}<start>{st}</start><end>{en}</end><in>{tin}</in>"
                f"<out>{tout}</out>{file_el(a)}<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex>"
                f"</sourcetrack>{link}</clipitem>")
        v_items.append(
            f'<clipitem id="clipitem-v{i}"><name>{_x(c["shot_id"] + " · " + a["filename"])}</name>'
            f"<enabled>TRUE</enabled><duration>{(F(c.get('src_dur') or c['dur']) if not still else F(3600))}</duration>"
            f"{_rate(fps)}<start>{st}</start><end>{en}</end><in>{tin}</in><out>{tout}</out>"
            f"{file_el(a)}{filters}{link}"
            + (f"<comments><mastercomment1>{_x(c.get('reason') or '')}</mastercomment1></comments>")
            + "</clipitem>")

    a_items = []
    speech_ranges = [(F(c["start"]), F(c["start"] + c["dur"])) for c in tl["video"] if c.get("use_audio")]
    if speech_ranges:  # merge touching clips into continuous speech
        merged = [list(speech_ranges[0])]
        for x, y in speech_ranges[1:]:
            if x - merged[-1][1] <= 2:
                merged[-1][1] = y
            else:
                merged.append([x, y])
        speech_ranges = [tuple(r) for r in merged]
    for k, au in enumerate(tl.get("audio") or [], 1):
        if au.get("mute"):
            continue
        a = assets.get(au["asset_id"])
        if not a:
            continue
        st = F(au.get("start") or 0)
        dur = min(F(au["dur"]), F(tl["duration"]) - st) if au.get("role") == "song" else F(au["dur"])
        if dur <= 0:
            continue
        tin = F(au.get("in") or 0)
        vol = float(au.get("volume", 1.0))
        keys = [(0, vol)]
        if au.get("fade_in"):
            keys = [(0, 0.0), (F(au["fade_in"]), vol)]
        if au.get("role") == "song" and speech_ranges:
            # music dips while someone speaks (the studio's own mix does this with a sidechain compressor)
            for s0, s1 in speech_ranges:
                a0, a1 = s0 - st, s1 - st
                if a1 <= 0 or a0 >= dur:
                    continue
                keys += [(max(1, a0 - 3), vol), (max(2, a0), vol * 0.35), (min(dur - 2, a1), vol * 0.35),
                         (min(dur - 1, a1 + 6), vol)]
        if au.get("fade_out"):
            keys += [(max(1, dur - F(au["fade_out"])), vol), (dur, 0.0)]
        keys = sorted({w: v for w, v in keys}.items())
        lvl = _audio_levels(keys) if (len(keys) > 1 or abs(vol - 1.0) > 1e-6) else ""
        a_items.append((au.get("role") or "song",
                        f'<clipitem id="clipitem-a{k}"><name>{_x(a["filename"])}</name><enabled>TRUE</enabled>'
                        f"{_rate(fps)}<start>{st}</start><end>{st + dur}</end><in>{tin}</in><out>{tin + dur}</out>"
                        f"{file_el(a, True)}<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex>"
                        f"</sourcetrack>{lvl}</clipitem>"))

    markers = []
    for t in tl.get("text") or []:
        markers.append(f"<marker><name>{_x(('כותרת: ' if t.get('kind') == 'title' else '') + t['text'])}</name>"
                       f"<comment>{_x(t['text'])}</comment><in>{F(t['start'])}</in><out>{F(t['end'])}</out></marker>")
    for c in tl["video"]:
        markers.append(f"<marker><name>{_x(c['shot_id'])}</name><comment>{_x(c.get('reason') or '')}</comment>"
                       f"<in>{F(c['start'])}</in><out>-1</out></marker>")

    tracks_a = (f"<track>{''.join(speech)}</track>" if speech else "") + "".join(f"<track>{x}</track>" for _, x in a_items)
    total = F(tl["duration"])
    name = (doc.get("name") or "studio") + " — אולפן הפקה"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4">'
            f'<sequence id="sequence-1"><name>{_x(name)}</name><duration>{total}</duration>{_rate(fps)}'
            f"<timecode>{_rate(fps)}<string>00:00:00:00</string><frame>0</frame><displayformat>NDF</displayformat></timecode>"
            "<media><video><format><samplecharacteristics>"
            f"{_rate(fps)}<width>{W}</width><height>{H}</height><pixelaspectratio>square</pixelaspectratio>"
            "</samplecharacteristics></format>"
            f"<track>{''.join(v_items)}</track></video>"
            f"<audio><numOutputChannels>2</numOutputChannels>{tracks_a}</audio></media>"
            f"{''.join(markers)}</sequence></xmeml>\n")


def srt(doc: Dict[str, Any]) -> str:
    tl = doc.get("timeline") or {}

    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    out = []
    for i, t in enumerate(sorted(tl.get("text") or [], key=lambda x: x["start"]), 1):
        out.append(f"{i}\n{ts(t['start'])} --> {ts(t['end'])}\n{t['text']}\n")
    return "\n".join(out)


PREMIERE_README = """איך פותחים את העריכה ב־Adobe Premiere Pro
==========================================

1. פתח את Premiere Pro (פרויקט חדש או קיים).
2. File ← Import (או Cmd+I) ← בחר את sequence.xml שבתיקייה הזאת.
3. ייווצר Sequence בשם הפרויקט: כל השוטים על V1 עם נקודות החיתוך, המעברים (Cross Dissolve / Dip to Black / Dip to White),
   השיר על A1, וסמנים (Markers) לכל שוט ולכל כותרת/כיתוב.
4. הקבצים מקושרים למקום שלהם בתיקיית studio-data — אל תזיז אותם, אחרת Premiere יבקש לקשר מחדש (Link Media).
5. כיתובים: File ← Import ← captions.srt (אם קיים) ← גרור לרצף כ־Captions.

מה עובר:
- חיתוכים ונקודות In/Out, מעברים, שינוי מהירות (Speed/Duration)
- תנועת זום איטית על תמונות סטילס (Motion ← Scale עם קיפריימים)
- בשורט מדבר: הקול של הסרטון עצמו על A1, מקושר לתמונה (Link)
- השיר על ערוץ נפרד, עם עוצמה, דעיכות, וירידה אוטומטית מתחת לדיבור (Audio Levels עם קיפריימים)
- סמנים לכל שוט ולכל כותרת או כיתוב, וכתוביות כקובץ SRT

מה לא עובר דרך XML (מגבלה של הפורמט, לא של האולפן):
- תיקון החשיפה האוטומטי וצבע (Lumetri)
- עיצוב הכתוביות הצרובות: מגיעות כ־SRT, ומעצבים ב־Essential Graphics
- נרמול העוצמה ל־LUFS: ב־Premiere זה Loudness Normalization בייצוא
"""


def premiere_zip(pid: str, doc: Dict[str, Any]) -> bytes:
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("sequence.xml", premiere_xml(pid, doc))
        s = srt(doc)
        if s.strip():
            z.writestr("captions.srt", s)
        z.writestr("קרא_אותי_Premiere.txt", PREMIERE_README)
    return buf.getvalue()
