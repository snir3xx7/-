"""Project documents, version history, locks and timing validation.

A project is one JSON document (brief, script, characters, scenes, shots,
references, assets, takes, music map, timeline, production state) plus a
folder on disk for its media. Every saved change creates a version that can
be restored. Locked items cannot be changed until they are unlocked.
"""
import copy
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config, db, security


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


SUBDIRS = ["refs", "media", "takes", "stills", "renders", "exports", "analysis", "workflows", "thumbs", "audio", "look"]


def project_dir(pid: str) -> Path:
    return security.safe_join(config.PROJECTS_DIR, pid)


def empty_doc(pid: str, name: str) -> Dict[str, Any]:
    return {
        "id": pid, "name": name, "schema": 1,
        "brief": {"title": name, "concept": "", "logline": "", "audience": "", "tone": "", "aspect": "16:9",
                  "resolution": "1920x1080", "fps": 24, "duration": 20, "constraints": [], "deliverables": [],
                  "schedule": "", "assumptions": [], "source": "user"},
        "script": {"structure": "", "narration": "", "dialogue": "", "text": "", "source": "user"},
        "characters": [], "scenes": [], "shots": [], "continuity": [], "lookbook": [], "references": [], "assets": [],
        "takes": [], "music": None, "timeline": None, "exports": [],
        "production": {"stage": "idle", "steps": [], "budget": None, "notes": []},
        "approval_mode": config.load_settings().get("approval_mode", "concept_test_roughcut"),
    }


def create(name: str) -> Dict[str, Any]:
    pid = db.new_id("p_")
    d = project_dir(pid)
    for s in SUBDIRS:
        (d / s).mkdir(parents=True, exist_ok=True)
    doc = empty_doc(pid, name)
    t = db.now()
    db.x("INSERT INTO projects(id,name,created,updated,doc,version) VALUES(?,?,?,?,?,1)",
         (pid, name, t, t, db.jdump(doc)))
    db.x("INSERT INTO versions(project_id,version,label,author,created,doc) VALUES(?,?,?,?,?,?)",
         (pid, 1, "יצירת פרויקט", "user", t, db.jdump(doc)))
    security.audit("user", "project.create", pid, {"name": name})
    return get(pid)


def list_all(archived: bool = False) -> List[Dict[str, Any]]:
    rows = db.q("SELECT id,name,created,updated,version,archived FROM projects WHERE archived=? ORDER BY updated DESC",
                (1 if archived else 0,))
    return rows


def set_archived(pid: str, archived: bool) -> None:
    """Hide a project from the lists (or bring it back). Nothing is deleted: the files and versions stay."""
    if not db.q1("SELECT id FROM projects WHERE id=?", (pid,)):
        raise NotFound(pid)
    db.x("UPDATE projects SET archived=? WHERE id=?", (1 if archived else 0, pid))
    security.audit("user", "project.archive" if archived else "project.unarchive", pid)


def get(pid: str) -> Dict[str, Any]:
    r = db.q1("SELECT * FROM projects WHERE id=?", (pid,))
    if not r:
        raise NotFound(pid)
    doc = json.loads(r["doc"])
    doc["_version"] = r["version"]
    doc["_updated"] = r["updated"]
    return doc


def save(pid: str, doc: Dict[str, Any], label: str, author: str = "user",
         base_version: Optional[int] = None) -> Dict[str, Any]:
    with db._write_lock:
        cur = db.q1("SELECT version FROM projects WHERE id=?", (pid,))
        if not cur:
            raise NotFound(pid)
        if base_version is not None and int(base_version) != cur["version"]:
            raise Conflict(f"הפרויקט השתנה בינתיים (גרסה {cur['version']}). רענן ונסה שוב.")
        doc = {k: v for k, v in doc.items() if not k.startswith("_")}
        recompute_timing(doc)
        v = cur["version"] + 1
        t = db.now()
        db.x("UPDATE projects SET doc=?, version=?, updated=?, name=? WHERE id=?",
             (db.jdump(doc), v, t, doc.get("name") or doc["brief"].get("title") or "ללא שם", pid))
        db.x("INSERT INTO versions(project_id,version,label,author,created,doc) VALUES(?,?,?,?,?,?)",
             (pid, v, label, author, t, db.jdump(doc)))
        if v % PRUNE_EVERY == 0:
            prune_versions(pid)
    return get(pid)


