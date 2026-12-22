"""What the agents did and are doing in one production, on one time line, plus how far along it is.

Read-only: built from the agent tasks (planning), the queue jobs (pictures, takes, checks, edit, delivery)
and the production's stage times. Nothing here changes a project."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from . import db, jobs, pipeline, projects

# which agent a queue job belongs to (the job itself is run by the server; the lane says whose work it is)
JOB_AGENT = {
    "look_image": "visual", "look_identity": "visual", "describe_refs": "visual", "animatic": "visual",
    "render_take": "video_operator", "talking_short": "video_operator", "sleep_test": "video_operator",
    "qc_take": "qc",
    "render_preview": "film_editor", "scan_moments": "film_editor",
    "render_film": "delivery",
    "analyze_audio": "sound_editor", "transcribe_lyrics": "sound_editor",
    "analyze_video": "video_analyst", "analyze_reference": "video_analyst",
}
# the order lanes are drawn in: the way the work flows
LANE_ORDER = ["producer", "preprod", "director", "visual", "writer", "prompt_engineer", "reviewer", "sound_editor",
              "video_analyst", "video_operator", "web_generator", "qc", "film_editor", "delivery"]
FALLBACK_NAMES = {"producer": "מפיק ראשי", "reviewer": "בודק דרישות", "video_operator": "מפעיל וידאו",
                  "qc": "בקר איכות", "web_generator": "סוכן אתרים", "film_editor": "עורך קולנועי", "delivery": "אחראי מסירה",
                  "sound_editor": "עורך סאונד", "video_analyst": "אנליסט וידאו", "visual": "מעצב חזותי"}
STATUS = {"queued": "queued", "held": "queued", "blocked": "queued", "pending": "queued", "running": "running",
          "succeeded": "done", "done": "done", "failed": "failed", "cancelled": "cancelled", "skipped": "done"}


def _names() -> Dict[str, str]:
    from . import orchestrator
    out = dict(FALLBACK_NAMES)
    for a in orchestrator.list_agents():
        out[a.get("id")] = a.get("name") or a.get("id")
    return out


def progress(doc: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """Percent by time: what was spent so far against what is left (the same estimate as the ETA).
    Waiting for the user's approval does not count as work, so the bar does not creep while it waits."""
    now = now or time.time()
    prod = doc.get("production") or {}
    steps = prod.get("steps") or []
    if not steps:
        return {"percent": 0, "state": "none"}
    delivered = prod.get("stage") == "delivered" or any(s.get("key") == "delivered" and s.get("status") == "done"
                                                       for s in steps)
    started = float(prod.get("started") or now)
    waited = 0.0
    waiting = None
    for s in steps:
        for a, b in s.get("waits") or []:
            waited += max(0.0, b - a)
        if s.get("status") == "waiting":
            waiting = {"label": s.get("label"), "detail": s.get("detail"), "since": s.get("waiting_since")}
            if s.get("waiting_since"):
                waited += max(0.0, now - float(s["waiting_since"]))
    end = max((float(s.get("finished") or 0) for s in steps), default=0.0) if delivered else now
    worked = max(0.0, (end if delivered else now) - started - waited)
    cur = next((s for s in steps if s.get("key") == prod.get("stage")), {})
    base = {"elapsed": round(max(0.0, (end if delivered else now) - started)), "worked": round(worked),
            "waited": round(waited), "stage": prod.get("stage"), "stage_label": cur.get("label"),
            "stage_detail": cur.get("detail"), "started": started, "waiting": waiting,
            "steps_done": len([s for s in steps if s.get("status") == "done"]), "steps_total": len(steps)}
    if delivered:
        return {**base, "percent": 100, "state": "done", "remaining": 0, "finish": end}
    if prod.get("cancelled") or (not prod.get("active") and prod.get("halted")):
        return {**base, "percent": None, "state": "stopped", "remaining": None, "finish": None,
                "why": prod.get("halted") or "בוטל"}
    eta = pipeline.eta(doc["id"], doc) if prod.get("active") else {"sec": 0}
    left = float(eta.get("sec") or 0)
    pct = 100.0 * worked / max(1.0, worked + left)
    # by stages as a floor, so a too-short guess early on never shows less than the stages already done
    pct = max(pct, 100.0 * base["steps_done"] / max(1, len(steps)) * 0.9)
    return {**base, "percent": int(max(1, min(99, pct))), "state": "waiting" if waiting else "running",
            "remaining": round(left), "finish": round(now + left) if not waiting else None,
            "measured": bool(eta.get("measured"))}


