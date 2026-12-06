"""SQLite storage. Projects, versions, runs, approvals, outputs, templates
and audit logs are kept in separate tables; connection settings live in a
separate JSON file (config.py)."""
import json
import sqlite3
import threading
import time
import uuid
from typing import Any, Dict, Iterable, List, Optional

from . import config

_local = threading.local()
_write_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL, updated REAL,
  doc TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, archived INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, version INTEGER, label TEXT,
  author TEXT, created REAL, doc TEXT
);
CREATE INDEX IF NOT EXISTS ix_versions_project ON versions(project_id, version);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, role TEXT, text TEXT,
  meta TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, project_id TEXT, type TEXT, title TEXT, status TEXT,
  params TEXT, result TEXT, log TEXT DEFAULT '', attempts INTEGER DEFAULT 0,
  max_attempts INTEGER DEFAULT 3, heavy INTEGER DEFAULT 0, priority INTEGER DEFAULT 5,
  ord REAL, created REAL, started REAL, finished REAL, external_id TEXT,
  error_kind TEXT, error TEXT, depends_on TEXT DEFAULT '[]', cancel_requested INTEGER DEFAULT 0,
  batch_id TEXT, run_id TEXT
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, project_id TEXT, kind TEXT, request TEXT, status TEXT,
  plan TEXT, created REAL, finished REAL, summary TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, run_id TEXT, project_id TEXT, agent_id TEXT, title TEXT, status TEXT,
  depends_on TEXT, input TEXT, output TEXT, source TEXT, log TEXT DEFAULT '', depth INTEGER DEFAULT 0,
  created REAL, started REAL, finished REAL, error TEXT, calls INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS handoffs (
  id TEXT PRIMARY KEY, run_id TEXT, project_id TEXT, from_agent TEXT, to_agent TEXT,
  files TEXT, doc_version INTEGER, status TEXT, created REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, project_id TEXT, kind TEXT, title TEXT, detail TEXT, payload TEXT,
  status TEXT, created REAL, decided REAL, decision_note TEXT
);
CREATE TABLE IF NOT EXISTS outputs (
  id TEXT PRIMARY KEY, project_id TEXT, kind TEXT, path TEXT, label TEXT, meta TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS templates (
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, body TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY, data TEXT, builtin INTEGER DEFAULT 0, updated REAL
);
CREATE TABLE IF NOT EXISTS skills (
  id TEXT PRIMARY KEY, data TEXT, state TEXT, updated REAL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT, target TEXT,
  detail TEXT, ok INTEGER
);
CREATE TABLE IF NOT EXISTS rates (
  kind TEXT PRIMARY KEY, value REAL, n INTEGER, updated REAL
);
CREATE TABLE IF NOT EXISTS workflows (
  id TEXT PRIMARY KEY, name TEXT, data TEXT, created REAL
);
"""


def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(str(config.DB_PATH), timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        _local.conn = c
    return c


def init() -> None:
    config.ensure_dirs()
    with _write_lock:
        conn().executescript(SCHEMA)
        conn().commit()


def now() -> float:
    return time.time()


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:12]


def q(sql: str, args: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    cur = conn().execute(sql, tuple(args))
    return [dict(r) for r in cur.fetchall()]


def q1(sql: str, args: Iterable[Any] = ()) -> Optional[Dict[str, Any]]:
    rows = q(sql, args)
    return rows[0] if rows else None


def x(sql: str, args: Iterable[Any] = ()) -> int:
    with _write_lock:
        cur = conn().execute(sql, tuple(args))
        conn().commit()
        return cur.lastrowid or 0


def jdump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def jload(s: Optional[str], default: Any = None) -> Any:
    if not s:
        return default
    try:
        return json.loads(s)
    except Exception:
        return default