# Every save stores a full copy of the project; a long song production makes thousands. Keep the recent ones,
# and from older ones only those worth going back to.
KEEP_RECENT = 50
PRUNE_EVERY = 20
KEEP_EVERY_NTH = 25
MILESTONE_WORDS = ("יצירת פרויקט", "מסירה", "נמסר", "רנדר סופי", "תוכנית", "תכנית", "תסריט", "בריף", "שחזור",
                   "מפת בימוי", "שדרוג שוטים")


def keep_version(row: Dict[str, Any], newest: int) -> bool:
    v = int(row["version"])
    if v > newest - KEEP_RECENT or v == 1 or v % KEEP_EVERY_NTH == 0:
        return True
    if (row.get("author") or "") == "user":
        return True
    label = row.get("label") or ""
    return any(w in label for w in MILESTONE_WORDS)


def prune_versions(pid: str) -> int:
    """Drop old automatic snapshots. Returns how many were removed."""
    rows = db.q("SELECT version,label,author FROM versions WHERE project_id=?", (pid,))
    if not rows:
        return 0
    newest = max(int(r["version"]) for r in rows)
    drop = [int(r["version"]) for r in rows if not keep_version(r, newest)]
    for i in range(0, len(drop), 500):
        part = drop[i:i + 500]
        db.x(f"DELETE FROM versions WHERE project_id=? AND version IN ({','.join('?' * len(part))})", (pid, *part))
    return len(drop)


def versions(pid: str) -> List[Dict[str, Any]]:
    return db.q("SELECT version,label,author,created FROM versions WHERE project_id=? ORDER BY version DESC", (pid,))


def version_doc(pid: str, v: int) -> Dict[str, Any]:
    r = db.q1("SELECT doc FROM versions WHERE project_id=? AND version=?", (pid, v))
    if not r:
        raise NotFound(f"גרסה {v}")
    return json.loads(r["doc"])


def restore(pid: str, v: int) -> Dict[str, Any]:
    old = version_doc(pid, v)
    cur = get(pid)
    # media records (assets/takes) are never dropped by a restore: the files exist on disk
    keep_assets = {a["id"]: a for a in cur.get("assets", [])}
    for a in old.get("assets", []):
        keep_assets.setdefault(a["id"], a)
    old["assets"] = list(keep_assets.values())
    keep_takes = {t["id"]: t for t in cur.get("takes", [])}
    for t in old.get("takes", []):
        keep_takes.setdefault(t["id"], t)
    old["takes"] = list(keep_takes.values())
    return save(pid, old, f"שחזור לגרסה {v}", "user")


def diff_summary(a: Dict[str, Any], b: Dict[str, Any]) -> List[str]:
    out = []
    for key in ("brief", "script", "music", "timeline", "continuity"):
        if a.get(key) != b.get(key):
            out.append(key)
    for coll in ("characters", "scenes", "shots", "references", "takes", "assets"):
        am = {x["id"]: x for x in a.get(coll) or []}
        bm = {x["id"]: x for x in b.get(coll) or []}
        for k in bm:
            if k not in am:
                out.append(f"{coll}:{k} נוסף")
            elif am[k] != bm[k]:
                out.append(f"{coll}:{k} שונה")
        for k in am:
            if k not in bm:
                out.append(f"{coll}:{k} הוסר")
    return out


# ---------------------------------------------------------------- shots & locks

SHOT_FIELDS = {"composition", "frame_size", "angle", "camera_move", "lighting", "character_ids", "action",
               "action_en", "audio", "source_assets", "start_frame", "end_frame", "model_target", "status", "duration",
               "priority", "ref_ids", "notes", "scene_id", "title", "selected_take", "selection_reason",
               "must_include_asset", "transition_in", "reframe_x", "source_in"}


def find(doc: Dict[str, Any], coll: str, item_id: str) -> Dict[str, Any]:
    for it in doc.get(coll) or []:
        if it.get("id") == item_id:
            return it
    raise NotFound(f"{coll}/{item_id}")


def shot_by_number(doc: Dict[str, Any], n: int) -> Optional[Dict[str, Any]]:
    for s in doc.get("shots", []):
        if s.get("n") == n:
            return s
    return None


