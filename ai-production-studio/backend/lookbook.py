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

from . import comfy, config, db, jobs, media, mlx_adapter, planner, projects, tools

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


def image_workflows() -> List[Dict[str, Any]]:
    out = []
    for r in db.q("SELECT id, name, data FROM workflows ORDER BY id"):
        wf = db.jload(r["data"], {})
        if _is_image_workflow(wf):
            out.append({"id": r["id"], "name": r["name"], "uses_image": "image" in (wf.get("mapping") or {})})
    return out


def engines() -> List[Dict[str, Any]]:
    """Image engines available now (nothing is started or loaded to find out)."""
    res = []
    m = mlx_adapter.configured()
    cmd = m.get("command") or ""
    if cmd and os.path.isfile(cmd) and os.access(cmd, os.X_OK):
        res.append({"id": "mlx", "label": ENGINE_HE["mlx"], "model": m.get("model") or ""})
    for w in image_workflows():
        res.append({"id": "comfyui", "label": f"ComfyUI · {w['name']}", "workflow_id": w["id"],
                    "uses_image": w["uses_image"]})
    res.append({"id": "demo", "label": ENGINE_HE["demo"]})
    return res


def pick_engine(prod_engine: str = "") -> Optional[Dict[str, Any]]:
    """For automatic runs: a demo production gets demo pictures; otherwise a real image engine or nothing."""
    es = engines()
    if prod_engine == "demo":
        return next(e for e in es if e["id"] == "demo")
    real = [e for e in es if e["id"] != "demo"]
    if prod_engine == "comfyui":
        real.sort(key=lambda e: e["id"] != "comfyui")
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
        elif not it.get("edited") and not it.get("approved"):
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
        he = f"{s.get('action') or ''} · {s.get('frame_size')} · {s.get('angle')} · {s.get('camera_move')}"
        upsert("frame", s["id"], f"{s['id']} — {s.get('title') or s.get('action') or ''}"[:80], he, "", [s["id"]],
               s.get("source") or "template")
    live = {("character", c["id"]) for c in doc.get("characters", [])} | \
           {("location", sc["id"]) for sc in doc.get("scenes", [])} | {("frame", sid) for sid in shot_ids}
    # items made from a plan element that no longer exists go away (pictures stay in the project's assets)
    doc["lookbook"] = [i for i in items if not i.get("ref") or (i["kind"], i["ref"]) in live
                       or i["kind"] == "prop"]
    order = {k: n for n, k in enumerate(KINDS)}
    doc["lookbook"].sort(key=lambda i: (order.get(i["kind"], 9),
                                        shot_ids.index(i["ref"]) if i["kind"] == "frame" and i["ref"] in shot_ids
                                        else 0))
    return doc["lookbook"]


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
    for p in places[1:6]:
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


def prompt_for(doc: Dict[str, Any], it: Dict[str, Any]) -> str:
    style = (doc["brief"].get("style_en") or "").strip()
    tail = (" " + style + ".") if style else ""
    desc = (it.get("prompt_en") or it.get("description") or it.get("name") or "").strip().rstrip(".")
    if it["kind"] == "character":
        return (f"Character design reference: {desc}. Full body, front view, plain neutral background, "
                f"soft even studio light, sharp detail, no text.{tail}")
    if it["kind"] == "location":
        return f"Establishing view of the location: {desc}. No people, wide angle, cinematic light, no text.{tail}"
    if it["kind"] == "prop":
        return f"Prop reference photo: {desc}. Isolated on a plain neutral background, soft light, no text.{tail}"
    shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), None)
    if not shot:
        return desc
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
    prompt = prompt_for(doc, it)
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
        main = mlx_adapter.generate(prompt, out_dir / f"{stem}.png", seed=seed, width=w, height=h, log=ctx.log,
                                    cancel=ctx.cancelled, job_id=job["id"])
        origin = "mlx-still"
        settings["model"] = mlx_adapter.configured().get("model")
    elif engine == "comfyui":
        row = db.q1("SELECT * FROM workflows WHERE id=?", (p.get("workflow_id"),))
        if not row:
            raise tools.ToolError("workflow התמונה של ComfyUI לא נמצא", "not_configured")
        wf = db.jload(row["data"], {})
        if not _is_image_workflow(wf):
            raise tools.ToolError("ה־workflow שנבחר אינו workflow של תמונה", "bad_input")
        mapping = wf.get("mapping") or {}
        values: Dict[str, Any] = {"prompt": prompt, "seed": seed, "width": w, "height": h,
                                  "negative": "text, watermark, logo, deformed, extra limbs, blurry"}
        if "image" in mapping and it["kind"] == "frame":
            # keep the look: the approved picture of the shot's first character goes in as the image reference
            shot = next((s for s in doc.get("shots", []) if s["id"] == it.get("ref")), {})
            for cid in shot.get("character_ids") or []:
                li = _look_of(doc, "character", cid)
                a = li and li.get("approved") and next((x for x in doc["assets"] if x["id"] == li.get("selected")),
                                                       None)
                if a:
                    values["image"] = comfy.upload_image(projects.asset_path(pid, a))
                    settings["image_ref"] = li["id"]
                    break
        settings["workflow"] = row["name"]
        if not job.get("external_id"):
            v = comfy.validate(wf["api"])
            if not v["ok"]:
                raise comfy.ComfyError(f"אימות נכשל: {v}", "missing_node" if v["missing_nodes"] else "missing_model")
            prompt_id = comfy.submit(comfy.apply_mapping(wf["api"], mapping, values), comfy.new_client_id())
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
    else:
        raise tools.ToolError("מנוע תמונה לא מוכר", "not_configured")
    meta = media.probe(main)
    rel = str(main.relative_to(projects.project_dir(pid)))
    thumb_rel = None
    try:
        th = projects.assets_dir(pid, "thumbs") / (main.stem + "_t.jpg")
        media.image_thumb(main, th)
        thumb_rel = str(th.relative_to(projects.project_dir(pid)))
    except Exception:  # noqa: BLE001
        pass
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
                                            "created": db.now()})
        if not li.get("approved"):
            li["selected"] = a["id"]
        li["seed"] = li.get("seed") or seed
        res["asset_id"] = a["id"]
    projects.mutate(pid, mut, f"לוק: {it['name']} ({origin})", "agent:visual")
    return {"asset_id": res.get("asset_id"), "origin": origin}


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

