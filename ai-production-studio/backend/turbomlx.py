"""Read-only access to the Turbo MLX app's History, so clips made by hand in
Turbo MLX can be imported into a project as footage. Nothing in the Turbo MLX
folder is changed: files are copied, never moved.
"""
import json
import os
from pathlib import Path
from typing import Any, Dict, List

HISTORY_DIR = Path(os.environ.get("TURBOMLX_HISTORY") or Path.home() / "Library" / "Containers" /
                   "io.github.rinste.TurboMLX" / "Data" / "Library" / "Application Support" / "TurboMLX" / "History")


def history() -> List[Dict[str, Any]]:
    f = HISTORY_DIR / "history.json"
    if not f.is_file():
        return []
    try:
        items = json.loads(f.read_text("utf-8"))
    except Exception:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        name = os.path.basename(str(it.get("fileName") or ""))
        if not name or not (HISTORY_DIR / name).is_file():
            continue
        req = it.get("request") or {}
        out.append({"id": str(it.get("id")), "file": name, "media": it.get("media") or "",
                    "poster": os.path.basename(str(it.get("posterFileName") or "")),
                    "created": it.get("createdAt"), "model": it.get("modelName") or it.get("modelID") or "",
                    "prompt": req.get("prompt") or "", "seed": req.get("seed"), "frames": req.get("frames"),
                    "fps": req.get("fps"), "has_reference": bool(req.get("referenceImage"))})
    return out


def path_of(item: Dict[str, Any]) -> Path:
    p = (HISTORY_DIR / item["file"]).resolve()
    if p.parent != HISTORY_DIR.resolve():
        raise ValueError("bad history path")
    return p
