"""Persistent job queue with one heavy job at a time by default.

* Jobs survive browser close and server restart (SQLite).
* A job that already succeeded is never run again.
* After a restart, a job that was running is resumed: jobs that hold an
  external id (e.g. a ComfyUI prompt_id) re-attach to it instead of
  resubmitting; local FFmpeg steps that were cut off are run again (they
  produced no output).
* Retry re-runs only the failed job; dependents wait until it succeeds.
* No progress percentages are invented: status + readable log only.
"""
import threading
import time
import traceback
from typing import Any, Callable, Dict, List, Optional

from . import config, db, security, tools

HANDLERS: Dict[str, Callable[[Dict[str, Any], "Ctx"], Dict[str, Any]]] = {}
AFTER_HOOKS: List[Callable[[Dict[str, Any]], None]] = []

ACTIVE = ("running",)
TERMINAL = ("succeeded", "failed", "cancelled")


def handler(name: str):
    def deco(fn):
        HANDLERS[name] = fn
        return fn
    return deco


class Ctx:
    def __init__(self, job: Dict[str, Any]):
        self.job = job
        self.id = job["id"]

    def log(self, line: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        db.x("UPDATE jobs SET log = COALESCE(log,'') || ? WHERE id=?", (f"[{stamp}] {line}\n", self.id))

    def cancelled(self) -> bool:
        r = db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (self.id,))
        return bool(r and r["cancel_requested"])

    def set_external(self, ext: str) -> None:
        db.x("UPDATE jobs SET external_id=? WHERE id=?", (ext, self.id))
        self.job["external_id"] = ext

    def clear_external(self) -> None:
        """Forget the engine's id, so the next attempt sends the work again instead of re-attaching to a dead one."""
        db.x("UPDATE jobs SET external_id=NULL WHERE id=?", (self.id,))
        self.job["external_id"] = None

    def set_partial(self, data: Dict[str, Any]) -> None:
        cur = db.jload((db.q1("SELECT result FROM jobs WHERE id=?", (self.id,)) or {}).get("result"), {}) or {}
        cur.update(data)
        db.x("UPDATE jobs SET result=? WHERE id=?", (db.jdump(cur), self.id))


def enqueue(project_id: Optional[str], type_: str, title: str, params: Dict[str, Any], *, heavy: bool = False,
            priority: int = 5, depends_on: Optional[List[str]] = None, batch_id: Optional[str] = None,
            max_attempts: Optional[int] = None, run_id: Optional[str] = None) -> str:
    if type_ not in HANDLERS:
        raise ValueError(f"סוג עבודה לא מוכר: {type_}")
    jid = db.new_id("j_")
    s = config.load_settings()["queue"]
    db.x("INSERT INTO jobs(id,project_id,type,title,status,params,result,attempts,max_attempts,heavy,priority,ord,"
         "created,depends_on,batch_id,run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (jid, project_id, type_, title, "queued", db.jdump(params), db.jdump({}), 0,
          int(max_attempts or s.get("max_attempts") or 3), 1 if heavy else 0, priority, time.time(), time.time(),
          db.jdump(depends_on or []), batch_id, run_id))
    security.audit("queue", "job.enqueue", jid, {"type": type_, "title": title})
    return jid


def get(jid: str) -> Optional[Dict[str, Any]]:
    r = db.q1("SELECT * FROM jobs WHERE id=?", (jid,))
    return _decode(r) if r else None


def _decode(r: Dict[str, Any]) -> Dict[str, Any]:
    r = dict(r)
    r["params"] = db.jload(r.get("params"), {})
    r["result"] = db.jload(r.get("result"), {})
    r["depends_on"] = db.jload(r.get("depends_on"), [])
    return r


def list_jobs(project_id: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]:
    if project_id:
        rows = db.q("SELECT * FROM jobs WHERE project_id=? ORDER BY priority, ord LIMIT ?", (project_id, limit))
    else:
        rows = db.q("SELECT * FROM jobs ORDER BY priority, ord LIMIT ?", (limit,))
    return [_decode(r) for r in rows]


def cancel(jid: str) -> Dict[str, Any]:
    j = get(jid)
    if not j:
        raise KeyError(jid)
    if j["status"] in ("queued", "held", "blocked"):
        db.x("UPDATE jobs SET status='cancelled', finished=? WHERE id=?", (time.time(), jid))
    elif j["status"] == "running":
        db.x("UPDATE jobs SET cancel_requested=1 WHERE id=?", (jid,))
        tools.kill(jid)
    security.audit("user", "job.cancel", jid)
    return get(jid)


