"""Visual pre-production ("לוק ויזואלי"): pictures of the characters, locations, props
and one frame per shot, so the user can see the film before anything is rendered.

Images come only from an image engine the user already connected (MLX stills or a
ComfyUI image workflow). Without one, a DEMO card can be drawn, always labelled
"DEMO — not model output". An approved shot frame becomes the shot's start frame,
which an image-to-video workflow receives as its first frame.
"""
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import loras, comfy, comfylaunch, config, db, jobs, llm, media, mlx_adapter, planner, projects, security, tools

KINDS = ("character", "location", "prop", "frame")
KIND_HE = {"character": "דמות", "location": "לוקיישן", "prop": "אביזר", "frame": "פריים לשוט"}
ENGINE_HE = {"mlx": "MLX (תמונות)", "comfyui": "ComfyUI (workflow תמונה)", "demo": "דמו (מסומן DEMO, לא מודל)"}
VIDEO_NODES = ("video", "animated", "gif", "vhs_")


# ---------------------------------------------------------------- engines

def _is_image_workflow(wf: Dict[str, Any]) -> bool:
    api = wf.get("api") or {}
    mapping = wf.get("mapping") or {}
    if "frames" in mapping or "prompt" not in mapping:
        return False
    classes = [str(n.get("class_type") or "").lower() for n in api.values() if isinstance(n, dict)]
    if any(any(v in c for v in VIDEO_NODES) for c in classes):
        return False
    return any(c in ("saveimage", "previewimage") for c in classes)


def _slots(wf: Dict[str, Any]) -> int:
    return sum(1 for k in comfy.IMAGE_KEYS if k in (wf.get("mapping") or {}))


def image_workflows() -> List[Dict[str, Any]]:
    out = []
    for r in db.q("SELECT id, name, data FROM workflows ORDER BY id"):
        wf = db.jload(r["data"], {})
        if _is_image_workflow(wf):
            out.append({"id": r["id"], "name": r["name"], "uses_image": "image" in (wf.get("mapping") or {}),
                        "slots": _slots(wf), "builtin": wf.get("builtin")})
    return out


def engines() -> List[Dict[str, Any]]:
    """Image engines available now (nothing is started or loaded to find out)."""
    res = []
    m = mlx_adapter.configured()
    cmd = m.get("command") or ""
    if cmd and os.path.isfile(cmd) and os.access(cmd, os.X_OK):
        res.append({"id": "mlx", "label": ENGINE_HE["mlx"], "model": m.get("model") or ""})
    for w in sorted(image_workflows(), key=lambda w: -w["slots"]):
        res.append({"id": "comfyui", "label": f"ComfyUI · {w['name']}" +
                    (f" (עד {w['slots']} תמונות רפרנס)" if w["slots"] else ""), "workflow_id": w["id"],
                    "uses_image": w["uses_image"], "slots": w["slots"], "builtin": w["builtin"]})
    res.append({"id": "demo", "label": ENGINE_HE["demo"]})
    return res


def pick_engine(prod_engine: str = "") -> Optional[Dict[str, Any]]:
    """For automatic runs: a demo production gets demo pictures; otherwise a real image engine or nothing."""
    es = engines()
    if prod_engine == "demo":
        return next(e for e in es if e["id"] == "demo")
    real = [e for e in es if e["id"] != "demo"]
    # an engine that takes reference pictures keeps characters identical: it always comes first
    real.sort(key=lambda e: (-(e.get("slots") or 0), e["id"] != "comfyui" if prod_engine == "comfyui" else 0))
    return real[0] if real else None


# ---------------------------------------------------------------- items

def _new_item(kind: str, name: str, description: str, prompt_en: str, *, ref: Optional[str] = None,
              shots: Optional[List[str]] = None, source: str = "template") -> Dict[str, Any]:
    return {"id": db.new_id("L_"), "kind": kind, "ref": ref, "name": name, "description": description,
            "prompt_en": prompt_en, "shots": shots or [], "images": [], "selected": None, "approved": False,
            "edited": False, "source": source, "seed": None, "created": db.now()}


def _char_text(c: Dict[str, Any]) -> Tuple[str, str]:
    he = ", ".join(x for x in (c.get("look"), c.get("wardrobe")) if x)
    en = c.get("look_en") or ""
    if not en:
        en = (c.get("name_en") or "") + (" (" + ", ".join(c.get("constants_en") or []) + ")"
                                         if c.get("constants_en") else "")
    return he, en.strip() or he


def _outdate(doc: Dict[str, Any], it: Dict[str, Any]) -> None:
    """The plan for this item changed (a new idea, another shot): its pictures show the old one, so they stop
    counting (a beach woman as the start frame of a coffee shot). They stay in the project's assets and in
    old_images; the item is made again. Pictures the user edited or approved are never touched."""
    old = {im["asset_id"] for im in it.get("images") or []}
    it["old_images"] = (it.get("old_images") or []) + (it.get("images") or [])
    it.update({"images": [], "selected": None, "approved": False, "approved_auto": False})
    if it["kind"] == "frame":
        shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), None)
        if shot and not shot.get("locked") and shot.get("start_frame") in old:
            shot["start_frame"] = None
    elif it["kind"] == "character":
        # frames made from this character's old picture are outdated too
        for f in doc.get("lookbook", []):
            if f is not it and f["kind"] == "frame" and not f.get("edited") and \
                    (not f.get("approved") or f.get("approved_auto")) and \
                    any(r.get("asset_id") in old for im in f.get("images") or []
                        for r in (im.get("settings") or {}).get("refs") or []):
                _outdate(doc, f)


