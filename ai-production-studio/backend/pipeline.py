"""Job handlers and the end-to-end production flow ("הפק סרט מוגמר").

brief/song → creative plan → shot list → raw material (takes) → QC → edit →
review/approval as needed → mix, render and file verification → delivery.

``advance(pid)`` is idempotent: it inspects the saved state and does the
next needed step, so the flow continues after a restart without repeating
finished work.
"""
import ast
import math
import os
import re
import shutil
import tempfile
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import (approvals, comfy, comfylaunch, config, db, editor, h3_adapter, jobs, lookbook, ltx_adapter, media, mlx_adapter, planner, projects,
               security, tools)

ENGINES = {
    "demo": {"label": "נכסי דמו (וידאו סינתטי מסומן DEMO)", "kind": "video", "proves_he":
             "מוכיח תכנון, עריכה, מיקס וייצוא — לא מוכיח יצירת וידאו במודל"},
    "footage": {"label": "חומר וידאו שהעליתי", "kind": "video", "proves_he": "סרט ערוך מחומר אמיתי שהעלית"},
    "comfyui": {"label": "ComfyUI (workflow וידאו ממופה ומאומת)", "kind": "video", "proves_he": "וידאו שנוצר במודל"},
    "ltx": {"label": "LTX-2.3 (MLX מקומי, וידאו עם סאונד)", "kind": "video", "proves_he":
            "וידאו עם סאונד שנוצר במודל LTX-2.3 מקומית"},
    "h3": {"label": "MiniMax H3 (MLX-Serve מקומי, וידאו עם סאונד)", "kind": "video", "proves_he":
           "וידאו עם סאונד שנוצר במודל MiniMax H3 מקומית"},
    "mlx": {"label": "MLX תמונות → אנימטיק מסטילס", "kind": "stills", "proves_he":
            "סטילס שנוצרו במודל + תנועה פשוטה — אנימטיק, לא וידאו של מודל"},
}


def _shot(doc, sid):
    return next(s for s in doc["shots"] if s["id"] == sid)


def _spec(doc, shot) -> Dict[str, Any]:
    w, h = planner.wh_for(doc["brief"].get("aspect", "16:9"), doc["brief"].get("resolution"))
    return {"duration": shot["duration"], "width": w, "height": h, "fps": int(doc["brief"].get("fps") or 24)}



def _shot_loras(doc: Dict[str, Any], shot: Dict[str, Any], family: str, ctx, settings: Dict[str, Any]):
    """The LoRAs chosen for the production plus those this shot's words call, for this engine's model."""
    from . import loras
    names = [c.get("name", "") for c in doc.get("characters") or [] if c.get("id") in (shot.get("character_ids") or [])]
    text = " ".join(str(shot.get(k) or "") for k in ("title", "action", "action_en", "notes")) + " " + " ".join(names)
    ent = loras.for_shot(doc, text, family, extra_ids=shot.get("lora_ids"))
    skipped = loras.skipped_for(doc, family)
    if skipped:
        ctx.log("LoRA שלא מתאים למנוע הזה ולכן לא בשימוש: " + ", ".join(skipped))
    if ent:
        settings["loras"] = [{"id": e["id"], "name": e["name"], "strength": e["strength"]} for e in ent]
    return ent

def _video_plan(vid: Dict[str, Any], take_dur: float, w: int, h: int) -> Dict[str, Any]:
    """Size a take for a model with its own limits (e.g. Wan 2.2: 16 fps, 4n+1 frames, up to 81, ~480p).
    Same aspect as the delivery, at most max_pixels, sides a multiple of 16. A shot longer than the model can make
    is played a little slower (fps down to min_fps) so the take still covers the shot; the edit conforms the fps."""
    scale = min(1.0, math.sqrt(vid["max_pixels"] / float(w * h)))
    W, H = max(16, int(round(w * scale / 16)) * 16), max(16, int(round(h * scale / 16)) * 16)
    fps0, step, mx = float(vid["native_fps"]), int(vid.get("frame_step") or 1), int(vid["max_frames"])
    need = take_dur * fps0
    n = int(math.ceil(need))
    n = ((n - 1 + step - 1) // step) * step + 1 if step > 1 else n
    n = max(step + 1, min(n, mx))
    fps = fps0 if n + 1e-6 >= need else max(float(vid.get("min_fps") or fps0), math.floor(n / take_dur * 100) / 100)
    return {"width": W, "height": H, "frames": n, "fps": fps, "seconds": round(n / fps, 2),
            "short": n / fps + 0.05 < take_dur, "slowed": fps < fps0}


def _motion_asset(doc: Dict[str, Any], shot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The video the user chose for the shot's movement (the first video in its source material)."""
    for aid in shot.get("source_assets") or []:
        a = next((x for x in doc["assets"] if x["id"] == aid), None)
        if a and a["type"] == "video":
            return a
    return None


def _motion_clip(pid: str, asset: Dict[str, Any], shot: Dict[str, Any], values: Dict[str, Any], out: Path,
                 job_id: str) -> Path:
    """The part of the motion video the take follows, at the take's frame rate, size and frame count (the last
    frame held if the video is shorter), so the movement keeps its real speed. Sound is dropped."""
    w, h, n, fps = int(values["width"]), int(values["height"]), int(values["frames"]), float(values["fps"])
    rc, so, se = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-ss", f"{float(shot.get('source_in') or 0):.3f}",
                            "-i", str(projects.asset_path(pid, asset)), "-an", "-vf",
                            f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
                            f"tpad=stop_mode=clone:stop={n}", "-frames:v", str(n), "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-crf", "16", str(out)], job_id=job_id, timeout=300, actor="comfy")
    if rc != 0 or not out.exists():
        raise tools.ToolError("הכנת סרטון התנועה נכשלה: " + (se or so)[-300:], "bad_input")
    return out


# ---------------------------------------------------------------- render a take

RENDER_ACTIVE = ("queued", "running", "held", "blocked")


def active_render(pid: str, sid: str) -> Optional[Dict[str, Any]]:
    """A plain render of this shot that is already waiting or running (A/B pairs and test takes don't count)."""
    rows = db.q("SELECT id, status, params FROM jobs WHERE project_id=? AND type='render_take' AND status IN "
                f"({','.join('?' * len(RENDER_ACTIVE))}) ORDER BY ord", (pid, *RENDER_ACTIVE))
    for r in rows:
        prm = db.jload(r["params"], {}) or {}
        if prm.get("shot_id") == sid and not prm.get("ab") and not prm.get("test"):
            return {"id": r["id"], "status": r["status"], "params": prm}
    return None


def rendering_shots(pid: str) -> Dict[str, Dict[str, Any]]:
    """Every shot with a render waiting or running: what its card shows, read from the queue (so a refresh,
    a restart of the studio or a second window all see the same thing)."""
    rows = db.q("SELECT id, status, params FROM jobs WHERE project_id=? AND type='render_take' AND status IN "
                f"({','.join('?' * len(RENDER_ACTIVE))}) ORDER BY ord", (pid, *RENDER_ACTIVE))
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        sid = (db.jload(r["params"], {}) or {}).get("shot_id")
        if not sid:
            continue
        cur = out.setdefault(sid, {"status": r["status"], "job_id": r["id"], "count": 0})
        cur["count"] += 1
        if r["status"] == "running":
            cur.update(status="running", job_id=r["id"])
    return out


