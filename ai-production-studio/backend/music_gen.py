"""Music made on this computer by ACE-Step 1.5 (through MLX-Serve, the server that already runs H3).

The result is an ordinary audio file in the project: it becomes the project's song only when the project has none,
or when the user asked to replace it. The song it replaces stays in the project's files."""
from typing import Any, Dict

from . import h3_adapter, jobs, media, projects, tools


@jobs.handler("music_generate")
def h_music_generate(job, ctx) -> Dict[str, Any]:
    p = job["params"]
    pid = job["project_id"]
    out = projects.assets_dir(pid, "audio") / f"ACE_{job['id']}.wav"
    if not out.exists():   # a retry after the file was written does not make (and pay time for) another one
        h3_adapter.make_music(p.get("prompt") or "", out, lyrics=p.get("lyrics") or "", duration=float(p.get("duration") or 30),
                              seed=p.get("seed"), log=ctx.log, cancel=ctx.cancelled)
    meta = media.probe(out)
    if not meta.get("duration"):
        raise tools.ToolError("קובץ המוזיקה שנוצר לא נקרא", "render_failed")
    rel = str(out.relative_to(projects.project_dir(pid)))
    made: Dict[str, Any] = {}

    def mut(doc):
        a = next((x for x in doc["assets"] if x["path"] == rel), None)
        if a is None:
            a = projects.add_asset(doc, rel, "audio", out.name, "generated", meta, label="נוצר ב־ACE-Step 1.5 במחשב הזה")
        made["id"] = a["id"]
        if not (doc.get("music") or {}).get("asset_id") or p.get("replace"):
            doc["music"] = {"asset_id": a["id"], "analysis": None, "map": [], "kind": "song"}
            made["is_song"] = True
    projects.mutate(pid, mut, "מוזיקה חדשה (ACE-Step)", "agent:music")
    if made.get("is_song"):
        jobs.enqueue(pid, "analyze_audio", f"ניתוח {out.name}", {"asset_id": made["id"]})
    ctx.log(f"נוצר: {out.name} ({meta['duration']:.1f} שניות)")
    return {"asset_id": made["id"], "is_song": bool(made.get("is_song"))}