def sync(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Builds/refreshes the lookbook from the plan without losing pictures or user edits."""
    items: List[Dict[str, Any]] = doc.setdefault("lookbook", [])
    by_ref = {(i["kind"], i.get("ref")): i for i in items if i.get("ref")}
    shot_ids = [s["id"] for s in doc.get("shots", [])]

    def upsert(kind, ref, name, he, en, shots, source):
        it = by_ref.get((kind, ref))
        if it is None:
            it = _new_item(kind, name, he, en, ref=ref, shots=shots, source=source)
            items.append(it)
            by_ref[(kind, ref)] = it
        elif not it.get("edited") and (not it.get("approved") or it.get("approved_auto")):
            if it.get("images") and (it.get("description"), it.get("prompt_en")) != (he, en):
                _outdate(doc, it)
            it.update({"name": name, "description": he, "prompt_en": en, "source": source})
        it["shots"] = [s for s in shots if s in shot_ids]

    for c in doc.get("characters", []):
        he, en = _char_text(c)
        shots = [s["id"] for s in doc.get("shots", []) if c["id"] in (s.get("character_ids") or [])]
        upsert("character", c["id"], c.get("name") or c["id"], he, en, shots, c.get("source") or "template")
    for sc in doc.get("scenes", []):
        loc = sc.get("location") or ""
        if not loc:
            continue
        he = ", ".join(x for x in (loc, sc.get("time")) if x)
        first = next((s for s in doc.get("shots", []) if s["id"] in (sc.get("shots") or [])), None)
        en = sc.get("location_en") or (first or {}).get("environment_en") or ""
        if not en:
            en = "dark interior space" if sc.get("source") == "template" else he
        upsert("location", sc["id"], loc, he, en, sc.get("shots") or [], sc.get("source") or "template")
    for s in doc.get("shots", []):
        if s.get("reuse_of"):
            continue  # a repeated chorus shot shows its source's take: no picture of its own to make
        he = f"{s.get('action') or ''} · {s.get('frame_size')} · {s.get('angle')} · {s.get('camera_move')}"
        upsert("frame", s["id"], f"{s['id']} — {s.get('title') or s.get('action') or ''}"[:80], he, "", [s["id"]],
               s.get("source") or "template")
    live = {("character", c["id"]) for c in doc.get("characters", [])} | \
           {("location", sc["id"]) for sc in doc.get("scenes", [])} | \
           {("frame", x["id"]) for x in doc.get("shots", []) if not x.get("reuse_of")}
    # items made from a plan element that no longer exists go away (pictures stay in the project's assets)
    doc["lookbook"] = [i for i in items if not i.get("ref") or (i["kind"], i["ref"]) in live
                       or i["kind"] == "prop"]
    order = {k: n for n, k in enumerate(KINDS)}
    doc["lookbook"].sort(key=lambda i: (order.get(i["kind"], 9),
                                        shot_ids.index(i["ref"]) if i["kind"] == "frame" and i["ref"] in shot_ids
                                        else 0))
    return doc["lookbook"]


_STOP = {"with", "from", "into", "over", "under", "near", "their", "there", "this", "that", "light", "lighting",
         "view", "scene", "shot", "wide", "golden", "hour", "warm", "soft", "calm", "small", "large", "time",
         "evening", "morning", "night", "sunset", "sunrise", "cinematic", "background"}
_PLACE_SYN = {"shore": "beach", "shoreline": "beach", "seashore": "beach", "coast": "beach", "seaside": "beach",
              "ocean": "sea", "waves": "sea", "water": "sea", "sand": "beach", "sandy": "beach"}


def _place_words(p: Dict[str, Any]) -> set:
    ws = re.findall(r"[a-z]{4,}", (p.get("description_en") or "").lower())
    return {_PLACE_SYN.get(w, w) for w in ws if w not in _STOP}


def same_place(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    na, nb = (a.get("name") or "").strip(), (b.get("name") or "").strip()
    if na and nb and (na in nb or nb in na):
        return True
    wa, wb = _place_words(a), _place_words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= 0.5


def apply_llm(doc: Dict[str, Any], out: Dict[str, Any]) -> Dict[str, int]:
    """Characters/locations/props from the visual designer agent (already schema-checked)."""
    shots = doc.get("shots", [])

    def ids(nums) -> List[str]:
        res = []
        for n in nums or []:
            m = re.search(r"\d+", str(n))
            if m:
                k = int(m.group(0))
                s = next((x for x in shots if x.get("n") == k), None)
                if s:
                    res.append(s["id"])
        return res or [s["id"] for s in shots]

    has_obj_ref = any(r.get("role") in ("object", "character") for r in doc.get("references", []))
    chars_in = out.get("characters") or []
    if chars_in:
        keep = [c for c in doc.get("characters", []) if c.get("locked") or c.get("source") == "user"
                or (has_obj_ref and c.get("ref_ids"))]
        new = []
        for i, c in enumerate(chars_in[:12]):
            cid = f"c{len(keep) + i + 1}"
            new.append({"id": cid, "kind": c.get("kind") or "person", "name": c.get("name") or cid,
                        "look": c.get("look") or "", "wardrobe": c.get("wardrobe") or "", "props": "",
                        "look_en": c.get("look_en") or "", "name_en": c.get("name_en") or c.get("name") or "",
                        "constants": [], "constants_en": [], "ref_ids": [], "shots": ids(c.get("shots")),
                        "locked": False, "source": "agent:visual"})
        doc["characters"] = keep + new
        for s in shots:
            if s.get("locked"):
                continue
            s["character_ids"] = [c["id"] for c in keep if s["id"] in (c.get("shots") or [s["id"]])] + \
                                 [c["id"] for c in new if s["id"] in c["shots"]]
    places = out.get("locations") or []
    if places and doc.get("scenes"):
        sc = doc["scenes"][0]
        if not sc.get("locked"):
            p = places[0]
            sc.update({"location": p.get("name") or sc.get("location"), "location_en": p.get("description_en") or "",
                       "location_desc": p.get("description") or ""})
    items = doc.setdefault("lookbook", [])
    kept = places[:1]
    for p in places[1:6]:
        # the same place told twice ("beach", "the beach at sunset", "shoreline") is one location card
        if any(same_place(p, q) for q in kept):
            continue
        kept.append(p)
        if not any(i["kind"] == "location" and i["name"] == p.get("name") for i in items):
            items.append(_new_item("location", p.get("name") or "לוקיישן", p.get("description") or "",
                                   p.get("description_en") or "", shots=ids(p.get("shots")), source="agent:visual"))
    for p in (out.get("props") or [])[:20]:
        if not any(i["kind"] == "prop" and i["name"] == p.get("name") for i in items):
            items.append(_new_item("prop", p.get("name") or "אביזר", p.get("description") or "",
                                   p.get("description_en") or "", shots=ids(p.get("shots")), source="agent:visual"))
    sync(doc)
    return {"characters": len(chars_in), "locations": len(places), "props": len(out.get("props") or [])}


# ---------------------------------------------------------------- prompts and sizes

def _r64(x: float) -> int:
    return max(256, int(round(x / 64.0)) * 64)


def size_for(doc: Dict[str, Any], kind: str) -> Tuple[int, int]:
    if kind == "character":
        return 768, 1024
    if kind == "prop":
        return 768, 768
    w, h = planner.wh_for(doc["brief"].get("aspect", "16:9"), None)
    s = 1024 / max(w, h)
    return _r64(w * s), _r64(h * s)


def _look_of(doc: Dict[str, Any], kind: str, ref: str) -> Optional[Dict[str, Any]]:
    return next((i for i in doc.get("lookbook", []) if i["kind"] == kind and i.get("ref") == ref), None)


def _picked(doc: Dict[str, Any], li: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The picture that stands for a card: the approved one, else the current choice."""
    if not li or not li.get("selected"):
        return None
    return next((x for x in doc.get("assets", []) if x["id"] == li["selected"] and x["type"] == "image"), None)


def refs_for(doc: Dict[str, Any], it: Dict[str, Any], slots: int) -> List[Dict[str, Any]]:
    """Reference pictures for one card, in priority order: for a shot frame the characters in it, then its
    location, then its props; for a character the photos the user uploaded of that person/object."""
    if slots <= 0:
        return []
    out: List[Dict[str, Any]] = []
    if it["kind"] == "character":
        ch = next((c for c in doc.get("characters", []) if c["id"] == it.get("ref")), None)
        for rid in (ch or {}).get("ref_ids") or []:
            r = next((x for x in doc.get("references", []) if x["id"] == rid), None)
            a = r and next((x for x in doc.get("assets", []) if x["id"] == r.get("asset_id") and x["type"] == "image"),
                           None)
            if a:
                out.append({"role": "photo", "name": it["name"], "asset": a, "item_id": None, "approved": True})
        return out[:slots]
    if it["kind"] != "frame":
        return []
    shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), None)
    if not shot:
        return []
    for cid in shot.get("character_ids") or []:
        li = _look_of(doc, "character", cid)
        a = _picked(doc, li)
        if a:
            out.append({"role": "character", "name": li["name"], "asset": a, "item_id": li["id"],
                        "approved": bool(li.get("approved")), "ref": cid})
    # one place per frame: the location tied most specifically to this shot (a card with no shots covers all)
    locs = sorted((li for li in doc.get("lookbook", []) if li["kind"] == "location"
                   and shot["id"] in (li.get("shots") or []) and _picked(doc, li)),
                  key=lambda li: (not li.get("approved"), len(li.get("shots") or []), not li.get("ref")))
    for li in locs[:1] + [li for li in doc.get("lookbook", []) if li["kind"] == "prop"
                          and shot["id"] in (li.get("shots") or [])]:
        a = _picked(doc, li)
        if a:
            out.append({"role": li["kind"], "name": li["name"], "asset": a, "item_id": li["id"],
                        "approved": bool(li.get("approved"))})
    return out[:slots]