def update_item(doc: Dict[str, Any], coll: str, item_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    it = find(doc, coll, item_id)
    only_lock = set(patch.keys()) <= {"locked"}
    if it.get("locked") and not only_lock:
        raise Conflict(f"הפריט {item_id} נעול. בטל נעילה כדי לשנות.")
    if coll == "shots":
        bad = set(patch) - SHOT_FIELDS - {"locked", "prompt"}
        if bad:
            raise ValueError("שדות לא מוכרים: " + ", ".join(sorted(bad)))
        if "duration" in patch:
            d = float(patch["duration"])
            if not (0.2 <= d <= 600):
                raise ValueError("משך שוט חייב להיות בין 0.2 ל־600 שניות")
            patch["duration"] = round(d, 3)
        if "source_assets" in patch:
            ids = patch["source_assets"] or []
            known = {a["id"] for a in doc.get("assets") or []}
            if not isinstance(ids, list) or any(not isinstance(x, str) or x not in known for x in ids):
                raise ValueError("חומר מקור: רק קבצים שקיימים בפרויקט")
            patch["source_assets"] = ids[:8]
        if "source_in" in patch:
            v = float(patch["source_in"] or 0)
            if not (0 <= v <= 36000):
                raise ValueError("נקודת התחלה בחומר המקור לא תקינה")
            patch["source_in"] = round(v, 3)
    it.update(patch)
    return it


def recompute_timing(doc: Dict[str, Any]) -> None:
    """Shots run back to back in order. Start/end are derived from durations."""
    t = 0.0
    shots = doc.get("shots") or []
    shots.sort(key=lambda s: s.get("order", s.get("n", 0)))
    for s in shots:
        s["start"] = round(t, 3)
        d = float(s.get("duration") or 0)
        s["end"] = round(t + d, 3)
        t += d
    doc["planned_duration"] = round(t, 3)


def timing_report(doc: Dict[str, Any]) -> Dict[str, Any]:
    shots = sorted(doc.get("shots") or [], key=lambda s: s.get("start", 0))
    issues = []
    for a, b in zip(shots, shots[1:]):
        gap = round(b["start"] - a["end"], 3)
        if gap > 0.001:
            issues.append({"kind": "gap", "between": [a["id"], b["id"]], "seconds": gap})
        elif gap < -0.001:
            issues.append({"kind": "overlap", "between": [a["id"], b["id"]], "seconds": -gap})
    target = float(doc.get("brief", {}).get("duration") or 0)
    total = round(sum(float(s.get("duration") or 0) for s in shots), 3)
    music = doc.get("music") or {}
    mdur = (music.get("analysis") or {}).get("duration")
    if mdur:
        target = mdur
    return {"total": total, "target": target, "diff": round(total - target, 3) if target else None,
            "issues": issues, "ok": not issues and (not target or abs(total - target) < 0.05)}


def assets_dir(pid: str, sub: str) -> Path:
    if sub not in SUBDIRS:
        raise security.PathError("תיקייה לא מוכרת")
    p = project_dir(pid) / sub
    p.mkdir(parents=True, exist_ok=True)
    return p


def asset_path(pid: str, asset: Dict[str, Any]) -> Path:
    return security.safe_join(project_dir(pid), asset["path"])


def add_asset(doc: Dict[str, Any], rel_path: str, kind: str, filename: str, origin: str, meta: Dict[str, Any],
              label: str = "") -> Dict[str, Any]:
    a = {"id": db.new_id("a_"), "path": rel_path, "type": kind, "filename": filename, "origin": origin,
         "meta": meta, "label": label, "created": db.now()}
    doc.setdefault("assets", []).append(a)
    return a


def backup_zip(pid: str) -> Path:
    doc = get(pid)
    d = project_dir(pid)
    (d / "project.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), "utf-8")
    out_dir = assets_dir(pid, "exports")
    base = out_dir / f"backup-{pid}-v{doc['_version']}"
    # archive everything except earlier backups
    tmp = config.DATA_DIR / "tmp-backup" / pid
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(d, tmp, ignore=shutil.ignore_patterns("backup-*.zip"), symlinks=False)
    path = shutil.make_archive(str(base), "zip", root_dir=str(tmp))
    shutil.rmtree(tmp, ignore_errors=True)
    return Path(path)


def clone_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    return copy.deepcopy({k: v for k, v in doc.items() if not k.startswith("_")})


import threading as _threading

_mut_locks: Dict[str, Any] = {}
_mut_guard = _threading.Lock()


def project_lock(pid: str):
    with _mut_guard:
        if pid not in _mut_locks:
            _mut_locks[pid] = _threading.RLock()
        return _mut_locks[pid]


def mutate(pid: str, fn, label: str, author: str = "user") -> Dict[str, Any]:
    """Read-modify-write under a per-project lock (used by background jobs)."""
    with project_lock(pid):
        doc = clone_doc(get(pid))
        res = fn(doc)
        if res is False:
            return get(pid)
        return save(pid, doc, label, author)