def timeline(pid: str) -> Dict[str, Any]:
    doc = projects.get(pid)
    prod = doc.get("production") or {}
    now = time.time()
    since = float(prod.get("started") or 0) - 5 if prod.get("started") else now - 6 * 3600
    names = _names()
    items: List[Dict[str, Any]] = []
    for t in db.q("SELECT id, agent_id, title, status, created, started, finished, error, source FROM tasks "
                  "WHERE project_id=? AND created>=? ORDER BY created", (pid, since)):
        items.append({"id": t["id"], "lane": t["agent_id"], "title": t["title"], "kind": "agent",
                      "status": STATUS.get(t["status"], t["status"]), "start": t["started"] or t["created"],
                      "end": t["finished"], "error": (t["error"] or "")[:200],
                      "how": "מודל מקומי" if t["source"] == "llm" else ("ענן" if str(t["source"] or "").startswith(
                          "cloud") else ("תבנית" if t["source"] == "template" else ""))})
    queued: Dict[str, int] = {}
    for j in jobs.list_jobs(pid, limit=2000):
        if (j.get("created") or 0) < since:
            continue
        lane = JOB_AGENT.get(j["type"], "video_operator")
        st = STATUS.get(j["status"], j["status"])
        if st == "queued":
            queued[lane] = queued.get(lane, 0) + 1
            continue
        if not j.get("started"):
            continue
        tw = (j.get("result") or {}).get("turn_wait") or {}
        if tw.get("start"):
            # the job waited for its turn while the user's AI studio rendered (memory): shown, not counted as work
            items.append({"id": j["id"] + ":turn", "lane": lane, "title": "ממתין שהסטודיו AI יסיים"
                          + (f" ({tw['what']})" if tw.get("what") else ""), "kind": "turn_wait",
                          "status": "waiting" if not tw.get("end") and st == "running" else "done",
                          "start": tw["start"], "end": tw.get("end") or (None if st == "running" else j.get("finished")),
                          "error": "", "shot": (j.get("params") or {}).get("shot_id"), "attempt": j.get("attempts")})
        items.append({"id": j["id"], "lane": lane, "title": j.get("title") or j["type"], "kind": "job",
                      "type": j["type"], "status": st, "start": j["started"], "end": j.get("finished"),
                      "error": (j.get("error") or "")[:200], "shot": (j.get("params") or {}).get("shot_id"),
                      "attempt": j.get("attempts")})
    # the web agent's requests: sent to a site, waiting in its queue, or waiting for the user
    from . import webgen
    web_st = {"pending": "queued", "sent": "running", "queued": "running", "generating": "running",
              "needs_action": "waiting", "failed": "failed", "done": "done", "cancelled": "cancelled"}
    for r in webgen.list_requests(pid):
        if (r.get("created") or 0) < since:
            continue
        st = web_st.get(r["state"], r["state"])
        if st == "queued":
            queued["web_generator"] = queued.get("web_generator", 0) + 1
            continue
        items.append({"id": r["id"], "lane": "web_generator", "kind": "web", "type": "web_" + r["kind"],
                      "title": f"{r['provider']}: {r['shot_id']}" + (" — דורש פעולה" if st == "waiting" else ""),
                      "status": st, "start": r.get("sent") or r["created"], "end": r.get("finished"),
                      "error": (r.get("error_kind") or ""), "shot": r["shot_id"]})
    stages = []
    for s in prod.get("steps") or []:
        if s.get("started"):
            stages.append({"key": s["key"], "label": s["label"], "status": s.get("status"), "start": s["started"],
                           "end": s.get("finished"), "waits": s.get("waits") or [],
                           "waiting_since": s.get("waiting_since")})
    used = {i["lane"] for i in items} | set(queued)
    lanes = [ln for ln in LANE_ORDER if ln in used] + sorted(used - set(LANE_ORDER))
    starts = [i["start"] for i in items if i.get("start")] + [s["start"] for s in stages]
    t0 = min(starts) if starts else now
    prog = progress(doc, now) if prod.get("steps") else {"percent": 0, "state": "none"}
    turn = next((i for i in items if i["kind"] == "turn_wait" and i["status"] == "waiting"), None)
    if turn and prog.get("state") == "running":
        prog = {**prog, "turn_wait": {"since": turn["start"], "title": turn["title"]}}
    t1 = max([now] + [i["end"] or now for i in items])
    if prog.get("state") == "done":
        t1 = max([i["end"] or t0 for i in items] + [s["end"] or t0 for s in stages] + [t0 + 1])
    return {"now": now, "t0": t0, "t1": t1, "finish": prog.get("finish"), "progress": prog,
            "lanes": [{"id": ln, "name": names.get(ln, ln), "queued": queued.get(ln, 0),
                       "busy": any(i["lane"] == ln and i["status"] == "running" for i in items)} for ln in lanes],
            "items": items, "stages": stages, "name": doc.get("name")}
