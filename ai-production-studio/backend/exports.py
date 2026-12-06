"""Document exports: printable storyboard (HTML → PDF via the browser's print),
shot list CSV/JSON, prompts Markdown, timeline JSON and a cuts-only EDL."""
import base64
import csv
import html
import io
import json
from typing import Any, Dict

from . import editor, projects

ORIGIN_HE = {"demo": "דמו סינתטי", "comfyui": "נוצר במודל (ComfyUI)", "mlx-still": "סטיל ממודל MLX",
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
    return f"""<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8"><title>{e(doc['name'])} — לוח שוטים</title>
<style>body{{font-family:-apple-system,Arial,sans-serif;margin:24px;color:#111}}h1{{margin:0}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}.card{{border:1px solid #ccc;border-radius:8px;padding:8px;break-inside:avoid}}
.img{{aspect-ratio:16/9;background:#eee;display:flex;align-items:center;justify-content:center;overflow:hidden}}.img img{{width:100%;height:100%;object-fit:cover}}
h3{{font-size:14px;margin:6px 0}}p{{margin:3px 0;font-size:12px}}.small{{color:#555}}.prompt{{font-family:Menlo,monospace;font-size:10px;color:#333;text-align:left}}
@media print{{button{{display:none}}}}</style></head><body>
<button onclick="print()">הדפס / שמור כ־PDF</button><h1>{e(doc['name'])}</h1>
<p>{e(b.get('concept', ''))}</p><p>{e(b.get('aspect', ''))} · {e(b.get('resolution', ''))} · {b.get('fps')}fps · {doc.get('planned_duration')} ש׳ · טון: {e(b.get('tone', ''))}</p>
<h2>דגשי המשכיות</h2><ul>{cont}</ul><h2>שוטים</h2><div class="grid">{''.join(cards)}</div></body></html>"""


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
