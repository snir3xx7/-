"""Approval decisions are stored separately from projects and runs."""
from typing import Any, Dict, List, Optional

from . import db, security


def create(project_id: str, kind: str, title: str, detail: str, payload: Optional[Dict[str, Any]] = None) -> str:
    existing = db.q1("SELECT id FROM approvals WHERE project_id=? AND kind=? AND status='pending'", (project_id, kind))
    if existing:
        db.x("UPDATE approvals SET title=?, detail=?, payload=? WHERE id=?",
             (title, detail, db.jdump(payload or {}), existing["id"]))
        return existing["id"]
    aid = db.new_id("ap_")
    db.x("INSERT INTO approvals(id,project_id,kind,title,detail,payload,status,created) VALUES(?,?,?,?,?,?,?,?)",
         (aid, project_id, kind, title, detail, db.jdump(payload or {}), "pending", db.now()))
    return aid


def latest(project_id: str, kind: str) -> Optional[Dict[str, Any]]:
    r = db.q1("SELECT * FROM approvals WHERE project_id=? AND kind=? ORDER BY created DESC LIMIT 1", (project_id, kind))
    if r:
        r["payload"] = db.jload(r["payload"], {})
    return r


def status_of(project_id: str, kind: str) -> Optional[str]:
    r = latest(project_id, kind)
    return r["status"] if r else None


def decide(aid: str, approve: bool, note: str = "") -> Dict[str, Any]:
    r = db.q1("SELECT * FROM approvals WHERE id=?", (aid,))
    if not r:
        raise KeyError(aid)
    if r["status"] != "pending":
        raise ValueError("ההחלטה כבר התקבלה")
    db.x("UPDATE approvals SET status=?, decided=?, decision_note=? WHERE id=?",
         ("approved" if approve else "rejected", db.now(), note, aid))
    security.audit("user", "approval." + ("approve" if approve else "reject"), aid, {"kind": r["kind"]})
    r = db.q1("SELECT * FROM approvals WHERE id=?", (aid,))
    r["payload"] = db.jload(r["payload"], {})
    return r


def list_for(project_id: Optional[str] = None, status: Optional[str] = None) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM approvals WHERE 1=1"
    args: List[Any] = []
    if project_id:
        sql += " AND project_id=?"
        args.append(project_id)
    if status:
        sql += " AND status=?"
        args.append(status)
    rows = db.q(sql + " ORDER BY created DESC LIMIT 300", args)
    for r in rows:
        r["payload"] = db.jload(r["payload"], {})
    return rows


def reset(project_id: str, kinds: List[str]) -> None:
    for k in kinds:
        db.x("UPDATE approvals SET status='superseded' WHERE project_id=? AND kind=? AND status='pending'",
             (project_id, k))