def _tag(k: int, style: str) -> str:
    return f"<image{k}>" if style == "tag" else f"Picture {k}"


def _look_loras(doc: Dict[str, Any], it: Dict[str, Any], family: str, ctx, settings: Dict[str, Any]):
    text = " ".join(str(it.get(k) or "") for k in ("name", "description", "prompt_en"))
    if it.get("kind") == "frame":
        shot = next((x for x in doc.get("shots", []) if x["id"] == it.get("ref")), {})
        names = [c.get("name", "") for c in doc.get("characters") or [] if c.get("id") in (shot.get("character_ids") or [])]
        text += " " + " ".join(str(shot.get(k) or "") for k in ("title", "action", "action_en")) + " " + " ".join(names)
    ent = loras.for_shot(doc, text, family)
    if ent:
        settings["loras"] = [{"id": e["id"], "name": e["name"], "strength": e["strength"]} for e in ent]
    return ent


def prompt_for(doc: Dict[str, Any], it: Dict[str, Any], refs: Optional[List[Dict[str, Any]]] = None,
               style: str = "picture") -> str:
    refs = refs or []
    style_en = (doc["brief"].get("style_en") or "").strip()
    tail = (" " + style_en + ".") if style_en else ""
    desc = (it.get("prompt_en") or it.get("description") or it.get("name") or "").strip().rstrip(".")
    if it["kind"] == "character":
        if refs:
            t = _tag(1, style)
            return (f"Character reference sheet of the person in {t}: keep exactly the same face, hair, age and body "
                    f"as in {t}. {desc}. Full body, front view, plain neutral background, soft even studio light, "
                    f"sharp detail, photorealistic, no text.{tail}")
        return (f"Character design reference: {desc}. Full body, front view, plain neutral background, "
                f"soft even studio light, sharp detail, no text.{tail}")
    if it["kind"] == "location":
        return f"Establishing view of the location: {desc}. No people, wide angle, cinematic light, no text.{tail}"
    if it["kind"] == "prop":
        return f"Prop reference photo: {desc}. Isolated on a plain neutral background, soft light, no text.{tail}"
    shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), None)
    if not shot:
        return desc
    if refs:
        # identity comes from the pictures: describing the face in words makes the model redraw it, so the
        # characters with a picture are named and pointed at, never re-described
        lines = []
        for k, r in enumerate(refs, 1):
            t = _tag(k, style)
            if r["role"] == "character":
                lines.append(f"{r['name']} is the person in {t}: keep exactly the same face, hair, age, body and "
                             f"clothes as in {t}.")
            elif r["role"] == "location":
                lines.append(f"The place is the location shown in {t}.")
            else:
                lines.append(f"The {r['name']} is exactly the object in {t}.")
        parts = planner.build_prompt(doc, shot)["parts"]
        has_loc = any(r["role"] == "location" for r in refs)
        with_pic = {r.get("ref") for r in refs if r["role"] == "character"}
        others = []
        for cid in shot.get("character_ids") or []:
            li = _look_of(doc, "character", cid)
            if cid not in with_pic and li and li.get("prompt_en"):
                others.append(f"{li['name']}: {li['prompt_en']}")
        scene = [it["prompt_en"]] if it.get("edited") and it.get("prompt_en") else [
            parts.get("action"), None if has_loc else parts.get("environment"), parts.get("composition"),
            parts.get("camera"), parts.get("lighting"), parts.get("color")]
        body = ". ".join(x.strip().rstrip(".") for x in scene + others if x)
        return " ".join(lines) + " Scene: " + body + ". Single cinematic film still, photorealistic, no text." + tail
    base = (it.get("prompt_en") if it.get("edited") and it.get("prompt_en") else
            (shot.get("prompt") or {}).get("main") or planner.build_prompt(doc, shot)["main"])
    extra = []
    for cid in shot.get("character_ids") or []:
        li = _look_of(doc, "character", cid)
        if li and li.get("prompt_en"):
            extra.append(f"{li['name']}: {li['prompt_en']}")
    for li in doc.get("lookbook", []):
        if li["kind"] in ("location", "prop") and shot["id"] in (li.get("shots") or []) and li.get("prompt_en"):
            extra.append(li["prompt_en"])
    return (base.rstrip(".") + ". " + ("; ".join(extra) + ". " if extra else "") +
            "Single film still, storyboard keyframe, no text." + tail)