def retry(jid: str) -> Dict[str, Any]:
    j = get(jid)
    if not j or j["status"] not in ("failed", "cancelled"):
        raise ValueError("אפשר לנסות שוב רק עבודה שנכשלה או בוטלה")
    extra = 1 if j["attempts"] >= j["max_attempts"] else 0
    db.x("UPDATE jobs SET status='queued', error=NULL, error_kind=NULL, cancel_requested=0, finished=NULL, "
         "max_attempts=max_attempts+? WHERE id=?", (extra, jid))
    Ctx(j).log("ניסיון חוזר לשלב זה בלבד (בקשת משתמש)")
    security.audit("user", "job.retry", jid)
    return get(jid)


def hold(jid: str, on: bool) -> Dict[str, Any]:
    j = get(jid)
    if on and j["status"] == "queued":
        db.x("UPDATE jobs SET status='held' WHERE id=?", (jid,))
    elif not on and j["status"] == "held":
        db.x("UPDATE jobs SET status='queued' WHERE id=?", (jid,))
    return get(jid)


def move(jid: str, direction: int) -> None:
    j = get(jid)
    rows = db.q("SELECT id, ord FROM jobs WHERE status IN ('queued','held') AND priority=? ORDER BY ord",
                (j["priority"],))
    ids = [r["id"] for r in rows]
    if jid not in ids:
        return
    i = ids.index(jid)
    k = i + (1 if direction > 0 else -1)
    if 0 <= k < len(ids):
        a, b = rows[i]["ord"], rows[k]["ord"]
        db.x("UPDATE jobs SET ord=? WHERE id=?", (b, ids[i]))
        db.x("UPDATE jobs SET ord=? WHERE id=?", (a, ids[k]))


def set_paused(paused: bool) -> None:
    config.save_settings({"queue": {"paused": bool(paused)}})
    security.audit("user", "queue.pause" if paused else "queue.resume", "")


# ---------------------------------------------------------------- worker

# local renders that load a large model: a loaded chat model is unloaded first (see llm.free_memory)
MEMORY_HEAVY = {"render_take", "look_image"}