@jobs.handler("render_take")
def h_render_take(job, ctx):
    pid = job["project_id"]
    p = job["params"]
    if job["result"].get("take_id"):
        ctx.log("הטייק כבר נוצר בעבר — לא מריץ שוב")
        return {}
    doc = projects.get(pid)
    # the server may have stopped after the take was saved but before this job was marked done: don't render twice
    prev = next((t for t in doc.get("takes") or [] if t.get("job_id") == job["id"]), None)
    if prev:
        ctx.log("הטייק כבר נשמר לפני שהשרת נעצר — לא מריץ שוב")
        qc = next((j["id"] for j in jobs.list_jobs(pid) if j["type"] == "qc_take"
                   and j["params"].get("take_id") == prev["id"]), None)
        if not qc:
            qc = jobs.enqueue(pid, "qc_take", f"בקרת איכות {prev['shot_id']}",
                              {"take_id": prev["id"], "shot_id": prev["shot_id"]}, heavy=False, priority=3,
                              batch_id=job.get("batch_id"))
        a = next((x for x in doc["assets"] if x["id"] == prev.get("asset_id")), {})
        return {"take_id": prev["id"], "qc_job": qc, "file": a.get("path"), "origin": prev.get("origin")}
    shot = _shot(doc, p["shot_id"])
    engine = p["engine"]
    if not p.get("retake"):
        from . import photo_video
        if photo_video.wants_angle_frame(doc, shot, engine):
            # one photo -> video: the second shot's new camera angle, made once before its first render
            photo_video.angle_frame(pid, shot["id"], ctx)
            doc = projects.get(pid)
            shot = _shot(doc, p["shot_id"])
    spec = _spec(doc, shot)
    # extra footage at both ends for trimming; quick mode keeps little (each frame costs render time)
    handles = 0.4 if ((doc.get("production") or {}).get("options") or {}).get("quick") else 1.0
    take_dur = round(shot["duration"] + handles, 3)
    prompt = (shot.get("prompt") or {}).get("main") or planner.build_prompt(doc, shot)["main"]
    if (shot.get("blockout") or {}).get("scene"):   # the camera the user directed in the grey sketch
        from . import blockout
        cam = blockout.camera_words(blockout.scene_of(doc, shot))
        if cam not in prompt:
            prompt = prompt.rstrip() + f" Camera: {cam}."
    from . import enhance
    why = enhance.adult_prompt_problem(doc, prompt)
    if why:
        raise tools.ToolError(why, "bad_input")
    takes_dir = projects.assets_dir(pid, "takes")
    tid = db.new_id("t_")
    settings: Dict[str, Any] = {"engine": engine, "duration": take_dur, "width": spec["width"],
                                "height": spec["height"], "fps": spec["fps"]}
    seed = p.get("seed")
    origin = engine
    workflow_id = None
    files: List[Path] = []
    if p.get("fail_times") and job["attempts"] <= int(p["fail_times"]):
        ctx.log("כשל מדומה לבדיקה (פרמטר בדיקה fail_times)")
        time.sleep(0.3)
        raise tools.ToolError("כשל מדומה באמצע עבודה (בדיקה)", "render_failed")
    if p.get("retake"):
        # only a stretch of an earlier take is drawn again (ltx-2-mlx retake); the rest of it stays as it was
        rt = p["retake"]
        src_t = next((t for t in doc["takes"] if t["id"] == rt["take_id"]), None)
        src_a = next((a for a in doc["assets"] if src_t and a["id"] == src_t.get("asset_id")), None)
        if not src_a:
            raise tools.ToolError("הטייק שאותו מתקנים לא נמצא", "bad_input")
        out = takes_dir / f"{shot['id']}_{tid}.mp4"
        seed = seed if seed is not None else int(time.time()) % 2_000_000_000
        ltx_adapter.retake(src_t.get("prompt_text") or prompt, projects.asset_path(pid, src_a), out,
                           start=float(rt["start"]), end=float(rt["end"]), seed=seed, log=ctx.log,
                           cancel=ctx.cancelled, job_id=job["id"],
                           progress=lambda d: ctx.set_partial({"live": {**d, "at": time.time()}}))
        prompt = src_t.get("prompt_text") or prompt
        files = [out]
        origin = "ltx"
        settings.update({"seed": seed, "model": "LTX-2.3 retake", "retake_of": src_t["id"],
                         "retake_start": float(rt["start"]), "retake_end": float(rt["end"]),
                         "duration": (src_a.get("meta") or {}).get("duration") or take_dur})
    elif engine == "demo":
        hue = (hash(shot["id"]) & 0xFFFFFF) | 0x202020
        out = takes_dir / f"{shot['id']}_{tid}_DEMO.mp4"
        media.demo_clip(out, f"{shot['id']} take", take_dur, spec["width"], spec["height"], spec["fps"], hue,
                        log=ctx.log, cancel=ctx.cancelled)
        files = [out]
        origin = "demo"
    elif engine == "comfyui":
        wf_row = db.q1("SELECT * FROM workflows WHERE id=?", (p.get("workflow_id") or doc.get("workflow_id"),))
        if not wf_row:
            raise tools.ToolError("לא נבחר workflow של ComfyUI לפרויקט", "not_configured")
        wf = db.jload(wf_row["data"], {})
        workflow_id = wf_row["id"]
        mapping = wf.get("mapping") or {}
        seed = seed if seed is not None else comfy.random_seed()
        from . import loras as _lo
        lora_ent = _shot_loras(doc, shot, _lo.comfy_family(wf.get("api") or {}), ctx, settings)
        prompt = _lo.add_triggers(prompt, lora_ent)
        values: Dict[str, Any] = {"prompt": prompt, "seed": seed, "width": spec["width"], "height": spec["height"],
                                  "negative": (shot.get("prompt") or {}).get("negative")}
        if enhance.adult_on(doc) and "negative" in mapping:
            values["negative"] = ", ".join(x for x in (values["negative"], enhance.ADULT_NEGATIVE) if x)
        vid = wf.get("video") or {}
        if vid:
            plan = _video_plan(vid, take_dur, spec["width"], spec["height"])
            values.update({"width": plan["width"], "height": plan["height"], "frames": plan["frames"], "fps": plan["fps"]})
            settings.update({"width": plan["width"], "height": plan["height"], "fps": plan["fps"],
                             "frames": plan["frames"], "native_size": True})
            ctx.log(f"גודל הטייק לפי המנוע: {plan['width']}x{plan['height']}, {plan['frames']} פריימים ב־{plan['fps']}fps "
                    f"({plan['seconds']} ש׳) — יוגדל לגודל היעד בעריכה")
            if plan["slowed"]:
                ctx.log("השוט ארוך ממה שהמנוע מייצר בבת אחת — הטייק ינוגן מעט לאט יותר כדי לכסות אותו. "
                        "לתנועה טבעית עדיף לפצל לשוטים של עד 5 שניות.")
            if plan["short"]:
                ctx.log("אזהרה: השוט ארוך מדי למנוע הזה גם בקצב איטי — הטייק יהיה קצר מהשוט.")
        elif "frames" in mapping:
            values["frames"] = int(math.ceil(take_dur * spec["fps"]))
        sf = next((a for a in doc["assets"] if a["id"] == shot.get("start_frame") and a["type"] == "image"), None)
        comfylaunch.ensure(ctx.log, ctx.cancelled)
        if vid.get("needs_image") and not sf and not shot.get("ref_ids"):
            raise tools.ToolError("המנוע הזה הופך תמונה לווידאו: צור ואשר קודם פריים לשוט בלשונית ״לוק ויזואלי״",
                                  "bad_input")
        if vid.get("free_memory_first") and not job.get("external_id"):
            comfy.free_memory(ctx.log)
        if "image" in mapping and sf:
            values["image"] = comfy.upload_image(projects.asset_path(pid, sf))
            settings["start_frame_used"] = sf["id"]
        elif "image" in mapping and shot.get("ref_ids"):
            ref = next((r for r in doc.get("references", []) if r["id"] == shot["ref_ids"][0]), None)
            asset = next((a for a in doc["assets"] if ref and a["id"] == ref["asset_id"]), None)
            if asset and asset["type"] == "image":
                values["image"] = comfy.upload_image(projects.asset_path(pid, asset))
                settings["image_ref_used"] = ref["id"]
                settings["image_ref_asset"] = asset["id"]
        if "motion_video" in mapping:
            mv = _motion_asset(doc, shot)
            if not mv:
                raise tools.ToolError("המנוע הזה מזיז את הדמות לפי סרטון: בלוח השוטים בחר לשוט ״סרטון תנועה״ "
                                      "(וידאו של אדם זז שהעלית לפרויקט)", "bad_input")
            settings["motion_video_used"] = mv["id"]
            if not job.get("external_id"):
                with tempfile.TemporaryDirectory(prefix="motion-") as td:
                    clip = _motion_clip(pid, mv, shot, values, Path(td) / f"studio_motion_{job['id']}.mp4", job["id"])
                    values["motion_video"] = comfy.upload_image(clip)
                ctx.log(f"סרטון תנועה: {mv['filename']} מ־{float(shot.get('source_in') or 0):.2f} ש׳, "
                        f"{values['frames']} פריימים ב־{values['fps']}fps")
        settings.update({"seed": seed, "workflow": wf_row["name"], "model_files": comfy.model_files(wf.get("api") or {}),
                         "negative": values.get("negative") or ""})
        if not job.get("external_id"):
            v = comfy.validate(wf["api"])
            if not v["ok"]:
                kind = "missing_node" if v["missing_nodes"] else "missing_model"
                raise comfy.ComfyError(f"אימות נכשל: {v}", kind)
            wf_ready = comfy.apply_mapping(wf["api"], mapping, values)
            if lora_ent:
                before = wf_ready
                wf_ready = _lo.comfy_apply(wf_ready, lora_ent, ctx.log)
                if wf_ready is not before:
                    ctx.log("LoRA: " + ", ".join(f"{e['name']} ({e['strength']})" for e in lora_ent))
            prompt_id = comfy.submit(wf_ready, comfy.new_client_id())
            ctx.set_external(prompt_id)
            ctx.log(f"נשלח ל־ComfyUI: prompt_id={prompt_id}")
        else:
            prompt_id = job["external_id"]
            ctx.log(f"מתחבר מחדש לעבודה קיימת ב־ComfyUI: {prompt_id} (לא נשלחה שוב)")
        try:
            h = comfy.wait(prompt_id, ctx.log, ctx.cancelled,
                           max(config.load_settings()["comfyui"]["timeout_s"], int(vid.get("timeout_s") or 0)))
        except comfy.ComfyError as e:
            if e.kind in ("render_failed", "lost"):
                # the next attempt must send the work again: re-attaching to a prompt that failed, ran out of time
                # or vanished in a ComfyUI restart would only fail again. Our own prompt is stopped first, so a
                # slow one still running is not left beside the new one.
                comfy.interrupt(prompt_id)
                ctx.clear_external()
                if e.kind == "lost":
                    ctx.log(str(e))
                    raise comfy.ComfyError(str(e), "render_failed") from e
            raise
        outs = comfy.outputs_of(h)
        if not outs:
            raise comfy.ComfyError("הרנדר הסתיים בלי קובצי פלט", "render_failed")
        for o in outs:
            files.append(comfy.download(o, takes_dir))
        if vid.get("free_memory_first"):
            comfy.free_memory(ctx.log)  # the video model out of memory before checks and the next shot
        origin = "comfyui"
    elif engine == "ltx":
        seed = seed if seed is not None else comfy.random_seed()
        image = None
        # the frame approved in the visual look (same characters in every shot) comes first, then a reference
        sf = next((a for a in doc["assets"] if a["id"] == shot.get("start_frame") and a["type"] == "image"), None)
        if sf:
            image = projects.asset_path(pid, sf)
            settings["start_frame_used"] = sf["id"]
            ctx.log("תמונת פתיחה: הפריים המאושר מ״לוק ויזואלי״")
        elif shot.get("ref_ids"):
            ref = next((r for r in doc.get("references", []) if r["id"] == shot["ref_ids"][0]), None)
            asset = next((a for a in doc["assets"] if ref and a["id"] == ref["asset_id"]), None)
            if asset and asset["type"] == "image":
                image = projects.asset_path(pid, asset)
                settings["image_ref_used"] = ref["id"]
                settings["image_ref_asset"] = asset["id"]
        out = takes_dir / f"{shot['id']}_{tid}.mp4"
        from . import blockout
        guide = blockout.guide_for(pid, doc, shot)
        if guide is not None and ltx_adapter.guide_status()["ok"]:
            settings["guide_used"] = True   # camera and movement from the approved grey sketch
        from . import loras as _lo
        lora_ent = _shot_loras(doc, shot, "ltx", ctx, settings)
        prompt = _lo.add_triggers(prompt, lora_ent)
        ltx_adapter.generate(prompt, out, seed=seed, width=spec["width"], height=spec["height"], duration=take_dur,
                             fps=spec["fps"], image=image, log=ctx.log, cancel=ctx.cancelled, job_id=job["id"],
                             guide=guide, loras=lora_ent,
                             progress=lambda d: ctx.set_partial({"live": {**d, "at": time.time()}}))
        files = [out]
        origin = "ltx"
        settings.update({"seed": seed, "model": "LTX-2.3 (" + (ltx_adapter.configured().get("mode") or "distilled") + ")"})
    elif engine == "h3":
        seed = seed if seed is not None else comfy.random_seed()
        image = None
        sf = next((a for a in doc["assets"] if a["id"] == shot.get("start_frame") and a["type"] == "image"), None)
        if sf:
            image = projects.asset_path(pid, sf)
            settings["start_frame_used"] = sf["id"]
            ctx.log("תמונת פתיחה: הפריים המאושר מ״לוק ויזואלי״")
        elif shot.get("ref_ids"):
            ref = next((r for r in doc.get("references", []) if r["id"] == shot["ref_ids"][0]), None)
            asset = next((a for a in doc["assets"] if ref and a["id"] == ref["asset_id"]), None)
            if asset and asset["type"] == "image":
                image = projects.asset_path(pid, asset)
                settings["image_ref_used"] = ref["id"]
                settings["image_ref_asset"] = asset["id"]
        refs = []
        if not sf and h3_adapter.ref_model():
            # the reference pack keeps the same faces from up to 4 approved pictures, instead of the first one
            # becoming the opening frame
            for rid in shot.get("ref_ids") or []:
                ref = next((r for r in doc.get("references", []) if r["id"] == rid), None)
                asset = next((a for a in doc["assets"] if ref and a["id"] == ref["asset_id"]), None)
                if asset and asset["type"] == "image":
                    refs.append((ref["id"], projects.asset_path(pid, asset), ref.get("role") or ""))
            refs = refs[:h3_adapter.MAX_REFS]
            if refs:
                image = None
                settings.pop("image_ref_used", None)
                settings.pop("image_ref_asset", None)
                settings["refs_used"] = [r[0] for r in refs]
        out = takes_dir / f"{shot['id']}_{tid}.mp4"
        from . import loras as _lo
        lora_ent = _shot_loras(doc, shot, "h3", ctx, settings)
        prompt = _lo.add_triggers(prompt, lora_ent)
        h3_adapter.generate(prompt, out, seed=seed, width=spec["width"], height=spec["height"], duration=take_dur,
                            image=image, log=ctx.log, cancel=ctx.cancelled, job_id=job["id"], loras=lora_ent,
                            refs=[r[1] for r in refs] or None, ref_roles=[r[2] for r in refs], report=settings)
        files = [out]
        origin = "h3"
        settings.update({"seed": seed, "model": "MiniMax H3" + (" ref2va" if refs else "") + (" Turbo" if h3_adapter.turbo_ready()
                                                                and h3_adapter.configured().get("turbo", True) else "")})
    elif engine == "mlx":
        out = projects.assets_dir(pid, "stills") / f"{shot['id']}_{tid}.png"
        from . import loras as _lo
        lora_ent = _shot_loras(doc, shot, mlx_adapter.family(), ctx, settings)
        prompt = _lo.add_triggers(prompt, lora_ent)
        mlx_adapter.generate(prompt, out, seed=seed, width=spec["width"], height=spec["height"], log=ctx.log,
                             cancel=ctx.cancelled, job_id=job["id"], loras=lora_ent)
        files = [out]
        origin = "mlx-still"
        settings["model"] = mlx_adapter.configured().get("model")
    elif engine == "footage":
        return _footage_take(pid, shot, tid, ctx)
    else:
        raise tools.ToolError("מנוע לא מוכר", "not_configured")
    main = files[0]
    kind = "image" if main.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else "video"
    meta = media.probe(main)
    root = projects.project_dir(pid)
    rel_path = str(main.relative_to(root))

    def mut(d):
        a = projects.add_asset(d, rel_path, kind, main.name, origin, meta,
                               label=("DEMO — לא פלט של מודל" if origin == "demo" else ""))
        t = {"id": tid, "shot_id": shot["id"], "asset_id": a["id"], "origin": origin,
             "prompt_text": prompt, "prompt_version": (shot.get("prompt") or {}).get("version"),
             "model": settings.get("model") or (settings.get("workflow") or engine), "workflow_id": workflow_id,
             "settings": settings, "seed": seed, "created": db.now(), "job_id": job["id"], "qc": None,
             "test": bool(p.get("test"))}
        d["takes"].append(t)
        s = _shot(d, shot["id"])
        s.setdefault("takes", []).append(tid)
        if s.get("status") in ("planned", "queued", "rendering", None, "failed"):
            s["status"] = "take_ready"
    projects.mutate(pid, mut, f"טייק חדש {shot['id']} ({origin})", "agent:video_operator")
    ctx.set_partial({"take_id": tid})
    qc = jobs.enqueue(pid, "qc_take", f"בקרת איכות {shot['id']}", {"take_id": tid, "shot_id": shot["id"]},
                      heavy=False, priority=3, batch_id=job.get("batch_id"))
    return {"take_id": tid, "qc_job": qc, "file": rel_path, "origin": origin}


def _footage_take(pid, shot, tid, ctx):
    doc = projects.get(pid)
    vids = [a for a in doc["assets"] if a["type"] == "video" and a.get("origin") == "upload"]
    assigned = [aid for aid in (shot.get("source_assets") or []) if any(v["id"] == aid for v in vids)]
    if not vids:
        raise tools.ToolError("לא הועלה חומר וידאו לפרויקט", "bad_input")
    if assigned:
        asset = next(v for v in vids if v["id"] == assigned[0])
        src_in = float(shot.get("source_in") or 0)
    else:
        # spread shots across the uploaded material in order
        idx = shot["n"] - 1
        asset = vids[idx % len(vids)]
        same = [s for s in doc["shots"] if (s["n"] - 1) % len(vids) == idx % len(vids)]
        k = [s["id"] for s in same].index(shot["id"])
        dur = (asset.get("meta") or {}).get("duration") or 0
        src_in = round(max(0.0, min(dur - shot["duration"] - 0.5, k * (dur / max(1, len(same))))), 3)
    ctx.log(f"שוט {shot['id']}: חומר מקור {asset['filename']} החל מ־{src_in:.2f} ש׳")

    def mut(d):
        t = {"id": tid, "shot_id": shot["id"], "asset_id": asset["id"], "origin": "upload", "src_in": src_in,
             "prompt_text": None, "model": None, "settings": {"engine": "footage"}, "seed": None,
             "created": db.now(), "qc": None}
        d["takes"].append(t)
        s = _shot(d, shot["id"])
        s.setdefault("takes", []).append(tid)
        s["status"] = "take_ready"
    projects.mutate(pid, mut, f"טייק מחומר שהועלה {shot['id']}", "agent:video_operator")
    qc = jobs.enqueue(pid, "qc_take", f"בקרת איכות {shot['id']}", {"take_id": tid, "shot_id": shot["id"]},
                      priority=3)
    return {"take_id": tid, "qc_job": qc, "origin": "upload"}