# ---------------------------------------------------------------- identity check (same person in every shot)

ID_SYS = ("You compare a character reference picture with a film frame. Image 1 is the approved reference of the "
          "character. Image 2 is a new frame. Return ONLY JSON: {\"present\": true|false, \"score\": 0-10, "
          "\"differences_he\": \"...\"}. score = how surely the character in image 2 is the same person as in image 1, "
          "judging face, hair, age, body and clothes: 10 identical, 8 clearly the same, 6 similar but changed, "
          "4 doubtful, 0 a different person or not in the frame. differences_he: a short Hebrew list of the visible "
          "differences (empty if none). Judge only what you see.")


def vision_ready() -> Tuple[bool, str]:
    s = config.load_settings()["llm"]
    if not s.get("enabled") or not s.get("model"):
        return False, "אין מודל מקומי מחובר — הזהות לא נבדקה (אפשר להשוות בעין בטאב)"
    if not s.get("vision"):
        return False, "המודל המחובר לא מקבל תמונות — הזהות לא נבדקה (אפשר להשוות בעין בטאב)"
    return True, ""


def identity_check(pid: str, frame: Path, refs: List[Dict[str, Any]], log) -> Dict[str, Any]:
    chars = [r for r in refs if r["role"] == "character"]
    if not chars:
        return {"checked": False, "why": "אין דמות עם תמונה בשוט"}
    ok, why = vision_ready()
    if not ok:
        return {"checked": False, "why": why}
    per = []
    for r in chars:
        try:
            o = llm.chat_json(ID_SYS, f"Character: {r['name']}. Is the same person in image 2?",
                              images=[projects.asset_path(pid, r["asset"]), frame], actor="agent:qc",
                              model=(config.load_settings()["llm"].get("qc_vision_model") or "").strip() or None)
            sc = max(0, min(10, int(round(float(o.get("score", 0))))))
            per.append({"item_id": r["item_id"], "name": r["name"], "score": sc,
                        "present": bool(o.get("present", sc > 0)),
                        "differences_he": str(o.get("differences_he") or "")[:300]})
            log(f"בדיקת זהות: {r['name']} — {sc}/10" + (f" ({per[-1]['differences_he']})" if per[-1]["differences_he"]
                                                        else ""))
        except Exception as e:  # noqa: BLE001
            return {"checked": False, "why": f"בדיקת הזהות נכשלה: {str(e)[:160]}"}
    return {"checked": True, "per": per, "min": min(p["score"] for p in per)}


