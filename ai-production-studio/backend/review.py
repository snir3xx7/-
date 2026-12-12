"""The requirements reviewer: a separate agent that checks the work against what the user asked for.

Two checkpoints in an automatic run (the others — prompt QC, identity check, per-take technical + visual QC and
the finished-file verification — already exist):

* after planning: do the shots, length, format and cast match the request? If not, the plan is made once more
  with the reviewer's notes, and the result is reviewed again.
* after the final render: a vision model looks at frames of the finished film and scores how well it matches
  the request. The score and the problems go into the delivery report.

A missing or failing model never stops a run: the check is then recorded as "not performed", never as passed.
"""
from typing import Any, Dict, List

from . import config, db, media, projects

PLAN_SYS = ("You are a strict reviewer for a video production studio. You compare a shot plan with the user's "
            "request and catch plans that are off-topic, drift to another subject or place, contradict the request, "
            "add people or things nobody asked for, or ignore the requested length or format. Return JSON "
            '{"ok": bool, "score": 0-10, "problems": [short Hebrew strings], "fix": "one Hebrew sentence"}. '
            "ok=true only when every shot serves the request.")
FILM_SYS = ("You are a strict reviewer of a finished short video. You see frames sampled across the whole film "
            "and the user's request. Judge only what is visible: subject, place, mood, quality (distortions, melted "
            "faces or hands, flicker artifacts, text garbage). Return JSON "
            '{"ok": bool, "score": 0-10, "problems": [short Hebrew strings], "summary": "one Hebrew sentence"}.')


def _request(doc: Dict[str, Any]) -> str:
    b = doc.get("brief") or {}
    music = (doc.get("music") or {}).get("asset_id")
    refs = [r.get("role") for r in doc.get("references") or []]
    return (f"Request (Hebrew): {b.get('concept') or ''}\n"
            f"English subject: {b.get('concept_en') or ''}\n"
            f"Length: {b.get('duration')} s · format {b.get('aspect')}"
            + (" · cut to the user's song" if music else "")
            + (f" · reference pictures: {', '.join(x for x in refs if x)}" if refs else ""))


def _clean(ans: Dict[str, Any]) -> Dict[str, Any]:
    probs = ans.get("problems") or []
    if not isinstance(probs, list):
        probs = [str(probs)]
    try:
        score = max(0.0, min(10.0, float(ans.get("score")))) if ans.get("score") is not None else None
    except (TypeError, ValueError):
        score = None
    ok = bool(ans.get("ok", not probs))
    return {"ok": ok and not (score is not None and score < 6), "score": score,
            "problems": [str(p)[:200] for p in probs][:8], "fix": str(ans.get("fix") or "")[:300],
            "summary": str(ans.get("summary") or "")[:300]}


def plan(doc: Dict[str, Any]) -> Dict[str, Any]:
    from . import llm
    if not llm.status().get("available"):
        return {"performed": False, "why": "אין מודל שיחה מחובר — הבדיקה מול הדרישות לא בוצעה", "at": db.now()}
    shots = [{"id": s["id"], "dur": s.get("duration"), "action": s.get("action_en") or s.get("action"),
              "size": s.get("frame_size"), "move": s.get("camera_move")} for s in doc.get("shots") or []]
    cast = [c.get("name_en") or c.get("name") for c in doc.get("characters") or []]
    try:
        ans = llm.chat_json(PLAN_SYS + " Return JSON only.",
                            f"{_request(doc)}\nCast: {cast}\nShots: {shots}", actor="agent:reviewer")
    except Exception as e:  # noqa: BLE001
        return {"performed": False, "why": f"הבדיקה מול הדרישות נכשלה ולכן לא בוצעה: {e}"[:300], "at": db.now()}
    return {"performed": True, **_clean(ans), "at": db.now()}


def film(pid: str, doc: Dict[str, Any], path, log=None) -> Dict[str, Any]:
    from . import llm
    s = config.load_settings()["llm"]
    if not (s.get("enabled") and s.get("vision") and llm.status().get("available")):
        return {"performed": False, "why": "אין מודל ראייה מחובר — הסרט לא נבדק חזותית מול הבקשה", "at": db.now()}
    try:
        dur = float(media.probe(path).get("duration") or 1)
        frames: List[Any] = []
        for k, frac in enumerate((0.1, 0.35, 0.6, 0.85)):
            fp = projects.assets_dir(pid, "analysis") / f"review_{path.stem}_{k}.jpg"
            media.frame_at(path, dur * frac, fp, 512)
            frames.append(fp)
        if log:
            log("בודק את הסרט המוגמר מול הבקשה (4 פריימים, מודל ראייה)")
        ans = llm.chat_json(FILM_SYS + " Return JSON only.", _request(doc), images=frames, actor="agent:reviewer",
                            model=(s.get("qc_vision_model") or "").strip() or None)
    except Exception as e:  # noqa: BLE001
        return {"performed": False, "why": f"הבדיקה החזותית נכשלה ולכן לא בוצעה: {e}"[:300], "at": db.now()}
    return {"performed": True, **_clean(ans), "at": db.now()}


def text_he(r: Dict[str, Any]) -> str:
    if not r or not r.get("performed"):
        return (r or {}).get("why") or "לא נבדק"
    head = ("עומד בדרישות" if r["ok"] else "לא עומד בדרישות") + (f" · ציון {r['score']:g}/10" if r.get("score") is not None else "")
    return head + ("" if not r.get("problems") else " — " + "; ".join(r["problems"][:4]))