# ---------------------------------------------------------------- QC

QC_VISION_TIMEOUT = 240


PHOTO_QC_SYS = ("You check a short generated video made from one photo. Image 1 is the uploaded photo of the "
                "person. Images 2-4 are frames of the video at 20%, 50% and 80%. Return ONLY JSON: "
                "{\"action_ok\": true|false, \"artifacts\": [string], \"notes\": string, "
                "\"same_person_score\": 0-10, \"differences_he\": string}. action_ok: the frames show the "
                "planned action. artifacts: visible defects (warped hands, melting face, garbled text, flicker). "
                "same_person_score: how surely the person in the video is the person in image 1 (face, hair, age, "
                "clothes): 10 identical, 8 clearly the same, 6 similar but changed, 4 doubtful, 0 someone else. "
                "differences_he: a short Hebrew list of the visible differences. Judge only what you see.")


def _photo_vision_check(pid, take, path, src, shot, tech, ctx, llm_s):
    """Visual check + likeness to the uploaded photo in one call of the local vision model."""
    from . import llm
    frames = []
    try:
        for k, frac in enumerate((0.2, 0.5, 0.8)):
            fp = projects.assets_dir(pid, "analysis") / f"qc_{take['id']}_{k}.jpg"
            media.frame_at(path, (tech["meta"]["duration"] or 1) * frac, fp, 512)
            frames.append(fp)
        ans = llm.chat_json(PHOTO_QC_SYS, f"Planned action: {shot.get('action_en')}; {shot.get('camera_move')}.",
                            images=[projects.asset_path(pid, src), *frames], actor="qc",
                            timeout=QC_VISION_TIMEOUT, effort="low",
                            model=(llm_s.get("qc_vision_model") or "").strip() or None)
    except Exception as e:  # noqa: BLE001
        slow = "timed out" in str(e).lower() or "timeout" in str(e).lower()
        note = (f"הבדיקה החזותית ארכה יותר מ־{QC_VISION_TIMEOUT // 60} דקות ולכן דולגה — כדאי להציץ בטייק בעצמך"
                if slow else f"בדיקה חזותית נכשלה ולכן לא בוצעה: {e}")
        ctx.log(note)
        return "not_performed", note, {"checked": False, "why": note[:200]}
    qc_part = {k: ans.get(k) for k in ("action_ok", "artifacts", "notes")}
    vis_status = "pass" if ans.get("action_ok") and not ans.get("artifacts") else "needs_review"
    try:
        sc = max(0, min(10, int(round(float(ans.get("same_person_score"))))))
    except (TypeError, ValueError):
        sc = None
    diff = str(ans.get("differences_he") or "")[:300]
    identity = ({"checked": True, "min": sc, "combined": True,
                 "per": [{"item_id": src["id"], "name": "the person in the photo", "score": sc,
                          "present": sc > 0, "differences_he": diff}]}
                if sc is not None else {"checked": False, "why": "המודל החזותי לא החזיר ציון דמיון"})
    if sc is not None:
        ctx.log(f"בדיקה משולבת: דמיון לתמונה {sc}/10" + (f" ({diff})" if diff else ""))
    return vis_status, f"מודל חזותי (3 פריימים + התמונה, בדיקה אחת): {qc_part}", identity


PHOTO_MIN_LIKENESS = 6    # one photo -> video: below this (0-10) the take is drawn again (settings photo_video)
PHOTO_MAX_TRIES = 2       # one photo -> video: the first try and at most one more (settings photo_video)


def _photo_gate() -> Dict[str, Any]:
    """The one-photo quality gates from the settings, with the shipped defaults."""
    pv = config.load_settings().get("photo_video") or {}
    try:
        bar = max(0, min(10, int(pv.get("min_likeness", PHOTO_MIN_LIKENESS))))
        tries = max(1, min(5, int(pv.get("max_tries", PHOTO_MAX_TRIES))))
    except (TypeError, ValueError):
        bar, tries = PHOTO_MIN_LIKENESS, PHOTO_MAX_TRIES
    return {"min_likeness": bar, "max_tries": tries, "retry": bool(pv.get("retry_low_likeness", True))}


def _vis_short(note: str) -> str:
    """The vision check's answer in a few words (its artifacts and notes), not the raw JSON."""
    m = re.search(r"\{.*\}", note or "", re.S)
    if not m:
        return (note or "")[:160]
    try:
        ans = ast.literal_eval(m.group(0))
    except Exception:  # noqa: BLE001
        return (note or "")[:160]
    if not isinstance(ans, dict):
        return str(ans)[:160]
    bits = [str(x) for x in ans.get("artifacts") or []] + ([str(ans["notes"])] if ans.get("notes") else [])
    if ans.get("action_ok") is False and not bits:
        bits.append("הפעולה לא כמו שתוכנן")
    if ans.get("character_match") is False and not bits:
        bits.append("הדמות לא נראית אותו דבר בכל הפריימים")
    return "; ".join(bits)[:200] or "בודק האיכות לא אישר את הטייק במלואו, בלי פירוט"


@jobs.handler("qc_take")
def h_qc(job, ctx):
    pid = job["project_id"]
    p = job["params"]
    doc = projects.get(pid)
    take = next(t for t in doc["takes"] if t["id"] == p["take_id"])
    shot = _shot(doc, take["shot_id"])
    asset = next(a for a in doc["assets"] if a["id"] == take["asset_id"])
    path = projects.asset_path(pid, asset)
    spec = _spec(doc, shot)
    if asset["type"] == "image":
        meta = media.probe(path)
        tech = {"status": "pass", "checks": [{"name": "נפתח", "status": "pass", "detail": "תמונה תקינה"},
                                             {"name": "יחס מסך", "status": "pass" if abs(
                                                 meta["width"] / meta["height"] - spec["width"] / spec["height"]) < 0.03
                                              else "warn", "detail": f"{meta['width']}x{meta['height']}"}],
                "meta": meta}
        luma = None
    else:
        src_in = float(take.get("src_in") or 0)
        spec_q = dict(spec)
        ts = take.get("settings") or {}
        if ts.get("native_size"):  # a model with its own size and fps: check against what it was asked for
            spec_q.update({k: ts[k] for k in ("width", "height", "fps") if ts.get(k)})
        if take.get("origin") == "upload":
            spec_q.pop("width", None)
            spec_q.pop("height", None)
            spec_q.pop("fps", None)
            spec_q["duration"] = src_in + shot["duration"]
            spec_q["range"] = (src_in, src_in + shot["duration"])
        tech = media.technical_qc(path, spec_q, log=ctx.log)
        st = media.luma_stats(path, src_in, min(shot["duration"], (tech.get("meta") or {}).get("duration") or 1))
        luma = st.get("yavg")
    vis_status = "not_performed"
    vis_note = "לא בוצעה בדיקה חזותית — אין מודל חזותי מחובר. נדרש מבט אנושי בעריכה הגסה."
    llm_s = config.load_settings()["llm"]
    identity = None
    photo_src = None
    if shot.get("source") == "photo" and asset["type"] == "video" and take.get("origin") != "demo":
        photo_src = next((a for a in doc["assets"] if a["id"] == (doc.get("photo_video") or {}).get("asset_id")), None)
    if take.get("origin") == "demo":
        vis_note = "טייק דמו (סינתטי בכוונה): אין בדיקה חזותית מול הרעיון."
    elif photo_src and llm_s.get("enabled") and llm_s.get("vision"):
        # one photo -> video: the visual check and the likeness to the photo in ONE look of the vision model
        # (measured on the Mac: a check took 83 s on average, and the two used to be separate calls)
        vis_status, vis_note, identity = _photo_vision_check(pid, take, path, photo_src, shot, tech, ctx, llm_s)
    elif llm_s.get("enabled") and llm_s.get("vision") and asset["type"] == "video":
        try:
            from . import llm
            frames = []
            for k, frac in enumerate((0.2, 0.5, 0.8)):
                fp = projects.assets_dir(pid, "analysis") / f"qc_{take['id']}_{k}.jpg"
                media.frame_at(path, (tech["meta"]["duration"] or 1) * frac, fp, 512)
                frames.append(fp)
            idea = doc["brief"].get("concept_en") or doc["brief"].get("concept") or ""
            ans = llm.chat_json("You are a strict video QC reviewer. Answer JSON {action_ok:bool, "
                                "character_match:bool, artifacts:[string], notes:string}.",
                                f"Clip idea: {idea}. Shot spec: {shot.get('action_en')}; {shot.get('frame_size')}; "
                                f"{shot.get('camera_move')}. Frames at 20/50/80%.", images=frames, actor="qc",
                                # a look at 3 frames: no long thinking, and never more than a few minutes
                                # (seen on the Mac: 22 minutes right after a heavy render)
                                timeout=QC_VISION_TIMEOUT, effort="low",
                                # the small vision model is enough here and is far faster than the main model
                                model=(llm_s.get("qc_vision_model") or "").strip() or None)
            vis_status = "pass" if ans.get("action_ok") and ans.get("character_match") and not ans.get(
                "artifacts") else "needs_review"
            vis_note = f"מודל חזותי (3 פריימים מדוגמים): {ans}"
        except Exception as e:  # noqa: BLE001
            slow = "timed out" in str(e).lower() or "timeout" in str(e).lower()
            vis_status, vis_note = "not_performed", (
                f"הבדיקה החזותית ארכה יותר מ־{QC_VISION_TIMEOUT // 60} דקות ולכן דולגה — כדאי להציץ בטייק בעצמך"
                if slow else f"בדיקה חזותית נכשלה ולכן לא בוצעה: {e}")
            ctx.log(vis_note)
    if photo_src and identity is None and asset["type"] == "video":
        # one photo -> video without the combined look: how much the person looks like the uploaded photo
        from . import lookbook
        src = next((a for a in doc["assets"] if a["id"] == (doc.get("photo_video") or {}).get("asset_id")), None)
        if src:
            fp = projects.assets_dir(pid, "analysis") / f"id_{take['id']}.jpg"
            try:
                media.frame_at(path, (tech["meta"]["duration"] or 1) * 0.5, fp, 768)
                identity = lookbook.identity_check(pid, fp, [{"role": "character", "name": "the person in the photo",
                                                              "asset": src, "item_id": src["id"]}], ctx.log)
            except Exception as e:  # noqa: BLE001
                identity = {"checked": False, "why": f"בדיקת הדמיון נכשלה: {str(e)[:160]}"}
    flag = None
    if tech["status"] == "fail":
        verdict = "rejected"
    elif shot.get("source") == "photo" and take.get("origin") != "demo":
        # one photo -> video: only a broken file or a person who does not look like the photo is drawn again.
        # A small remark of the vision check keeps the take and is shown at the end, with "redo only this shot".
        gate = _photo_gate()
        low = bool(identity and identity.get("checked") and identity.get("min") is not None
                   and float(identity["min"]) < gate["min_likeness"])
        # retry_low_likeness off: a weak likeness is only flagged at the end (redo / keep), never drawn again
        verdict = "needs_review" if low and gate["retry"] else "pass"
        if low:
            flag = {"kind": "likeness", "note": f"הדמיון לתמונה נמוך ({identity['min']}/10)"}
        elif tech["status"] == "warn" or vis_status == "needs_review":
            flag = {"kind": "minor", "note": "; ".join(_doubt_list({"qc": {"technical": tech, "visual": {
                "status": vis_status, "note": _vis_short(vis_note)}}})[:3])}
    elif tech["status"] == "warn" or vis_status == "needs_review":
        verdict = "needs_review"
    else:
        verdict = "pass"
    qc = {"technical": tech, "visual": {"status": vis_status, "note": vis_note}, "verdict": verdict,
          "checked": db.now(),
          **({"identity": identity} if identity else {}),
          **({"flag": flag} if flag else {}),
          "verdict_he": {"pass": "עבר", "needs_review": "דורש בדיקה אנושית", "rejected": "נפסל"}[verdict]}
    if take.get("origin") == "demo":
        qc["note_he"] = "טייק דמו: הבדיקה הטכנית אמיתית, אך התוכן סינתטי ואינו מייצג מודל."

    def mut(d):
        t = next(x for x in d["takes"] if x["id"] == take["id"])
        t["qc"] = qc
        t["luma"] = luma
        s = _shot(d, take["shot_id"])
        if verdict == "pass" and not s.get("selected_take") and not s.get("locked"):
            s["selected_take"] = take["id"]
            s["selection_reason"] = "הטייק הראשון שעבר את הבדיקות הנדרשות (טכנית" + (
                "+חזותית" if vis_status == "pass" else "; חזותית לא בוצעה") + ")"
            s["status"] = "take_selected"
        elif verdict == "rejected":
            s["status"] = "take_rejected"
        elif verdict == "needs_review" and not s.get("selected_take"):
            s["status"] = "needs_review"
    projects.mutate(pid, mut, f"בקרת איכות {take['shot_id']}: {qc['verdict_he']}", "agent:qc")
    ctx.log(f"תוצאה: {qc['verdict_he']}")
    return {"verdict": verdict}


# ---------------------------------------------------------------- analysis jobs