def identity_low(doc: Dict[str, Any]) -> List[str]:
    """Frames whose chosen picture scored under the bar (names for a note)."""
    bar = int((config.load_settings().get("look") or {}).get("min_identity", 7))
    out = []
    for it in doc.get("lookbook", []):
        if it["kind"] != "frame":
            continue
        im = next((x for x in it.get("images") or [] if x["asset_id"] == it.get("selected")), None)
        idn = (im or {}).get("identity") or {}
        if idn.get("checked") and idn["min"] < bar:
            out.append(f"{it['name']} ({idn['min']}/10)")
    return out


def compare(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """For each character: its picture and every frame it appears in, with the identity score of that frame."""
    out = []
    for ch in (i for i in doc.get("lookbook", []) if i["kind"] == "character"):
        rows = []
        for fr in (i for i in doc.get("lookbook", []) if i["kind"] == "frame"):
            shot = next((s for s in doc.get("shots", []) if s["id"] == fr.get("ref")), None)
            if not shot or ch.get("ref") not in (shot.get("character_ids") or []):
                continue
            im = next((x for x in fr.get("images") or [] if x["asset_id"] == fr.get("selected")), None)
            idn = (im or {}).get("identity") or {}
            per = next((x for x in idn.get("per") or [] if x.get("item_id") == ch["id"]), None)
            used = any(r.get("item_id") == ch["id"] for r in ((im or {}).get("settings") or {}).get("refs") or [])
            rows.append({"frame_id": fr["id"], "shot_id": shot["id"], "name": fr["name"],
                         "asset_id": (im or {}).get("asset_id"), "approved": bool(fr.get("approved")),
                         "used_ref": used, "score": per["score"] if per else None,
                         "differences_he": per.get("differences_he") if per else "",
                         "why": None if per else (idn.get("why") or ("" if im else "אין עדיין תמונה"))})
        out.append({"item_id": ch["id"], "name": ch["name"], "asset_id": ch.get("selected"),
                    "approved": bool(ch.get("approved")), "frames": rows})
    return out


def _score(im: Dict[str, Any]) -> float:
    idn = im.get("identity") or {}
    return idn["min"] if idn.get("checked") else -1


# ---------------------------------------------------------------- generation job

def _demo_card(dst: Path, it: Dict[str, Any], w: int, h: int) -> Path:
    hue = (hash(it["id"]) & 0xFFFFFF) | 0x303030
    src = f"gradients=s={w}x{h}:c0=0x{hue:06x}:c1=0x101018:x0=0:y0=0:x1={w}:y1={h}:d=1"
    label = f"DEMO {it['kind']} {it.get('ref') or it['id']}"
    vf = "format=rgb24" + media._label_filter(label, max(20, h // 16), "(h-th)/2") + \
        media._label_filter("not model output", max(14, h // 30), "h-th-30")
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", src, "-vf", vf,
                            "-frames:v", "1", str(dst)], timeout=60)
    if rc != 0:
        rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i",
                                f"color=c=0x{hue:06x}:s={w}x{h}", "-vf", "format=rgb24" +
                                media._label_filter(label, max(20, h // 16), "(h-th)/2"),
                                "-frames:v", "1", str(dst)], timeout=60)
    if rc != 0:
        raise tools.ToolError("יצירת תמונת דמו נכשלה: " + err[-300:], "render_failed")
    return dst


@jobs.handler("look_image")
def h_look_image(job, ctx):
    pid = job["project_id"]
    p = job["params"]
    doc = projects.get(pid)
    it = next((i for i in doc.get("lookbook", []) if i["id"] == p["item_id"]), None)
    if not it:
        raise tools.ToolError("הפריט כבר לא קיים בלוק", "bad_input")
    prev = next((im for im in it.get("images") or [] if im.get("job_id") == job["id"]), None)
    if prev:
        ctx.log("התמונה כבר נשמרה לפני שהשרת נעצר — לא מייצר שוב")
        return {"asset_id": prev["asset_id"]}
    engine = p["engine"]
    w, h = size_for(doc, it["kind"])
    wf_row = db.q1("SELECT * FROM workflows WHERE id=?", (p.get("workflow_id"),)) if engine == "comfyui" else None
    wf = db.jload(wf_row["data"], {}) if wf_row else {}
    refs = refs_for(doc, it, _slots(wf)) if wf else []
    style = wf.get("ref_style") or "picture"
    prompt = prompt_for(doc, it, refs, style)
    from . import enhance
    why = enhance.adult_prompt_problem(doc, prompt)
    if why:
        raise tools.ToolError(why, "bad_input")
    seed = p.get("seed") or it.get("seed") or comfy.random_seed()
    out_dir = projects.assets_dir(pid, "look")
    stem = f"{it['kind']}_{(it.get('ref') or it['id'])}_{db.new_id('')[-6:]}"
    settings: Dict[str, Any] = {"engine": engine, "width": w, "height": h, "seed": seed}
    ctx.log(f"{KIND_HE[it['kind']]} «{it['name']}» · {ENGINE_HE.get(engine, engine)} · {w}x{h}")
    ctx.log("פרומפט: " + prompt[:600])
    if engine == "demo":
        main = _demo_card(out_dir / f"{stem}_DEMO.png", it, w, h)
        origin = "demo"
    elif engine == "mlx":
        lent = _look_loras(doc, it, mlx_adapter.family(), ctx, settings)
        prompt = loras.add_triggers(prompt, lent)
        main = mlx_adapter.generate(prompt, out_dir / f"{stem}.png", seed=seed, width=w, height=h, log=ctx.log,
                                    cancel=ctx.cancelled, job_id=job["id"], loras=lent)
        origin = "mlx-still"
        settings["model"] = mlx_adapter.configured().get("model")
    elif engine == "comfyui":
        row = wf_row
        if not row:
            raise tools.ToolError("workflow התמונה של ComfyUI לא נמצא", "not_configured")
        if not _is_image_workflow(wf):
            raise tools.ToolError("ה־workflow שנבחר אינו workflow של תמונה", "bad_input")
        mapping = wf.get("mapping") or {}
        lent = _look_loras(doc, it, loras.comfy_family(wf.get("api") or {}), ctx, settings)
        prompt = loras.add_triggers(prompt, lent)
        values: Dict[str, Any] = {"prompt": prompt, "seed": seed, "width": w, "height": h,
                                  "negative": "text, watermark, logo, deformed, extra limbs, blurry" +
                                              (", " + enhance.ADULT_NEGATIVE if enhance.adult_on(doc) else "")}
        if it["kind"] == "frame":
            shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), {})
            pictured = {r.get("ref") for r in refs if r["role"] == "character"}
            missing = [(_look_of(doc, "character", c) or {}).get("name") or c for c in shot.get("character_ids") or []
                       if c not in pictured]
            if missing:
                ctx.log("אזהרה: אין עדיין תמונה ל" + ", ".join(missing) +
                        " — הדמות תצויר לפי תיאור בלבד ועלולה להיראות אחרת בשוטים שונים")
                settings["refs_missing"] = missing
        settings["refs"] = []
        comfylaunch.ensure(ctx.log, ctx.cancelled)
        if not job.get("external_id"):
            for k, r in zip(comfy.IMAGE_KEYS, refs):
                values[k] = comfy.upload_image(projects.asset_path(pid, r["asset"]))
                settings["refs"].append({"role": r["role"], "name": r["name"], "asset_id": r["asset"]["id"],
                                         "item_id": r["item_id"], "approved": r["approved"]})
                ctx.log(f"תמונת רפרנס {k}: {r['name']} ({KIND_HE.get(r['role'], 'תמונה שהעלית')})"
                        + ("" if r["approved"] else " — עוד לא אושרה"))
        settings["workflow"] = row["name"]
        if not job.get("external_id"):
            ready = comfy.apply_mapping(wf["api"], mapping, values, prune_unset=True)
            v = comfy.validate(ready)
            if v["ok"] and lent:
                ready = loras.comfy_apply(ready, lent, ctx.log)
            if not v["ok"]:
                raise comfy.ComfyError(f"אימות נכשל: {v}", "missing_node" if v["missing_nodes"] else "missing_model")
            prompt_id = comfy.submit(ready, comfy.new_client_id())
            ctx.set_partial({"refs": settings["refs"]})
            ctx.set_external(prompt_id)
        else:
            prompt_id = job["external_id"]
        hist = comfy.wait(prompt_id, ctx.log, ctx.cancelled, config.load_settings()["comfyui"]["timeout_s"])
        outs = [o for o in comfy.outputs_of(hist) if o["filename"].lower().endswith((".png", ".jpg", ".jpeg",
                                                                                     ".webp"))]
        if not outs:
            raise comfy.ComfyError("ה־workflow הסתיים בלי תמונה", "render_failed")
        main = comfy.download(outs[0], out_dir)
        origin = "comfyui"
        if job.get("external_id") and not settings["refs"]:
            r0 = job.get("result")
            settings["refs"] = ((db.jload(r0, {}) if isinstance(r0, str) else r0) or {}).get("refs") or []
    else:
        raise tools.ToolError("מנוע תמונה לא מוכר", "not_configured")
    if origin != "demo":
        blank = media.image_blank(main)
        if blank:
            hint = comfy.launch_warnings() if engine == "comfyui" else []
            ctx.log("התמונה נפסלה: " + blank)
            raise tools.ToolError(blank + " — זה כשל ברינדור, לא תוצאה. " +
                                  (hint[0] if hint else "בדוק את הגדרות המודל ב־ComfyUI/MLX ונסה שוב."), "bad_output")
    meta = media.probe(main)
    rel = str(main.relative_to(projects.project_dir(pid)))
    thumb_rel = None
    try:
        th = projects.assets_dir(pid, "thumbs") / (main.stem + "_t.jpg")
        media.image_thumb(main, th)
        thumb_rel = str(th.relative_to(projects.project_dir(pid)))
    except Exception:  # noqa: BLE001
        pass
    identity: Dict[str, Any] = {"checked": False, "why": "אין דמות עם תמונה בשוט"}
    if it["kind"] == "frame" and origin != "demo" and any(r["role"] == "character" for r in settings.get("refs") or []):
        ok, why = vision_ready()
        # checked later, all frames together: loading the vision model next to the image model fills the memory
        identity = {"checked": False, "pending": True, "why": "בדיקת הזהות תרוץ אחרי כל הפריימים"} if ok else \
            {"checked": False, "why": why}
    res: Dict[str, Any] = {}

    def mut(d):
        a = projects.add_asset(d, rel, "image", main.name, origin, meta,
                               label=("DEMO — לא פלט של מודל" if origin == "demo" else f"לוק: {it['name']}"))
        if thumb_rel:
            a["thumb"] = thumb_rel
        li = next((i for i in d.get("lookbook", []) if i["id"] == it["id"]), None)
        if li is None:
            return
        li.setdefault("images", []).append({"asset_id": a["id"], "origin": origin, "engine": engine, "seed": seed,
                                            "prompt": prompt, "settings": settings, "job_id": job["id"],
                                            "identity": identity, "attempt": int(p.get("attempt") or 1),
                                            "created": db.now()})
        if not li.get("approved"):
            # the best-matching version stands for the card (identity score, then the newest)
            if identity.get("checked"):
                best = max(li["images"], key=lambda im: (_score(im), im["created"]))
                li["selected"] = best["asset_id"]
            else:
                li["selected"] = a["id"]
        li["seed"] = li.get("seed") or seed
        res["asset_id"] = a["id"]
    projects.mutate(pid, mut, f"לוק: {it['name']} ({origin})", "agent:visual")
    out = {"asset_id": res.get("asset_id"), "origin": origin, "refs": settings.get("refs") or [],
           "identity": identity}
    if identity.get("pending"):
        out["identity_job"] = _identity_job(pid)
    return out


def _identity_job(pid: str) -> str:
    """One identity-check job per batch: it waits behind the queued frames (lower priority, also heavy)."""
    for j in jobs.list_jobs(pid):
        if j["type"] == "look_identity" and j["status"] == "queued":
            return j["id"]
    return jobs.enqueue(pid, "look_identity", "בדיקת זהות לפריימים (אחרי שכולם נוצרו)", {}, heavy=True, priority=6)


@jobs.handler("look_identity")
def h_look_identity(job, ctx):
    pid = job["project_id"]
    if any(j["type"] == "look_image" and j["status"] in ("queued", "running", "held") for j in jobs.list_jobs(pid)):
        nxt = jobs.enqueue(pid, "look_identity", "בדיקת זהות לפריימים (אחרי שכולם נוצרו)", {}, heavy=True, priority=6)
        ctx.log("עוד יש פריימים בתור — הבדיקה תרוץ אחריהם")
        return {"deferred_to": nxt}
    doc = projects.get(pid)
    todo = [(it, im) for it in doc.get("lookbook", []) if it["kind"] == "frame"
            for im in it.get("images") or [] if (im.get("identity") or {}).get("pending")]
    if not todo:
        return {"checked": 0}
    ok, why = vision_ready()
    if ok:
        comfy.free_memory(ctx.log)  # the image model out of memory before the vision model comes in
    lk = config.load_settings().get("look") or {}
    bar, max_att = int(lk.get("min_identity", 7)), int(lk.get("max_attempts", 3))
    results: Dict[str, Dict[str, Any]] = {}
    for it, im in todo:
        a = next((x for x in doc["assets"] if x["id"] == im["asset_id"]), None)
        refs = [dict(r, asset=next((x for x in doc["assets"] if x["id"] == r["asset_id"]), None))
                for r in (im.get("settings") or {}).get("refs") or [] if r["role"] == "character"]
        if not a:
            continue
        ctx.log(f"פריים «{it['name']}»:")
        results[im["asset_id"]] = identity_check(pid, projects.asset_path(pid, a), [r for r in refs if r["asset"]],
                                                 ctx.log) if ok else {"checked": False, "why": why}
    retries: List[str] = []

    def mut(d):
        for li in d.get("lookbook", []):
            if li["kind"] != "frame":
                continue
            hit = False
            for im in li.get("images") or []:
                if im["asset_id"] in results:
                    im["identity"] = results[im["asset_id"]]
                    hit = True
            if hit and not li.get("approved"):
                best = max(li["images"], key=lambda x: (_score(x), x["created"]))
                li["selected"] = best["asset_id"]
    projects.mutate(pid, mut, "לוק: בדיקת זהות", "agent:qc")
    doc = projects.get(pid)
    for it, im in todo:
        idn = results.get(im["asset_id"]) or {}
        cur = next((x for x in doc["lookbook"] if x["id"] == it["id"]), None)
        if not idn.get("checked") or not cur or cur.get("approved"):
            continue
        tries = max(int(x.get("attempt") or 1) for x in cur.get("images") or [im])
        best = max(_score(x) for x in cur.get("images") or [im])
        if best >= bar or tries >= max_att:
            continue
        src = next((j for j in jobs.list_jobs(pid) if j["id"] == im.get("job_id")), None)
        params = dict((src or {}).get("params") or {"item_id": it["id"], "engine": im.get("engine")})
        weak = ", ".join(f"{x['name']} {x['score']}/10" for x in idn["per"] if x["score"] < bar)
        retries.append(jobs.enqueue(pid, "look_image", f"לוק: {it['name']} — ניסיון {tries + 1} (זהות)"[:120],
                                    {**params, "seed": comfy.random_seed(), "attempt": tries + 1}, heavy=True,
                                    priority=4))
        ctx.log(f"«{it['name']}»: הדמות לא זהה מספיק ({weak}) — מייצר שוב (ניסיון {tries + 1}), "
                "והגרסה הכי דומה תיבחר")
        security.audit("agent:qc", "look.identity_retry", it["id"], {"min": idn["min"], "attempt": tries + 1})
    return {"checked": sum(1 for v in results.values() if v.get("checked")), "retries": retries}


def enqueue_missing(pid: str, engine: Dict[str, Any], *, item_ids: Optional[List[str]] = None,
                    again: bool = False) -> List[str]:
    """One job per item without a picture (or per chosen item). Characters/locations/props first, then frames,
    so a frame can use the character's approved picture."""
    doc = projects.get(pid)
    busy = {j["params"].get("item_id") for j in jobs.list_jobs(pid)
            if j["type"] == "look_image" and j["status"] in ("queued", "running", "held", "blocked")}
    out = []
    for it in doc.get("lookbook", []):
        if item_ids is not None and it["id"] not in item_ids:
            continue
        if it["id"] in busy or (it.get("images") and not again):
            continue
        params = {"item_id": it["id"], "engine": engine["id"]}
        if engine.get("workflow_id"):
            params["workflow_id"] = engine["workflow_id"]
        if again:
            params["seed"] = comfy.random_seed()
        out.append(jobs.enqueue(pid, "look_image", f"לוק: {KIND_HE[it['kind']]} {it['name']}"[:120], params,
                                heavy=engine["id"] != "demo", priority=4 if it["kind"] == "frame" else 3))
    return out


def approve(doc: Dict[str, Any], item_id: str, asset_id: Optional[str], approved: bool, auto: bool = False) -> str:
    it = next((i for i in doc.get("lookbook", []) if i["id"] == item_id), None)
    if not it:
        raise projects.NotFound(item_id)
    if asset_id:
        if not any(im["asset_id"] == asset_id for im in it.get("images") or []):
            raise ValueError("התמונה לא שייכת לפריט הזה")
        it["selected"] = asset_id
    it["approved"] = bool(approved and it.get("selected"))
    it["approved_auto"] = bool(auto and it["approved"])
    note = ""
    if it["kind"] == "frame":
        shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), None)
        if shot and not shot.get("locked"):
            if it["approved"]:
                shot["start_frame"] = it["selected"]
                note = f"הפריים נקבע כתמונת הפתיחה של {shot['id']}"
            elif shot.get("start_frame") in {im["asset_id"] for im in it.get("images") or []}:
                shot["start_frame"] = None
                note = f"תמונת הפתיחה של {shot['id']} הוסרה"
    return note


def summary(doc: Dict[str, Any]) -> Dict[str, Any]:
    items = doc.get("lookbook") or []
    by = {k: [i for i in items if i["kind"] == k] for k in KINDS}
    return {k: {"total": len(v), "with_image": sum(1 for i in v if i.get("images")),
                "approved": sum(1 for i in v if i.get("approved"))} for k, v in by.items()}

