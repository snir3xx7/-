"""Free disk space: takes that no shot uses.

Each shot is filmed a few times and only one take goes into the film. A take counts as unused only when
no shot selects it (also not as the draft it was upgraded from), neither it nor its file is mentioned
anywhere else in the project (timeline, alternatives, approvals, exports), it was made by the studio (never
a file the user uploaded), its file is inside the project's takes folder, and the project is not in the
middle of a production. Nothing is deleted outright: the files move to the Trash (on a Mac, the user's own
Trash, from where they can be put back), and only after the user asks for it.
"""
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, db, projects, security


def _trash_dir() -> Path:
    mac = Path(os.path.expanduser("~/.Trash"))
    if mac.is_dir():
        return mac
    d = config.DATA_DIR / "trash"
    d.mkdir(parents=True, exist_ok=True)
    return d


def unused(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    pid = doc["id"]
    if (doc.get("production") or {}).get("active"):
        return []
    # each shot lists every take it ever had ("takes"); that list is history, not use
    shots = [{k: v for k, v in s.items() if k != "takes"} for s in doc.get("shots") or []]
    rest = json.dumps({**{k: v for k, v in doc.items() if k not in ("takes", "assets", "shots")}, "shots": shots},
                      ensure_ascii=False)
    assets = {a["id"]: a for a in doc.get("assets") or []}
    takes_dir = projects.project_dir(pid) / "takes"
    out = []
    for t in doc.get("takes") or []:
        a = assets.get(t.get("asset_id"))
        if not a or a.get("origin") == "upload" or t.get("origin") == "upload":
            continue
        if t["id"] in rest or a["id"] in rest:
            continue
        others = [x for x in doc.get("takes") or [] if x is not t and x.get("asset_id") == a["id"]]
        if others:
            continue
        try:
            p = projects.asset_path(pid, a)
        except security.PathError:
            continue
        if not p.is_file() or p.is_symlink() or not security.is_within(takes_dir, p):
            continue
        out.append({"take_id": t["id"], "asset_id": a["id"], "shot_id": t.get("shot_id"), "path": p,
                    "bytes": p.stat().st_size})
    return out


def scan() -> Dict[str, Any]:
    rows = []
    for p in projects.list_all() + projects.list_all(archived=True):
        doc = projects.get(p["id"])
        u = unused(doc)
        if u:
            rows.append({"id": p["id"], "name": p["name"], "count": len(u), "bytes": sum(x["bytes"] for x in u)})
    rows.sort(key=lambda r: -r["bytes"])
    return {"projects": rows, "count": sum(r["count"] for r in rows), "bytes": sum(r["bytes"] for r in rows),
            "trash": "סל האשפה של המחשב" if Path(os.path.expanduser("~/.Trash")).is_dir() else "studio-data/trash"}


def clean(project_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    trash = _trash_dir()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    moved, size = 0, 0
    ids = project_ids or [r["id"] for r in scan()["projects"]]
    for pid in ids:
        doc = projects.get(pid)
        found = unused(doc)
        if not found:
            continue
        dest = trash / f"אולפן-טייקים-{(doc.get('name') or pid)[:30].replace('/', '_')}-{stamp}"
        dest.mkdir(parents=True, exist_ok=True)
        done = set()
        for u in found:
            try:
                shutil.move(str(u["path"]), str(dest / u["path"].name))
                done.add(u["take_id"])
                moved += 1
                size += u["bytes"]
            except OSError:
                continue
        gone = {u["asset_id"] for u in found if u["take_id"] in done}

        def mut(d):
            d["takes"] = [t for t in d.get("takes") or [] if t["id"] not in done]
            d["assets"] = [a for a in d.get("assets") or [] if a["id"] not in gone]
            for s in d.get("shots") or []:
                if s.get("takes"):
                    s["takes"] = [t for t in s["takes"] if t not in done]
            if not done:
                return False
        projects.mutate(pid, mut, f"ניקוי: {len(done)} טייקים שלא נבחרו הועברו לפח", "user")
        security.audit("user", "cleanup.takes", pid, {"moved": len(done), "to": str(dest)})
    return {"moved": moved, "bytes": size, "trash": str(trash)}