@jobs.handler("analyze_audio")
def h_analyze_audio(job, ctx):
    pid = job["project_id"]
    doc = projects.get(pid)
    asset = next(a for a in doc["assets"] if a["id"] == job["params"]["asset_id"])
    res = media.analyze_audio(projects.asset_path(pid, asset), log=ctx.log)

    def mut(d):
        m = d.get("music") or {}
        m.update({"asset_id": asset["id"], "analysis": res, "lyrics": m.get("lyrics", ""),
                  "map": m.get("map") or [], "kind": job["params"].get("kind", "song")})
        d["music"] = m
    projects.mutate(pid, mut, "ניתוח אודיו", "agent:sound_editor")
    return {"bpm": res["tempo"]["bpm_median"], "sections": len(res["sections"])}


@jobs.handler("analyze_video")
def h_analyze_video(job, ctx):
    pid = job["project_id"]
    doc = projects.get(pid)
    asset = next(a for a in doc["assets"] if a["id"] == job["params"]["asset_id"])
    src = projects.asset_path(pid, asset)
    meta = media.probe(src)
    dur = meta.get("duration") or 0
    adir = projects.assets_dir(pid, "analysis")
    ctx.log("FFprobe: " + f"{meta.get('width')}x{meta.get('height')} {meta.get('fps')}fps {dur}s")
    cuts = media.scene_cuts(src, float(job["params"].get("threshold", 0.3)), log=ctx.log, cancel=ctx.cancelled)
    sheet = media.contact_sheet(src, adir / f"sheet_{asset['id']}.jpg", dur)
    bounds = [0.0] + [c for c in cuts if 0.2 < c < dur - 0.2] + [dur]
    shots = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        mid = (a + b) / 2
        th = media.frame_at(src, mid, adir / f"v_{asset['id']}_{i + 1:03d}.jpg", 320)
        st = media.luma_stats(src, a, min(b - a, 6))
        obs, interp, rec = [], [], []
        if st["yavg"] is not None:
            obs.append(f"בהירות ממוצעת YAVG={st['yavg']:.0f}, רוויה={st['sat']:.0f}")
            if st["yavg"] < 45:
                interp.append("השוט כהה מאוד")
                rec.append("לבדוק חשיפה או להוסיף אור מילוי; לוודא שהחושך מכוון")
            elif st["yavg"] > 200:
                interp.append("השוט בהיר מאוד, אולי שרוף")
                rec.append("לבדוק אזורים שרופים בשמיים/חלונות")
        if st["ydif"] is not None:
            obs.append(f"שינוי ממוצע בין פריימים YDIF={st['ydif']:.1f}")
            if st["ydif"] < 0.8:
                interp.append("כמעט ללא תנועה")
                rec.append("אם השוט ארוך — לשקול קיצור או תנועת מצלמה עדינה")
            elif st["ydif"] > 18:
                interp.append("תנועה חזקה/מהירה")
                rec.append("לבדוק ריצוד או טשטוש תנועה")
        if b - a > 8:
            obs.append(f"משך {b - a:.1f} ש׳")
            rec.append("שוט ארוך — לבדוק קצב")
        shots.append({"n": i + 1, "start": round(a, 2), "end": round(b, 2), "thumb": tools.rel(th),
                      "stats": st, "observations": obs, "interpretation": interp, "recommendations": rec})
    audio = {"present": bool(meta.get("has_audio"))}
    if meta.get("has_audio"):
        try:
            res = media.analyze_audio(src, log=ctx.log)
            audio.update({"silences": res["silences"], "peak_dbfs": res["peak_dbfs"],
                          "bpm_estimate": res["tempo"]["bpm_median"]})
        except Exception as e:  # noqa: BLE001
            audio["error"] = str(e)
    vision = None
    llm_s = config.load_settings()["llm"]
    if llm_s.get("enabled") and llm_s.get("vision"):
        try:
            from . import llm
            sel = [projects.project_dir(pid).parent.parent / s["thumb"] for s in shots[:6]]
            sel = [config.DATA_DIR / s["thumb"] for s in shots[:6]]
            vision = llm.chat([{"role": "user", "content": "Describe what happens in each of these frames, "
                                                           "one line each, in Hebrew."}], images=sel,
                              actor="video_analyst")
        except Exception as e:  # noqa: BLE001
            vision = f"לא בוצע: {e}"
    report = {"asset_id": asset["id"], "meta": meta, "cuts": cuts, "shots": shots, "sheet": tools.rel(sheet),
              "audio": audio, "vision": vision,
              "what_was_analyzed_he": (
                  "FFprobe: מטא־דאטה מלא. זיהוי מעברים: ציון שינוי סצנה על כל הפריימים המפוענחים (משוער, סף "
                  f"{job['params'].get('threshold', 0.3)}). סטטיסטיקת בהירות/תנועה: 4 פריימים לשנייה עד 6 ש׳ לשוט. "
                  "תמונה ממוזערת: פריים אחד מאמצע כל שוט. " +
                  ("אודיו: פוענח לניתוח אנרגיה ושקטים בלבד — לא תומלל ולא נשמע דיאלוג. " if meta.get("has_audio")
                   else "אין ערוץ אודיו. ") +
                  ("מודל חזותי קיבל עד 6 תמונות ממוזערות." if vision and not str(vision).startswith("לא בוצע")
                   else "לא נעשה שימוש במודל חזותי — אין הבנה של תוכן הפריים, רק מדדים.")),
              "created": db.now()}

    def mut(d):
        d.setdefault("analyses", [])
        d["analyses"] = [x for x in d["analyses"] if x.get("asset_id") != asset["id"]] + [report]
    projects.mutate(pid, mut, f"ניתוח וידאו {asset['filename']}", "agent:video_analyst")
    return {"shots": len(shots)}


# ---------------------------------------------------------------- animatic / film

@jobs.handler("animatic")
def h_animatic(job, ctx):
    pid = job["project_id"]
    doc = projects.get(pid)
    brief = doc["brief"]
    w, h = planner.wh_for(brief.get("aspect", "16:9"), brief.get("resolution"))
    fps = int(brief.get("fps") or 24)
    clips = []
    for s in sorted(doc["shots"], key=lambda x: x["start"]):
        asset = None
        sel = next((t for t in doc["takes"] if t["id"] == s.get("selected_take")), None)
        if sel and job["params"].get("use_clips"):
            asset = next((a for a in doc["assets"] if a["id"] == sel["asset_id"]), None)
        if not asset:
            img_id = s.get("start_frame") or next((t["asset_id"] for t in doc["takes"]
                                                   if t["shot_id"] == s["id"] and t["origin"] == "mlx-still"), None)
            if not img_id and s.get("ref_ids"):
                ref = next((r for r in doc["references"] if r["id"] == s["ref_ids"][0]), None)
                img_id = ref["asset_id"] if ref else None
            asset = next((a for a in doc["assets"] if a["id"] == img_id and a["type"] == "image"), None)
        if not asset:
            raise tools.ToolError(f"לשוט {s['id']} אין תמונת סטוריבורד או רפרנס", "bad_input")
        is_still = asset["type"] == "image"
        clips.append({"id": "v_" + s["id"], "shot_id": s["id"], "asset_id": asset["id"],
                      "origin": "still" if is_still else (sel or {}).get("origin"), "start": s["start"],
                      "dur": s["duration"], "in": 0.0 if is_still else 0.3, "speed": 1.0,
                      "src_dur": s["duration"] + 2, "still": is_still,
                      "transition_in": {"type": "cut", "dur": 0, "reason": "אנימטיק"}, "exposure": 0})
    audio = []
    aid = job["params"].get("audio_asset_id") or (doc.get("music") or {}).get("asset_id")
    if aid:
        a = next((x for x in doc["assets"] if x["id"] == aid), None)
        if a:
            audio.append({"id": "a1", "asset_id": aid, "role": "song", "start": 0, "in": 0,
                          "dur": sum(c["dur"] for c in clips), "volume": 1.0})
    tl = {"fps": fps, "width": w, "height": h, "aspect": brief.get("aspect"), "video": clips, "audio": audio,
          "duration": round(sum(c["dur"] for c in clips), 3), "end_fade": 0.5, "issues": []}
    out = projects.assets_dir(pid, "exports") / f"animatic-v{doc['_version']}.mp4"
    label = "ANIMATIC - STILLS" if all(c["still"] for c in clips) else "ANIMATIC - MIXED"
    if any(c.get("origin") == "demo" for c in clips):
        label += " - DEMO"
    editor.render(pid, doc, tl, out, preview=False, label=label, log=ctx.log, cancel=ctx.cancelled,
                  job_id=job["id"])
    meta = media.probe(out)

    def mut(d):
        d.setdefault("exports", []).append({"id": db.new_id("e_"), "kind": "animatic", "path": tools.rel(out),
                                            "label_he": "אנימטיק מסטילס" if "STILLS" in label else "אנימטיק",
                                            "created": db.now(), "meta": meta})
    projects.mutate(pid, mut, "אנימטיק", "agent:film_editor")
    return {"path": tools.rel(out)}


@jobs.handler("render_preview")
def h_preview(job, ctx):
    pid = job["project_id"]
    doc = projects.get(pid)
    tl = doc.get("timeline")
    if not tl:
        raise tools.ToolError("אין ציר זמן", "bad_input")
    out = projects.assets_dir(pid, "renders") / f"preview-v{doc['_version']}.mp4"
    label = "PREVIEW" + (" - DEMO FOOTAGE" if (tl.get("origin_summary") or {}).get("demo") else "")
    editor.render(pid, doc, tl, out, preview=True, label=label, log=ctx.log, cancel=ctx.cancelled, job_id=job["id"])

    def mut(d):
        d.setdefault("production", {})["preview"] = {"path": tools.rel(out), "timeline_built": tl.get("built"),
                                                     "doc_version": doc["_version"], "created": db.now()}
    projects.mutate(pid, mut, "תצוגה מקדימה של העריכה", "agent:film_editor")
    return {"path": tools.rel(out)}


@jobs.handler("render_film")
def h_render_film(job, ctx):
    pid = job["project_id"]
    p = job["params"]
    doc = projects.get(pid)
    tl = doc.get("timeline")
    if not tl:
        raise tools.ToolError("אין ציר זמן לרנדר", "bad_input")
    aspect = p.get("aspect") or tl.get("aspect")
    suffix = "-9x16" if aspect == "9:16" and tl.get("aspect") != "9:16" else ""
    n = len([e for e in doc.get("exports", []) if e.get("kind") == "film"]) + 1
    out = projects.assets_dir(pid, "exports") / f"film-v{doc['_version']}{suffix}-{n}.mp4"
    origins = tl.get("origin_summary") or {}
    label = "DEMO FOOTAGE" if origins.get("demo") else ""
    caps = None
    if (doc.get("brief") or {}).get("word_captions"):
        from . import wordcaps
        try:
            caps = wordcaps.build(pid, doc, tl, log=ctx.log, cancel=ctx.cancelled)
        except Exception as e:  # noqa: BLE001
            caps = {"ok": False, "why": f"לא נוצרו כתוביות: התמלול נכשל ({str(e)[:160]})"}
        if caps["ok"]:
            tl = wordcaps.apply(tl, caps["items"])
            ctx.log(f"כתוביות מילה־מילה: {caps['lines']} שורות, {caps['words']} מילים")
        else:
            ctx.log(caps["why"])
    r = editor.render(pid, doc, tl, out, aspect=aspect, preview=False, label=label, log=ctx.log,
                      cancel=ctx.cancelled, job_id=job["id"])
    ctx.log("בדיקת הקובץ המוגמר: פתיחה, פענוח מלא, משך, אודיו, סנכרון, קיום כל הקטעים")
    ver = editor.verify(pid, doc, tl, out, vertical=r["vertical"], log=ctx.log)
    post = editor.poster(pid, doc, tl, out, out.with_name(out.stem + "-poster.jpg"))
    for c in ver["checks"]:
        ctx.log(f"  {c['status']}: {c['name']} — {c['detail']}")
    try:  # the measured length of the delivered file (what the producer may quote)
        measured = round(float(media.probe(out).get("duration") or 0), 2) or None
    except Exception:  # noqa: BLE001
        measured = None
    rv = None
    if ver["status"] == "pass" and (doc.get("production") or {}).get("active"):
        from . import review
        rv = review.film(pid, doc, out, log=ctx.log)
        ctx.log("בדיקה מול הבקשה: " + review.text_he(rv))
    exp = {"id": db.new_id("e_"), "kind": "film", "path": tools.rel(out), "duration": measured, "poster": tools.rel(post),
           "review": rv, "captions": caps and ({"ok": True, "lines": caps["lines"], "words": caps["words"]}
                                                  if caps["ok"] else {"ok": False, "why": caps["why"]}),
           "aspect": aspect, "verification": ver, "origins": origins, "created": db.now(),
           "doc_version": doc["_version"], "srt": tools.rel(Path(r["srt"])) if r.get("srt") else None,
           "label_he": "סרט מוגמר" + (" — מבוסס נכסי דמו (לא וידאו של מודל)" if origins.get("demo") else "")}

    def mut(d):
        d.setdefault("exports", []).append(exp)
        d.setdefault("production", {})["delivery"] = exp
        if caps and d.get("production"):
            d["production"].setdefault("notes", []).append(
                f"כתוביות מילה־מילה נצרבו: {caps['lines']} שורות" if caps["ok"] else caps["why"])
    projects.mutate(pid, mut, "רנדר סופי ומסירה", "agent:delivery")
    if ver["status"] != "pass":
        raise tools.ToolError("בדיקת הקובץ המוגמר נכשלה: " + "; ".join(
            c["name"] for c in ver["checks"] if c["status"] == "fail"), "verify_failed")
    return {"path": exp["path"], "verification": ver["status"]}