class Worker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._threads: Dict[str, threading.Thread] = {}
        self._lock = threading.Lock()
        self.thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self.recover()
        self.thread = threading.Thread(target=self._loop, name="job-worker", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()

    def recover(self) -> None:
        for r in db.q("SELECT * FROM jobs WHERE status='running'"):
            j = _decode(r)
            note = ("השרת הופעל מחדש — מתחבר מחדש לעבודה הקיימת (מזהה חיצוני "
                    f"{j['external_id']}), ללא שליחה חוזרת") if j.get("external_id") else \
                "השרת נעצר באמצע שלב מקומי שלא הסתיים — השלב הזה בלבד ירוץ שוב"
            db.x("UPDATE jobs SET status='queued', cancel_requested=0 WHERE id=?", (j["id"],))
            Ctx(j).log(note)

    def _deps_state(self, j: Dict[str, Any]) -> str:
        deps = j["depends_on"]
        if not deps:
            return "ok"
        rows = db.q(f"SELECT status FROM jobs WHERE id IN ({','.join('?' * len(deps))})", deps)
        st = [r["status"] for r in rows]
        if any(s in ("failed", "cancelled") for s in st):
            return "blocked"
        if all(s == "succeeded" for s in st) and len(st) == len(deps):
            return "ok"
        return "wait"

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                traceback.print_exc()
            self._stop.wait(0.4)

    def tick(self) -> None:
        s = config.load_settings()["queue"]
        with self._lock:
            self._threads = {k: t for k, t in self._threads.items() if t.is_alive()}
        # unblock jobs whose dependencies were retried
        for r in db.q("SELECT * FROM jobs WHERE status='blocked'"):
            if self._deps_state(_decode(r)) != "blocked":
                db.x("UPDATE jobs SET status='queued' WHERE id=?", (r["id"],))
        if s.get("paused"):
            return
        running = db.q("SELECT id, heavy FROM jobs WHERE status='running'")
        heavy_running = sum(1 for r in running if r["heavy"])
        light_running = sum(1 for r in running if not r["heavy"])
        for r in db.q("SELECT * FROM jobs WHERE status='queued' ORDER BY priority, ord"):
            j = _decode(r)
            if j["heavy"] and heavy_running >= int(s.get("heavy_concurrency") or 1):
                continue
            if not j["heavy"] and light_running >= int(s.get("light_concurrency") or 2):
                continue
            ds = self._deps_state(j)
            if ds == "blocked":
                db.x("UPDATE jobs SET status='blocked' WHERE id=?", (j["id"],))
                Ctx(j).log("ממתין: שלב קודם נכשל או בוטל")
                continue
            if ds == "wait":
                continue
            db.x("UPDATE jobs SET status='running', started=?, attempts=attempts+1 WHERE id=? AND status='queued'",
                 (time.time(), j["id"]))
            if j["heavy"]:
                heavy_running += 1
            else:
                light_running += 1
            t = threading.Thread(target=self._run, args=(j["id"],), daemon=True)
            with self._lock:
                self._threads[j["id"]] = t
            t.start()

    def _run(self, jid: str) -> None:
        j = get(jid)
        ctx = Ctx(j)
        fn = HANDLERS[j["type"]]
        ctx.log(f"התחלה (ניסיון {j['attempts']}/{j['max_attempts']})")
        turn = j["heavy"] and j["type"] in MEMORY_HEAVY and (j.get("params") or {}).get("engine") not in ("demo", None)
        if turn:
            from . import coord
            w0 = time.time()
            # the user's AI studio renders: take turns, and say so on the timeline while waiting
            waited = coord.wait_turn(ctx.log, ctx.cancelled, on_wait=lambda b: ctx.set_partial(
                {"turn_wait": {"start": w0, "what": str(b.get("what") or "")[:80]}}))
            if waited > 5:
                tw = (db.jload((db.q1("SELECT result FROM jobs WHERE id=?", (jid,)) or {}).get("result"), {}) or {}) \
                    .get("turn_wait") or {}
                ctx.set_partial({"turn_wait": {"start": w0, "end": time.time(), "what": tw.get("what", "")}})
            coord.mark(j.get("title") or j["type"])
            try:
                from . import llm
                llm.free_memory(ctx.log)
                if (j.get("params") or {}).get("engine") != "h3":
                    from . import h3_adapter   # H3 holds ~26GB while loaded: out before another big model
                    h3_adapter.unload(ctx.log)
            except Exception:  # noqa: BLE001 — freeing memory is a courtesy; the job runs either way
                pass
        try:
            res = fn(j, ctx) or {}
            prev = get(jid)["result"] or {}
            prev.update(res)
            db.x("UPDATE jobs SET status='succeeded', result=?, finished=?, error=NULL, error_kind=NULL WHERE id=?",
                 (db.jdump(prev), time.time(), jid))
            ctx.log("הסתיים בהצלחה")
        except tools.Cancelled:
            db.x("UPDATE jobs SET status='cancelled', finished=? WHERE id=?", (time.time(), jid))
            ctx.log("בוטל")
        except Exception as e:  # noqa: BLE001
            kind = getattr(e, "kind", "error")
            if kind == "cancelled":
                db.x("UPDATE jobs SET status='cancelled', finished=? WHERE id=?", (time.time(), jid))
                ctx.log("בוטל")
            else:
                cur = get(jid)
                retryable = kind in ("render_failed", "timeout") and cur["attempts"] < cur["max_attempts"]
                ctx.log(f"שגיאה [{kind}]: {e}")
                if retryable and not ctx.cancelled():
                    db.x("UPDATE jobs SET status='queued', error=?, error_kind=? WHERE id=?", (str(e)[:2000], kind, jid))
                    ctx.log("ניסיון חוזר אוטומטי בגבול שנקבע")
                else:
                    db.x("UPDATE jobs SET status='failed', error=?, error_kind=?, finished=? WHERE id=?",
                         (str(e)[:2000], kind, time.time(), jid))
                    if kind not in ("render_failed", "timeout", "unavailable", "tool_missing", "decode_error",
                                    "missing_node", "missing_model", "bad_workflow", "bad_input", "not_configured"):
                        ctx.log(traceback.format_exc()[-1500:])
        finally:
            if turn:
                from . import coord
                coord.clear()
            done = get(jid)
            for hook in AFTER_HOOKS:
                try:
                    hook(done)
                except Exception:
                    traceback.print_exc()


worker = Worker()