@jobs.handler("sleep_test")
def h_sleep(job, ctx):
    """Light test job used by the queue tests (50-shot recovery)."""
    for _ in range(int(job["params"].get("ticks", 3))):
        if ctx.cancelled():
            raise tools.Cancelled()
        time.sleep(float(job["params"].get("tick", 0.2)))
    return {"ok": True}


# ---------------------------------------------------------------- production flow

STEPS = [("plan", "תכנון יצירתי ולוח שוטים"), ("look", "לוק ויזואלי: דמויות, לוקיישן, אביזרים ופריים לכל שוט"),
         ("concept", "אישור קונספט"), ("test", "טייק מבחן"),
         ("budget", "אישור תקציב הרצה"), ("rendering", "הפקת חומרי גלם + בקרת איכות"),
         ("takes_review", "אישור טייקים"), ("edit", "עריכה גסה"), ("roughcut", "צפייה ואישור עריכה גסה"),
         ("final", "מיקס, רנדר ובדיקת קובץ"), ("delivered", "מסירה")]


def _needs(mode: str, step: str) -> bool:
    if mode == "auto":
        return step == "budget"
    if mode == "milestones":
        return step in ("concept", "budget", "takes_review", "roughcut")
    return step in ("concept", "budget", "roughcut")  # default


def standing_rule_allows(mode: str, shots: int, est_s: Optional[float], est_b: Optional[float],
                         max_att: int) -> Dict[str, Any]:
    """The user's one-time standing approval for automatic runs (Settings), with hard limits.
    Worst case (every shot needs every attempt) must fit; without a measured test take nothing is approved."""
    a = config.load_settings().get("automation") or {}
    if mode != "auto" or not a.get("enabled"):
        return {"ok": False, "why": ""}
    free = shutil.disk_usage(str(config.DATA_DIR)).free / 1e9
    floor = float(a.get("min_free_gb", 10))
    if free < floor:
        return {"ok": False, "why": f"נשארו רק {free:.0f}GB פנויים בדיסק (מתחת ל־{floor:.0f}GB) — עוצר כדי שהמחשב לא ייתקע"}
    if a.get("unlimited"):
        return {"ok": True, "why": f"{shots} שוטים, ללא מגבלות (כפי שביקשת); פנויים {free:.0f}GB"}
    if not est_s:
        return {"ok": False, "why": "אין מדידה מטייק מבחן, אז אין דרך לדעת שזה בתוך המגבלות שקבעת"}
    worst_min = est_s * shots * max_att / 60
    worst_gb = (est_b or 0) * shots * max_att / 1e9
    lim_s, lim_m, lim_g = int(a.get("max_shots", 50)), float(a.get("max_minutes", 120)), float(a.get("max_gb", 20))
    if shots > lim_s:
        return {"ok": False, "why": f"{shots} שוטים — מעל המגבלה שקבעת ({lim_s})"}
    if worst_min > lim_m:
        return {"ok": False, "why": f"עד {worst_min:.0f} דקות במקרה הגרוע — מעל המגבלה שקבעת ({lim_m:.0f})"}
    if worst_gb > lim_g:
        return {"ok": False, "why": f"עד {worst_gb:.1f}GB במקרה הגרוע — מעל המגבלה שקבעת ({lim_g:.0f}GB)"}
    return {"ok": True, "why": f"{shots} שוטים, עד {worst_min:.0f} דק׳ ו־{worst_gb:.1f}GB במקרה הגרוע "
                              f"(מגבלות: {lim_s} שוטים, {lim_m:.0f} דק׳, {lim_g:.0f}GB)"}


def start(pid: str, engine: str, opts: Dict[str, Any], background: bool = False) -> Dict[str, Any]:
    if engine not in ENGINES:
        raise ValueError("מנוע לא מוכר")
    doc = projects.get(pid)
    if engine == "comfyui":
        wid = opts.get("workflow_id") or doc.get("workflow_id")
        if not wid or not db.q1("SELECT id FROM workflows WHERE id=?", (wid,)):
            raise ValueError("לא נבחר workflow של ComfyUI. ייבא workflow בפורמט API ומפה שדות במסך ״חיבורים״.")
        t = comfy.test_connection()
        if not t["ok"] and not comfylaunch.can_launch():
            raise ValueError("ComfyUI לא זמין: " + t.get("error", ""))
    if engine == "mlx" and not mlx_adapter.test_connection()["ok"]:
        raise ValueError("מנוע MLX לא מחובר")
    if engine == "ltx":
        t = ltx_adapter.test_connection()
        if not t["ok"]:
            raise ValueError("LTX לא מחובר: " + t.get("error", ""))
    if engine == "h3":
        t = h3_adapter.test_connection()
        if not t["ok"]:
            raise ValueError("MiniMax H3 לא מחובר: " + t.get("error", ""))
    if engine == "footage" and not any(a["type"] == "video" and a.get("origin") == "upload" for a in doc["assets"]):
        raise ValueError("לא הועלה חומר וידאו")
    from . import enhance
    if enhance.adult_on(doc):
        why = enhance.adult_problem(doc)
        if why:
            raise ValueError(why)

    def mut(d):
        approvals.reset(pid, ["blockout", "concept", "budget", "takes_review", "roughcut", "missing_take"])
        d["production"] = {"active": True, "engine": engine, "stage": "plan", "started": db.now(),
                           "options": opts, "steps": [{"key": k, "label": l, "status": "active" if k == "plan" else "pending",
                                                       **({"started": db.now()} if k == "plan" else {})}
                                                      for k, l in STEPS],
                           "notes": [], "engine_label": ENGINES[engine]["label"],
                           "proves_he": ENGINES[engine]["proves_he"], "workflow_id": opts.get("workflow_id")}
        if opts.get("workflow_id"):
            d["workflow_id"] = opts["workflow_id"]
    projects.mutate(pid, mut, "התחלת הפקת סרט מוגמר", "producer")
    security.audit("user", "production.start", pid, {"engine": engine})
    if background:
        # planning asks the local model several times (minutes): the producer answers in the chat right away
        threading.Thread(target=advance, args=(pid,), name=f"start-{pid}", daemon=True).start()
    else:
        advance(pid)
    return projects.get(pid)["production"]


ACTIVE = ("queued", "running", "held", "blocked")


def _review_plan(pid: str, doc: Dict[str, Any]) -> None:
    """The requirements reviewer checks the plan against the request; a plan that misses is made once more with
    its notes. Never stops the run: what it found goes into the production notes and the delivery report."""
    from . import orchestrator, review
    _mark(pid, "plan", "active", "סוכן בקרה בודק את התוכנית מול הבקשה שלך")
    rv = review.plan(projects.get(pid))
    if rv.get("performed") and not rv["ok"]:
        _mark(pid, "plan", "active", "סוכן הבקרה מצא בעיות — מתכנן מחדש לפי ההערות")
        fix = "; ".join(rv["problems"]) + (". " + rv["fix"] if rv.get("fix") else "")
        orchestrator.plan(pid, {"intent": "plan", "shots": len(projects.get(pid)["shots"]) or None,
                                "raw": (doc["brief"].get("concept") or "") +
                                "\nהערות מבקר הדרישות שחובה לתקן: " + fix,
                                "from_music": bool((doc.get("music") or {}).get("analysis"))}, actor="producer")
        first = rv
        rv = review.plan(projects.get(pid))
        rv["first"] = first

    def mut(d):
        d["production"]["plan_review"] = rv
        d["production"].setdefault("notes", []).append("בדיקת התוכנית מול הבקשה: " + review.text_he(rv) +
                                                        (" (אחרי תכנון מחדש)" if rv.get("first") else ""))
    projects.mutate(pid, mut, "בדיקת התוכנית מול הבקשה", "agent:reviewer")


def cancel(pid: str) -> None:
    """Cancel a production for good: nothing new starts, queued work is dropped and the running render is
    stopped (ComfyUI is interrupted). Files made so far stay in the project."""
    stop(pid)
    for j in jobs.list_jobs(pid):
        if j["status"] == "running":
            jobs.cancel(j["id"])

    def mut(d):
        pr = d.setdefault("production", {})
        pr["active"] = False
        pr["cancelled"] = db.now()
        pr["stage_note"] = "בוטל על ידי המשתמש"
        if pr.get("steps") and pr.get("stage"):
            _set_step(d, pr["stage"], "failed", "בוטל על ידי המשתמש")
    projects.mutate(pid, mut, "ביטול הפקה", "user")
    security.audit("user", "production.cancel", pid)


# ---------------------------------------------------------------- time estimate for a whole production

def _median(xs: List[float]) -> Optional[float]:
    xs = sorted(x for x in xs if x and x > 0)
    return xs[len(xs) // 2] if xs else None


GUESS = {"render_take": 600.0, "qc_take": 120.0, "look_image": 150.0, "render_preview": 60.0, "render_film": 90.0,
         "plan": 300.0}


def _rates(engine: str) -> Dict[str, Any]:
    """Median seconds of finished work on this computer (all projects), per kind; a guess where never measured."""
    done = [j for j in jobs.list_jobs(None, limit=3000) if j["status"] == "succeeded" and j.get("started")
            and j.get("finished")]
    out: Dict[str, Any] = {}
    for kind in ("render_take", "qc_take", "look_image", "render_preview", "render_film"):
        xs = [j["finished"] - j["started"] for j in done if j["type"] == kind
              and (kind != "render_take" or (j.get("params") or {}).get("engine") == engine)]
        m = _median(xs[-30:])
        out[kind] = (m, True) if m else (GUESS[kind], False)
    return out


def guess_engine() -> str:
    """What "auto" would pick right now, without changing anything (the estimate on the create screen)."""
    from . import comfy, comfylaunch, ltx_adapter, mlx_adapter
    eng = config.load_settings().get("video_engine") or "auto"
    if eng != "auto":
        return eng
    vids = [w for w in db.q("SELECT data FROM workflows") if (db.jload(w["data"], {}).get("video") or {})
            or "prompt" in (db.jload(w["data"], {}).get("mapping") or {})]
    if vids and (comfy.test_connection().get("ok") or comfylaunch.can_launch()):
        return "comfyui"
    if ltx_adapter.test_connection().get("ok"):
        return "ltx"
    if h3_adapter.test_connection().get("ok"):
        return "h3"
    if mlx_adapter.test_connection().get("ok"):
        return "mlx"
    return ""


def estimate(duration: float, draft: bool = False, song: bool = False, full: bool = False) -> Dict[str, Any]:
    """Before pressing "produce": about how long a run would take on this computer, from the times measured here.
    The shot count is a guess (the planner decides it); a song adds listening to the words."""
    from . import ltx_adapter
    engine = guess_engine()
    if not engine:
        return {"ok": False, "he": "אין מנוע וידאו מחובר — אי אפשר להעריך זמן"}
    duration = max(3.0, min(float(duration or 10), 1800.0))
    au = config.load_settings().get("automation") or {}
    quick = not full and not song and duration <= float(au.get("quick_max_s", 10))   # the producer goes straight to filming
    shots = planner.quick_shots(duration) if quick else \
        max(1, min(max(3, round(duration / 3.5)), int(duration // planner.MIN_SHOT)))
    look_on = au.get("lookbook", True) is not False and not quick

    def total(eng, frames):
        r = _rates(eng)
        parts = [("plan", 1), ("look_image", (2 + (shots if frames else 0)) if look_on and eng != "footage" else 0),
                 ("render_take", shots), ("qc_take", shots), ("render_preview", 1), ("render_film", 1)]
        sec, measured = (120.0 if song else 0.0), True
        for kind, n in parts:
            v, m = (GUESS["plan"], False) if kind == "plan" else r[kind]
            sec += v * n
            measured = measured and (m or n == 0 or kind == "plan")
        return round(sec), measured, round(r["render_take"][0])

    can_draft = engine not in ("ltx", "demo", "footage") and ltx_adapter.test_connection().get("ok")
    full, measured, per = total(engine, True)
    out = {"ok": True, "engine": engine, "engine_label": ENGINES.get(engine, {}).get("label", engine), "shots": shots,
           "quick": quick, "sec": full, "measured": measured, "per_shot": per, "draft_sec": None}
    if can_draft:
        dsec, dmeas, dper = total("ltx", False)
        out["draft_sec"] = dsec
        out["draft_per_shot"] = dper
        if draft:
            out.update({"sec": dsec, "measured": dmeas, "per_shot": dper, "engine_label": ENGINES["ltx"]["label"]})
    return out


def eta(pid: str, doc: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    doc = doc or projects.get(pid)
    prod = doc.get("production") or {}
    if not prod.get("active"):
        return {"sec": 0, "measured": True}
    r = _rates(prod.get("engine") or "")
    stage = prod.get("stage")
    order = [k for k, _ in STEPS]
    at = order.index(stage) if stage in order else 0
    n_shots = len(doc.get("shots") or []) or 5
    todo_shots = len([s for s in doc.get("shots") or [] if not _usable(doc, s) and not s.get("reuse_of")]) \
        if doc.get("shots") else n_shots
    parts: List[tuple] = []
    if at <= order.index("plan"):
        parts.append(("plan", 1))
    if at <= order.index("look") and prod.get("engine") != "footage" and \
            (prod.get("options") or {}).get("lookbook") is not False:
        look = doc.get("lookbook") or []
        missing = len([i for i in look if not i.get("images")]) if look else n_shots + 3
        parts.append(("look_image", missing))
    if at <= order.index("rendering") and prod.get("engine") != "footage":
        parts += [("render_take", todo_shots), ("qc_take", todo_shots)]
    if at <= order.index("edit"):
        parts.append(("render_preview", 1))
    if at <= order.index("final"):
        parts.append(("render_film", 1))
    sec, measured = 0.0, True
    for kind, n in parts:
        v, m = (GUESS["plan"], False) if kind == "plan" else r[kind]
        sec += v * n
        measured = measured and m
    # what the running job already did comes off the total
    for j in jobs.list_jobs(pid):
        if j["status"] == "running" and j.get("started"):
            v = (r.get(j["type"]) or (0, True))[0] or 0
            sec -= min(v, max(0.0, time.time() - j["started"]))
    sec = max(sec, 30.0)
    return {"sec": round(sec), "measured": measured, "finish": round(time.time() + sec)}


def _look_stage(pid, doc, prod, mode, engine, goto):
    """Pictures before filming: characters/locations/props first, then one frame per shot (which may use
    the approved character picture). Failures are noted; they never stop the production."""
    au = config.load_settings().get("automation") or {}
    want = engine != "footage" and (prod.get("options") or {}).get("lookbook", au.get("lookbook", True)) is not False
    look = prod.get("look") or {}
    if not want:
        why = "חומר מצולם" if engine == "footage" else \
            "מצב מהיר: מצלם ישר מהטקסט" if (prod.get("options") or {}).get("quick") else "כבוי בהגדרות"
        goto("concept", "לוק ויזואלי: דילוג (" + why + ")")
        return _advance(pid)
    if not look:
        projects.mutate(pid, lambda d: lookbook.sync(d) and None, "לוק: סנכרון מהתוכנית", "agent:visual")
        eng = lookbook.pick_engine(engine)
        if not eng:
            goto("concept", "אין מנוע תמונות מחובר (MLX או workflow תמונה ב־ComfyUI) — הלוק נשאר כתוב בלבד")
            return _advance(pid)
        # quick mode with an engine that starts from a picture: straight to one frame per shot
        look = {"engine": eng, "phase": 1 if (prod.get("options") or {}).get("frames_only") else 0, "jobs": []}
    if look["phase"] in (1, 2):
        js = [jobs.get(j) for j in look["jobs"]]
        if any(j and j["status"] in ACTIVE for j in js):
            return
        # identity retries are new jobs: wait for them too, so the closest version is the one approved
        if any(j["type"] in ("look_image", "look_identity") and j["status"] in ACTIVE for j in jobs.list_jobs(pid)):
            return
        look["failed"] = look.get("failed", 0) + sum(1 for j in js if j and j["status"] in ("failed", "cancelled"))
    auto_ok = mode == "auto" and look["engine"]["id"] != "demo"
    if look["phase"] == 1 and auto_ok:
        def m_ap(d):
            for it in d.get("lookbook", []):
                if it["kind"] != "frame" and it.get("selected") and not it.get("approved"):
                    lookbook.approve(d, it["id"], None, True, auto=True)
        projects.mutate(pid, m_ap, "לוק: אישור אוטומטי לדמויות/לוקיישן/אביזרים", "producer")
    if look["phase"] in (0, 1):
        doc = projects.get(pid)
        kinds = ("character", "location", "prop") if look["phase"] == 0 else ("frame",)
        want_ids = [i["id"] for i in doc.get("lookbook", []) if i["kind"] in kinds]
        if look["phase"] == 1:
            up = set((prod.get("upgrade") or {}).get("shots") or []) or set(prod.get("frames_for") or [])
            if up:      # upgrading a draft / shots sent back for a frame: a starting frame only for those
                want_ids = [i["id"] for i in doc.get("lookbook", []) if i["kind"] == "frame" and i.get("ref") in up]
            elif (prod.get("options") or {}).get("draft"):
                want_ids = []   # the fast draft engine starts from text; frames are made at upgrade, if needed
        ids = lookbook.enqueue_missing(pid, look["engine"], item_ids=want_ids)
        look = {**look, "phase": look["phase"] + 1, "jobs": ids}

        def m_l(d):
            d["production"]["look"] = look
        projects.mutate(pid, m_l, "לוק: עבודות תמונה", "producer")
        _mark(pid, "look", "active", f"{look['engine']['label']}: " +
              ("דמויות, לוקיישן ואביזרים" if look["phase"] == 1 else "פריים לכל שוט") + f" ({len(ids)} תמונות)")
        if ids:
            return
        return _advance(pid)
    # phase 2 done
    note = ""
    up_shots = set((prod.get("upgrade") or {}).get("shots") or []) or set(prod.get("frames_for") or [])
    if auto_ok or up_shots:
        res = {"n": 0}

        def m_fr(d):
            for it in d.get("lookbook", []):
                shot = next((s for s in d["shots"] if s["id"] == it.get("ref")), None)
                # an upgrade: the user already picked these shots, and the engine cannot start without a frame
                if up_shots and not auto_ok and it.get("ref") not in up_shots:
                    continue
                # a shot tied to a real reference picture (a product, a person) keeps that reference
                # (an approved frame whose shot lost its link, e.g. after a new idea, is linked again)
                if it["kind"] == "frame" and it.get("selected") and shot and not shot.get("ref_ids") \
                        and (not it.get("approved") or not shot.get("start_frame")):
                    lookbook.approve(d, it["id"], None, True, auto=True)
                    res["n"] += 1
            d["production"]["look"] = {**look, "phase": 3}
            d["production"].pop("frames_for", None)
        projects.mutate(pid, m_fr, "לוק: פריימים אושרו אוטומטית כתמונות פתיחה", "producer")
        if res["n"]:
            note = f"; {res['n']} פריימים אושרו אוטומטית כתמונת פתיחה לשוט"
    low = lookbook.identity_low(projects.get(pid))
    if low:
        note += "; זהות דמות נמוכה ב: " + ", ".join(low[:6]) + " — כדאי להשוות בטאב ״לוק ויזואלי״"
    sm = lookbook.summary(projects.get(pid))
    pics = sum(v["with_image"] for v in sm.values())
    if (prod.get("options") or {}).get("draft") and not prod.get("upgrade"):
        note += "; טיוטה: בלי פריים לכל שוט (ייווצר רק לשוטים שתשדרג)"
    goto("rendering" if prod.get("upgrade") else "concept",
         f"לוק ויזואלי מוכן: {pics} תמונות ({look['engine']['label']})" + note +
         (f"; {look['failed']} תמונות נכשלו (לא עוצר את ההפקה)" if look.get("failed") else ""))
    return _advance(pid)


def stop(pid: str) -> None:
    def mut(d):
        d.setdefault("production", {})["active"] = False
        d["production"]["stage_note"] = "נעצר על ידי המשתמש"
    projects.mutate(pid, mut, "עצירת הפקה", "user")
    for j in jobs.list_jobs(pid):
        if j["status"] in ("queued", "held", "blocked"):
            jobs.cancel(j["id"])


def _set_step(d, key, status, detail=""):
    now = db.now()
    for s in d["production"]["steps"]:
        if s["key"] == key:
            # when each stage started, waited and finished: drawn on the production timeline
            if status in ("active", "waiting") and not s.get("started"):
                s["started"] = now
            if status == "waiting" and s.get("status") != "waiting":
                s["waiting_since"] = now
            if s.get("status") == "waiting" and status != "waiting" and s.get("waiting_since"):
                s.setdefault("waits", []).append([s.pop("waiting_since"), now])
            if status in ("done", "skipped", "failed"):
                s["finished"] = now
            s["status"] = status
            if detail:
                s["detail"] = detail


def _shot_jobs(pid: str) -> Dict[str, List[Dict[str, Any]]]:
    res: Dict[str, List[Dict[str, Any]]] = {}
    for j in jobs.list_jobs(pid):
        if j["type"] == "render_take":
            res.setdefault(j["params"]["shot_id"], []).append(j)
    return res


def _missing_frames(doc, prod, engine) -> List[str]:
    """Shots an image-to-video engine cannot start: no start frame and no reference picture."""
    if engine != "comfyui":
        return []
    wf_row = db.q1("SELECT data FROM workflows WHERE id=?", (prod.get("workflow_id") or doc.get("workflow_id"),))
    if not ((db.jload(wf_row["data"], {}) if wf_row else {}).get("video") or {}).get("needs_image"):
        return []
    have = {a["id"] for a in doc.get("assets") or [] if a["type"] == "image"}
    return [s["id"] for s in doc["shots"] if not _usable(doc, s) and not s.get("reuse_of") and not s.get("ref_ids")
            and s.get("start_frame") not in have]


def _ensure_frames(pid, doc, prod, mode, engine, goto) -> bool:
    """Before anything is filmed: every shot the engine has to start from a picture has one. The producer links an
    approved frame that lost its link, and otherwise (full automation) goes back to make the missing frames itself,
    instead of stopping to ask. True when the production moved (back to the look stage, or stopped)."""
    miss = _missing_frames(doc, prod, engine)
    if not miss:
        return False

    def m_link(d):
        for it in d.get("lookbook", []):
            sh = next((x for x in d["shots"] if x["id"] == it.get("ref")), None)
            if it["kind"] == "frame" and it.get("approved") and it.get("selected") and sh and sh["id"] in miss \
                    and not sh.get("locked"):
                sh["start_frame"] = it["selected"]
    projects.mutate(pid, m_link, "חיבור מחדש של פריימים מאושרים לשוטים", "producer")
    doc = projects.get(pid)
    miss = _missing_frames(doc, prod, engine)
    if not miss:
        return False
    if mode != "auto" or prod.get("frames_retry", 0) >= 1:
        _halt(pid, f"למנוע הזה צריך תמונת פתיחה לכל שוט, וחסרה ל: {', '.join(miss)}. "
                   "צור ואשר פריים בטאב ״לוק ויזואלי״ ולחץ ״המשך הפקה״.")
        return True

    def m_back(d):
        p = d["production"]
        p["frames_retry"] = p.get("frames_retry", 0) + 1
        p["frames_for"] = miss
        lk = p.get("look") or {}
        # the look stage ran before: straight to the frames; it never ran: it starts again and picks its engine
        p["look"] = {**lk, "phase": 1, "jobs": []} if lk.get("engine") else {}
        # quick mode turned the look pictures off: the start frames are made anyway, and only they
        if (p.get("options") or {}).get("lookbook") is False:
            p["options"] = {**p["options"], "lookbook": True, "frames_only": True}
        p.setdefault("notes", []).append({"t": db.now(), "he": f"המפיק חוזר ללוק: חסרה תמונת פתיחה ל־{', '.join(miss)}"})
    projects.mutate(pid, m_back, "חסרים פריימים: חוזרים ללוק", "producer")
    goto("look", f"חסרה תמונת פתיחה ל־{len(miss)} שוטים — המפיק יוצר אותן")
    _advance(pid)
    return True


def _usable(doc, shot) -> bool:
    t = next((x for x in doc["takes"] if x["id"] == shot.get("selected_take")), None)
    return bool(t and editor.take_usable(t))


_adv_lock = __import__("threading").RLock()


def advance(pid: str) -> None:
    with _adv_lock:
        try:
            _advance(pid)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()

            def mut(d):
                d["production"].setdefault("notes", []).append({"t": db.now(), "he": f"שגיאה בתזמור: {e}"})
            projects.mutate(pid, mut, "שגיאת תזמור", "producer")


def _advance(pid: str) -> None:
    doc = projects.get(pid)
    prod = doc.get("production") or {}
    if not prod.get("active"):
        return
    mode = doc.get("approval_mode") or "concept_test_roughcut"
    stage = prod["stage"]
    engine = prod["engine"]
    max_att = int(config.load_settings()["queue"]["max_attempts"])
    if (prod.get("options") or {}).get("quick"):
        max_att = min(max_att, 2)   # quick mode: one retake at most, then the best take is kept
    if (prod.get("options") or {}).get("photo"):
        max_att = min(max_att, _photo_gate()["max_tries"])   # one photo -> video: one retake at most by default

    def goto(new_stage, label):
        def mut(d):
            _set_step(d, stage, "done", label)
            d["production"]["stage"] = new_stage
            _set_step(d, new_stage, "active")
        projects.mutate(pid, mut, label, "producer")

    if stage == "plan":
        music = doc.get("music") or {}
        if music.get("asset_id") and not music.get("analysis"):
            if not any(j["type"] == "analyze_audio" and j["status"] in ("queued", "running")
                       for j in jobs.list_jobs(pid)):
                jobs.enqueue(pid, "analyze_audio", "ניתוח השיר", {"asset_id": music["asset_id"]})
            _mark(pid, "plan", "active", "מנתח את השיר לפני התכנון")
            return
        # the song's words: transcribed once, before planning, so each shot can show what is sung in it
        if music.get("asset_id") and not music.get("lyrics_tried") and not (music.get("lyrics_lines")):
            from . import speech
            ly_jobs = [j for j in jobs.list_jobs(pid) if j["type"] == "transcribe_lyrics"]
            if any(j["status"] in ("queued", "running") for j in ly_jobs):
                return _mark(pid, "plan", "active", "שומע את מילות השיר")
            why = ""
            if any(j["status"] in ("failed", "cancelled") for j in ly_jobs):
                why = "תמלול מילות השיר נכשל — התוכן נבנה לפי המוזיקה בלבד"
            elif not speech.status().get("ready"):
                why = "אין מנוע תמלול במחשב — התוכן נבנה לפי המוזיקה בלבד (בלי מילות השיר)"
            if why:
                def mly(d):
                    d["music"]["lyrics_tried"] = True
                    d["production"].setdefault("notes", []).append(why)
                projects.mutate(pid, mly, "מילות השיר: דילוג", "producer")
                return _advance(pid)
            jobs.enqueue(pid, "transcribe_lyrics", "שמיעת מילות השיר", {"asset_id": music["asset_id"]})
            return _mark(pid, "plan", "active", "שומע את מילות השיר")
        rv = doc.get("reference_video") or {}
        if rv.get("asset_id") and not rv.get("analysis") and not rv.get("failed"):
            ref_jobs = [j for j in jobs.list_jobs(pid) if j["type"] == "analyze_reference"]
            if any(j["status"] in ("queued", "running") for j in ref_jobs):
                return _mark(pid, "plan", "active", "מנתח את סרטון ההשראה: קצב, מוזיקה ומראה")
            if any(j["status"] in ("failed", "cancelled") for j in ref_jobs):
                def mfail(d):
                    d["reference_video"]["failed"] = True
                    d["production"].setdefault("notes", []).append(
                        "ניתוח סרטון ההשראה נכשל — ממשיך לפי הרעיון בלבד")
                projects.mutate(pid, mfail, "ניתוח סרטון ההשראה נכשל", "producer")
                return _advance(pid)
            jobs.enqueue(pid, "analyze_reference", "ניתוח סרטון ההשראה", {"asset_id": rv["asset_id"]})
            return _mark(pid, "plan", "active", "מנתח את סרטון ההשראה: קצב, מוזיקה ומראה")
        if not doc["shots"]:
            from . import orchestrator, reference
            music = (doc.get("music") or {}).get("analysis")
            raw = doc["brief"].get("concept") or ""
            preq: Dict[str, Any] = {}
            if (prod.get("options") or {}).get("quick"):
                preq["shots"] = planner.quick_shots(float(doc["brief"].get("duration") or 3))
                preq["quick"] = True
            ran = (doc.get("reference_video") or {}).get("analysis")
            if ran:
                # keep the reference's pace: as many shots as it would cut in this length
                preq["shots"] = reference.shots_for(doc["brief"].get("duration") or 10, ran["pacing"]["avg_shot"])
                st = ran.get("style") or {}
                raw += ("\nבסגנון של סרטון ההשראה (לא להעתיק את התוכן שלו): " +
                        "; ".join(x for x in (st.get("style_he"), st.get("camera_he"), st.get("mood_he")) if x) +
                        f". קצב: שוט בערך כל {ran['pacing']['avg_shot']:g} שניות.")
            r = orchestrator.plan(pid, {"intent": "plan", "raw": raw, **preq,
                                        "from_music": bool(music)}, actor="producer")
            if not r["ok"]:
                # a failed step (e.g. prompts that don't match their shots) stops here instead of rendering them
                return _halt(pid, "התכנון לא הושלם — " + (r["summary"][-1] if r["summary"] else "שלב נכשל") +
                             ". אפשר לתקן בטאב פרומפטים/לוח שוטים וללחוץ 'המשך'")
        if not prod.get("plan_review"):
            _review_plan(pid, doc)
        goto("look", "תכנון הושלם")
        return _advance(pid)
    if stage == "look":
        return _look_stage(pid, doc, prod, mode, engine, goto)
    if stage == "concept":
        if (prod.get("options") or {}).get("sketch") and engine != "footage":
            # the user asked to see the grey sketch first: camera and placement are fixed before any render
            st = approvals.status_of(pid, "blockout")
            if st != "approved":
                if st == "rejected":
                    return _halt(pid, "הסקיצה נדחתה — תקן בטאב ״סקיצה אפורה״ ולחץ ״המשך״")
                approvals.create(pid, "blockout", "אישור סקיצה אפורה",
                                 f"{len(doc['shots'])} שוטים כסקיצה אפורה: מצלמה, מיקום ותזמון לפני כל רינדור. "
                                 "אפשר לצפות ולתקן בטאב ״סקיצה אפורה״ ואז לאשר שם.", {"shots": len(doc["shots"])})
                _mark(pid, "concept", "waiting", "ממתין לאישור הסקיצה האפורה")
                return
        if _needs(mode, "concept"):
            st = approvals.status_of(pid, "concept")
            if st != "approved":
                if st == "rejected":
                    return _halt(pid, "הקונספט נדחה — עדכן בריף/שוטים והפעל שוב")
                n = len(doc["shots"])
                sm = lookbook.summary(doc)
                pics = sum(v["with_image"] for v in sm.values())
                approvals.create(pid, "concept", "אישור קונספט ולוח שוטים",
                                 f"{n} שוטים, {doc.get('planned_duration')} ש׳, {doc['brief'].get('aspect')}. "
                                 f"מנוע: {ENGINES[engine]['label']}." +
                                 (f" לוק ויזואלי: {pics} תמונות (דמויות, לוקיישן, אביזרים ופריימים) — אפשר לראות "
                                  f"ולאשר בטאב ״לוק ויזואלי״ לפני האישור." if pics else ""), {"shots": n})
                _mark(pid, "concept", "waiting", "ממתין לאישור שלך")
                return
        goto("test", "קונספט אושר")
        return _advance(pid)
    if stage == "test":
        if engine == "footage":
            goto("budget", "אין צורך בטייק מבחן")
            return _advance(pid)
        tjid = prod.get("test_job")
        if not tjid and _ensure_frames(pid, doc, prod, mode, engine, goto):
            return
        if not tjid:
            target = next((s for s in doc["shots"] if not _usable(doc, s) and not s.get("locked")
                           and not s.get("reuse_of")), None)
            if target is None:
                goto("budget", "לכל השוטים כבר יש טייק תקין")
                return _advance(pid)
            tjid = jobs.enqueue(pid, "render_take", f"טייק מבחן {target['id']}",
                                {"shot_id": target["id"], "engine": engine, "test": True,
                                 "workflow_id": prod.get("workflow_id"),
                                 **(prod.get("options") or {}).get("job_params", {}).get(target["id"], {})},
                                heavy=engine in ("comfyui", "mlx", "ltx", "h3", "demo"), priority=2)

            def mut(d):
                d["production"]["test_job"] = tjid
            projects.mutate(pid, mut, "טייק מבחן נשלח", "producer")
            _mark(pid, "test", "active", f"מפיק טייק מבחן לשוט {target['id']}")
            return
        last = jobs.get(tjid)
        if last["status"] in ("queued", "running", "held", "blocked"):
            return
        if last["status"] in ("failed", "cancelled"):
            return _halt(pid, f"טייק המבחן נכשל: {last.get('error') or last['status']}. אפשר ״נסה שוב״ בתור ואז ״המשך הפקה״.")
        qcj = last["result"].get("qc_job")
        q = jobs.get(qcj) if qcj else None
        if q and q["status"] not in ("succeeded", "failed", "cancelled"):
            return
        secs = (last["finished"] or 0) - (last["started"] or 0)
        take = next((t for t in doc["takes"] if t["id"] == last["result"].get("take_id")), None)
        asset = next((a for a in doc["assets"] if take and a["id"] == take["asset_id"]), None)
        size = (asset or {}).get("meta", {}).get("size") or 0

        def mut(d):
            d["production"]["test"] = {"job": last["id"], "seconds": round(secs, 1), "bytes": size,
                                       "take_id": take and take["id"], "verdict": (take or {}).get("qc", {}).get(
                                           "verdict") if take else None}
        projects.mutate(pid, mut, "תוצאת טייק מבחן", "producer")
        goto("budget", "טייק מבחן הסתיים")
        return _advance(pid)
    if stage == "budget":
        if engine != "footage":
            st = approvals.status_of(pid, "budget")
            if st != "approved":
                if st == "rejected":
                    return _halt(pid, "התקציב לא אושר")
                remaining = [s for s in doc["shots"] if not _usable(doc, s) and not s.get("reuse_of")]
                test = prod.get("test") or {}
                est_s = test.get("seconds")
                est_b = test.get("bytes")
                n = len(remaining)
                hc = int(config.load_settings()["queue"]["heavy_concurrency"])
                detail = (f"{n} שוטים להפקה, עד {max_att} ניסיונות לשוט, רנדר כבד {hc} בכל פעם. " +
                          (f"אומדן לפי טייק המבחן: ~{est_s * n / 60:.1f} דקות, ~{est_b * n / 1e6:.0f}MB "
                           f"(במקרה הגרוע ×{max_att})." if est_s else "אין עדיין ריצת מבחן — זמן ושטח לא ידועים.") +
                          " לא ידוע מראש: כמה טייקים ייפסלו בבקרת איכות.")
                payload = {"shots": n, "max_attempts": max_att, "est_seconds": est_s and est_s * n,
                           "est_bytes": est_b and est_b * n, "test": test, "engine": engine}
                title = "אישור טייק מבחן ותקציב הרצה" if mode != "auto" else "אישור תקציב (מצב אוטומטי)"
                aid = approvals.create(pid, "budget", title, detail, payload)
                rule = standing_rule_allows(mode, n, est_s, est_b, max_att)
                if rule["ok"]:
                    approvals.decide(aid, True, "אושר אוטומטית לפי האישור הקבוע שלך: " + rule["why"])
                    security.audit("standing_rule", "approval.auto", aid, {"kind": "budget", "why": rule["why"]})
                    goto("rendering", "תקציב אושר אוטומטית (אישור קבוע) — הפקת חומרי גלם")
                    return _advance(pid)
                if mode == "auto" and rule.get("why"):
                    _mark(pid, "budget", "waiting", "ממתין לאישור: " + rule["why"])
                    return
                _mark(pid, "budget", "waiting", "ממתין לאישור תקציב")
                return
        goto("rendering", "תקציב אושר — הפקת חומרי גלם")
        return _advance(pid)
    if stage == "rendering":
        auto_on = mode == "auto" and bool((config.load_settings().get("automation") or {}).get("enabled"))
        sj = _shot_jobs(pid)
        busy = False
        missing = []
        by_id = {x["id"]: x for x in doc["shots"]}
        link = {}
        for s in doc["shots"]:
            if _usable(doc, s):
                continue
            if s.get("locked") and s.get("selected_take"):
                continue
            src = by_id.get(s.get("reuse_of") or "")
            if src is not None:
                # a repeated chorus shot: no render of its own — it shows its source's take once that is ready
                if _usable(doc, src):
                    link[s["id"]] = src["selected_take"]
                continue  # otherwise it waits for its source, which this loop handles (render, retry or ask)
            js = sj.get(s["id"], [])
            active = [j for j in js if j["status"] in ("queued", "running", "held", "blocked")]
            qc_active = False
            for j in js:
                qid = (j.get("result") or {}).get("qc_job")
                if qid:
                    q = jobs.get(qid)
                    if q and q["status"] in ("queued", "running"):
                        qc_active = True
            if active or qc_active:
                busy = True
                continue
            takes = [t for t in doc["takes"] if t["shot_id"] == s["id"]]
            if s.get("upgrade"):  # being made again in high quality: the draft's takes are not candidates
                since = float((prod.get("upgrade") or {}).get("at") or 0)
                takes = [t for t in takes if t["id"] != s.get("draft_take") and float(t.get("created") or 0) >= since]
            needs_review = [t for t in takes if (t.get("qc") or {}).get("verdict") == "needs_review"]
            # count every render attempt (a job may auto-retry), not just jobs
            tries = sum(max(1, int(j.get("attempts") or 1)) for j in js if not j["params"].get("ab")) - int((prod.get("retry_base") or {}).get(s["id"], 0))
            if needs_review and auto_on and tries >= max_att:
                # full automation: no one to ask — take the best doubtful take and say so in the delivery report
                best = (max(needs_review, key=_likeness_of) if s.get("source") == "photo"
                        else min(needs_review, key=_doubts))
                _auto_accept(pid, s["id"], best, max_att)
                continue  # the shot is usable now; nothing else will wake the production up, so don't wait
            if needs_review and not auto_on:
                missing.append({"shot": s["id"], "why": "דורש בדיקה אנושית", "takes": [t["id"] for t in needs_review]})
                continue
            if tries < max_att:
                jobs.enqueue(pid, "render_take", f"טייק {s['id']} (ניסיון {tries + 1}/{max_att})",
                             {"shot_id": s["id"], "engine": engine, "workflow_id": prod.get("workflow_id"),
                              **(prod.get("options") or {}).get("job_params", {}).get(s["id"], {})},
                             heavy=engine in ("comfyui", "mlx", "ltx", "h3", "demo"), priority=5,
                             batch_id=prod.get("batch_id") or ("b_" + pid))
                busy = True
            else:
                missing.append({"shot": s["id"], "why": f"מוצו {max_att} ניסיונות", "exhausted": True})
        if link:
            def mlink(d):
                for x in d["shots"]:
                    if x["id"] in link:
                        x["selected_take"] = link[x["id"]]
                        x["selection_reason"] = f"חוזר מהפזמון הראשון ({x.get('reuse_of')})"
            projects.mutate(pid, mlink, "שוטים חוזרים בפזמון", "agent:film_editor")
            return _advance(pid)
        if busy:
            _mark(pid, "rendering", "active", "מפיק טייקים ובודק אותם")
            return
        exhausted = [m for m in missing if m.get("exhausted")]
        if exhausted:
            # no silent substitution: stop and let the user retry only these shots
            return _halt(pid, "מוצו הניסיונות ל־" + ", ".join(m["shot"] for m in exhausted) +
                         " — בדוק את היומן, תקן ולחץ 'המשך' כדי להפיק מחדש רק את השוטים האלה")
        if missing and approvals.status_of(pid, "missing_take") == "rejected":
            return _halt(pid, "טייקים שדרשו בדיקה אנושית לא אושרו — בחר טייק, הפק שוב או קצר את השוט ולחץ 'המשך'")
        if missing:
            approvals.create(pid, "missing_take", "חסרים טייקים — נדרשת החלטה",
                             "; ".join(f"{m['shot']}: {m['why']}" for m in missing) +
                             ". 'אשר' = אישור ידני של הטייקים האלה אחרי שצפית בהם (טאב לוח שוטים ← טייקים); 'דחה' = עצירה כדי להפיק שוב או לבחור אחר.",
                             {"missing": missing})
            _mark(pid, "rendering", "waiting", "חסר טייק הכרחי — ממתין להחלטה")
            return
        approvals.reset(pid, ["missing_take"])
        goto("takes_review", "כל השוטים עם טייק תקין")
        return _advance(pid)
    if stage == "takes_review":
        if _needs(mode, "takes_review"):
            st = approvals.status_of(pid, "takes_review")
            if st != "approved":
                if st == "rejected":
                    return _halt(pid, "הטייקים לא אושרו")
                approvals.create(pid, "takes_review", "אישור טייקים לפני עריכה",
                                 f"{len(doc['shots'])} טייקים נבחרים מוכנים לעריכה", {})
                _mark(pid, "takes_review", "waiting", "ממתין לאישור טייקים")
                return
        goto("edit", "טייקים מוכנים לעריכה")
        return _advance(pid)
    if stage == "edit":
        pv = prod.get("preview_job")
        if not pv:
            tl = editor.build_timeline(pid, doc)
            if tl["issues"]:
                def mut(d):
                    d["timeline"] = tl
                projects.mutate(pid, mut, "עריכה גסה (עם בעיות פתוחות)", "agent:film_editor")
                return _halt(pid, "בעיות בציר הזמן: " + "; ".join(i["he"] for i in tl["issues"]))
            jid = jobs.enqueue(pid, "render_preview", "תצוגה מקדימה לעריכה גסה", {}, priority=3)

            def mut(d):
                d["timeline"] = tl
                d["production"]["preview_job"] = jid
            projects.mutate(pid, mut, "עריכה גסה", "agent:film_editor")
            _mark(pid, "edit", "active", "מרנדר תצוגה קלה")
            return
        j = jobs.get(pv)
        if j["status"] in ("queued", "running"):
            return
        if j["status"] != "succeeded":
            return _halt(pid, "רנדר התצוגה המקדימה נכשל: " + (j.get("error") or ""))
        goto("roughcut", "עריכה גסה מוכנה")
        return _advance(pid)
    if stage == "roughcut":
        if _needs(mode, "roughcut"):
            st = approvals.status_of(pid, "roughcut")
            if st != "approved":
                if st == "rejected":
                    return _halt(pid, "העריכה הגסה לא אושרה — אפשר לבקש שינויים בצ׳אט ולהפעיל שוב")
                approvals.create(pid, "roughcut", "צפייה ואישור עריכה גסה",
                                 f"{len(doc['timeline']['video'])} קליפים, {doc['timeline']['duration']:.2f} ש׳",
                                 {"preview": (prod.get("preview") or {}).get("path")})
                _mark(pid, "roughcut", "waiting", "צפה בתצוגה המקדימה ואשר")
                return
        goto("final", "עריכה אושרה")
        return _advance(pid)
    if stage == "final":
        fj = prod.get("final_job")
        if not fj:
            jid = jobs.enqueue(pid, "render_film", "רנדר סופי + בדיקת קובץ", {"aspect": doc["timeline"].get("aspect")},
                               heavy=True, priority=2)

            def mut(d):
                d["production"]["final_job"] = jid
            projects.mutate(pid, mut, "רנדר סופי", "producer")
            _mark(pid, "final", "active", "מרנדר ובודק את הקובץ")
            return
        j = jobs.get(fj)
        if j["status"] in ("queued", "running"):
            return
        if j["status"] != "succeeded":
            return _halt(pid, "הרנדר הסופי או בדיקת הקובץ נכשלו: " + (j.get("error") or ""))

        def mut(d):
            _set_step(d, "final", "done")
            _set_step(d, "delivered", "done", "MP4 נבדק ומוכן")
            d["production"]["stage"] = "delivered"
            d["production"]["active"] = False
        done = projects.mutate(pid, mut, "סרט מוגמר נמסר", "agent:delivery")
        _notify_done(done)


def _mark(pid, key, status, detail):
    def mut(d):
        cur = next((s for s in d["production"]["steps"] if s["key"] == key), None)
        if cur and cur.get("status") == status and cur.get("detail") == detail:
            return False
        _set_step(d, key, status, detail)
    projects.mutate(pid, mut, f"מצב הפקה: {detail}", "producer")


def _halt(pid, why):
    def mut(d):
        stg = d["production"]["stage"]
        _set_step(d, stg, "failed", why)
        d["production"]["active"] = False
        d["production"]["halted"] = why
    d = projects.mutate(pid, mut, "ההפקה נעצרה: " + why[:60], "producer")
    try:
        from . import notify
        if not d["production"].get("cancelled"):
            notify.production_stopped(d.get("name") or "הפקה", why[:140])
    except Exception:  # noqa: BLE001
        pass


def _notify_done(d):
    try:
        from . import notify
        prod = d.get("production") or {}
        notify.production_done(d.get("name") or "הפקה", time.time() - float(prod.get("started") or time.time()))
    except Exception:  # noqa: BLE001 — a notification never changes the production
        pass


def upgrade(pid: str, shot_ids: List[str]) -> Dict[str, Any]:
    """Draft mode, second pass: the chosen shots are made again with the high-quality engine, then the film is
    edited and checked again. Draft takes stay in the project; a shot whose new take fails keeps nothing silently —
    the usual retries and stops apply."""
    doc = projects.get(pid)
    prod = doc.get("production") or {}
    opts = prod.get("options") or {}
    if not opts.get("draft"):
        raise ValueError("ההפקה הזו לא הופקה במצב טיוטה")
    if prod.get("active"):
        raise ValueError("ההפקה עוד רצה — אפשר לשדרג אחרי שהטיוטה מוכנה")
    ids = {s["id"] for s in doc["shots"] if s["id"] in set(shot_ids) and not s.get("reuse_of")}
    if not ids:
        raise ValueError("לא סומנו שוטים לשדרוג")
    q = opts.get("quality_engine") or "comfyui"
    if q == "comfyui":
        wid = opts.get("workflow_id") or doc.get("workflow_id")
        if not wid or not db.q1("SELECT id FROM workflows WHERE id=?", (wid,)):
            raise ValueError("ה־workflow של המנוע האיכותי כבר לא קיים — ייבא אותו שוב במסך ״חיבורים״")
        if not comfy.test_connection()["ok"] and not comfylaunch.can_launch():
            raise ValueError("ComfyUI לא זמין כרגע, אז אי אפשר לשדרג")
    if q == "ltx" or q not in ENGINES:
        raise ValueError("אין מנוע איכותי לשדרוג")
    sj = _shot_jobs(pid)
    # an image-to-video engine needs a starting frame; the draft skipped them, so make them now (chosen shots only)
    need_frames = False
    look = prod.get("look") or {}
    if q == "comfyui" and look.get("engine"):
        wf_row = db.q1("SELECT data FROM workflows WHERE id=?", (opts.get("workflow_id") or doc.get("workflow_id"),))
        need_frames = bool(((db.jload(wf_row["data"], {}) if wf_row else {}).get("video") or {}).get("needs_image"))
    have = {s["id"] for s in doc["shots"] if s.get("start_frame")}
    need_frames = need_frames and bool(ids - have)

    def mut(d):
        approvals.reset(pid, ["takes_review", "roughcut", "missing_take"])
        p = d["production"]
        base = p.setdefault("retry_base", {})
        for s in d["shots"]:
            if s["id"] in ids or s.get("reuse_of") in ids:
                s["draft_take"] = s.get("selected_take")
                s["selected_take"] = None
                s["upgrade"] = True
                base[s["id"]] = sum(max(1, int(j.get("attempts") or 1)) for j in sj.get(s["id"], [])
                                    if not j["params"].get("ab"))
        if need_frames:
            p["look"] = {**look, "phase": 1, "jobs": []}
            _set_step(d, "look", "active", f"פריים פתיחה ל־{len(ids - have)} שוטים לפני השדרוג")
        p.update({"active": True, "engine": q, "engine_label": ENGINES[q]["label"],
                  "stage": "look" if need_frames else "rendering",
                  "proves_he": ENGINES[q]["proves_he"], "workflow_id": opts.get("workflow_id") or d.get("workflow_id"),
                  "upgrade": {"shots": sorted(ids), "at": db.now(), "from": prod.get("engine")}})
        for k in ("preview_job", "final_job", "halted"):
            p.pop(k, None)
        for st in p.get("steps") or []:
            if st["key"] in ("rendering", "takes_review", "edit", "roughcut", "final", "delivered"):
                st["status"] = "pending"
                st.pop("detail", None)
        _set_step(d, "rendering", "pending" if need_frames else "active", f"משדרג {len(ids)} שוטים לאיכות גבוהה")
        p.setdefault("notes", []).append(f"שדרוג לאיכות גבוהה: {len(ids)} שוטים ב{ENGINES[q]['label']}")
    projects.mutate(pid, mut, "שדרוג שוטים מטיוטה", "user")
    security.audit("user", "production.upgrade", pid, {"shots": sorted(ids), "engine": q})
    advance(pid)
    return projects.get(pid)["production"]


def resume(pid: str) -> None:
    def mut(d):
        d["production"]["active"] = True
        d["production"].pop("halted", None)
        stg = d["production"]["stage"]
        if stg == "edit":
            d["production"].pop("preview_job", None)
        if stg == "final":
            d["production"].pop("final_job", None)
        if stg == "test":
            tj = d["production"].get("test_job")
            if tj and (jobs.get(tj) or {}).get("status") in ("failed", "cancelled"):
                d["production"].pop("test_job", None)
        if stg == "rendering":
            # allow a fresh set of attempts only for shots that still have no usable take
            base = d["production"].setdefault("retry_base", {})
            sj = _shot_jobs(pid)
            for s in d["shots"]:
                if not _usable(d, s):
                    base[s["id"]] = sum(max(1, int(j.get("attempts") or 1)) for j in sj.get(s["id"], [])
                                        if not j["params"].get("ab"))
        _set_step(d, stg, "active", "ממשיך מהשלב האחרון")
    projects.mutate(pid, mut, "המשך הפקה", "user")
    approvals.reset(pid, ["missing_take"])
    advance(pid)


def _after_job(job: Dict[str, Any]) -> None:
    if job.get("project_id"):
        doc = projects.get(job["project_id"])
        if (doc.get("production") or {}).get("active"):
            advance(job["project_id"])


jobs.AFTER_HOOKS.append(_after_job)


def _doubt_list(t: Dict[str, Any]) -> List[str]:
    qc = t.get("qc") or {}
    out = [f"{c.get('name')}: {c.get('detail')}" for c in (qc.get("technical") or {}).get("checks") or []
           if c.get("status") not in ("pass", None)]
    if (qc.get("visual") or {}).get("status") == "needs_review":
        out.append("בדיקה חזותית: " + str((qc.get("visual") or {}).get("note") or "")[:120])
    return out


def _likeness_of(t: Dict[str, Any]) -> float:
    idn = (t.get("qc") or {}).get("identity") or {}
    return float(idn.get("min") or 0) if idn.get("checked") else 0.0


def _doubts(t: Dict[str, Any]) -> int:
    return len(_doubt_list(t))


def _auto_accept(pid: str, shot_id: str, take: Dict[str, Any], max_att: int) -> None:
    why = "; ".join(_doubt_list(take)[:3])
    note = (f"{shot_id}: אחרי {max_att} ניסיונות אף טייק לא עבר בקרה נקייה — נבחר אוטומטית הטוב מבין הטייקים "
            f"שדרשו בדיקה ({take['id']})" + (f". הסיבה: {why}" if why else ""))

    def mut(d):
        for t in d["takes"]:
            if t["id"] == take["id"]:
                t["auto_accepted"] = True
                t["auto_note"] = note
        for sh in d["shots"]:
            if sh["id"] == shot_id and not sh.get("locked"):
                sh["selected_take"] = take["id"]
        d["production"].setdefault("notes", []).append(note)
    projects.mutate(pid, mut, f"בחירה אוטומטית של טייק ל־{shot_id}", "agent:qc")
    security.audit("standing_rule", "take.auto_accept", take["id"], {"shot": shot_id})


def approve_review_takes(pid: str, approval: Dict[str, Any]) -> List[str]:
    """User approved a 'missing_take' decision: mark the takes that needed human review as
    manually approved and select them (locked shots keep their selection)."""
    ids = [t for m in (approval.get("payload") or {}).get("missing", []) for t in (m.get("takes") or [])]
    done: List[str] = []

    def mut(d):
        for s in d["shots"]:
            cands = [t for t in d["takes"] if t["id"] in ids and t["shot_id"] == s["id"]]
            if not cands:
                continue
            for t in cands:
                t["user_approved"] = True
            if not s.get("locked") and not _usable(d, s):
                s["selected_take"] = cands[-1]["id"]
            done.append(s["id"])
    projects.mutate(pid, mut, "אישור ידני של טייקים לבדיקה", "user")
    security.audit("user", "takes.manual_approve", pid, {"takes": ids})
    return done
