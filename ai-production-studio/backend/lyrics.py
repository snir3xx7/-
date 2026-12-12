"""The song's words, heard by the local transcription engine, drive what each shot shows.

Words come with their times; they are grouped into sung lines. Each planned shot gets the line(s) heard
during it, and the director is told to show what that line says. Without an engine, or when no clear words are
heard (an instrumental), the plan follows the music alone and the production notes say so.
"""
import re
from typing import Any, Dict, List

from . import jobs, projects, security

MIN_P = 0.35


def lines_from_words(words: List[Dict[str, Any]], gap: float = 0.9, most: int = 9) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    cur: List[Dict[str, Any]] = []

    def flush():
        if cur:
            out.append({"start": round(cur[0]["s"], 3), "end": round(cur[-1]["e"], 3),
                        "text": " ".join(w["w"] for w in cur)})
            cur.clear()
    for w in sorted((w for w in words if w.get("w") and w.get("p", 1.0) >= MIN_P), key=lambda x: x["s"]):
        if cur and (w["s"] - cur[-1]["e"] > gap or len(cur) >= most or re.search(r"[.,?!]$", cur[-1]["w"])):
            flush()
        cur.append(w)
    flush()
    return out


def for_span(lines: List[Dict[str, Any]], a: float, b: float) -> str:
    """The sung line(s) heard during [a, b): a line counts when at least a third of it, or its start, is inside."""
    got = []
    for ln in lines:
        inter = min(b, ln["end"]) - max(a, ln["start"])
        length = max(0.01, ln["end"] - ln["start"])
        if a <= ln["start"] < b or inter >= length / 3:
            got.append(ln["text"])
    return " / ".join(got)


def attach(shots: List[Dict[str, Any]], lines: List[Dict[str, Any]]) -> int:
    n = 0
    for s in shots:
        a = float(s.get("start") or 0)
        t = for_span(lines, a, a + float(s.get("duration") or 0))
        if t:
            s["lyric"] = t
            n += 1
        else:
            s.pop("lyric", None)
    return n


@jobs.handler("transcribe_lyrics")
def h_transcribe_lyrics(job, ctx):
    from . import speech
    pid = job["project_id"]
    doc = projects.get(pid)
    asset = next(a for a in doc["assets"] if a["id"] == job["params"]["asset_id"])
    ctx.log("מתמלל את מילות השיר במנוע המקומי")
    words = speech.transcribe(pid, asset, log=ctx.log, cancel=ctx.cancelled, job_id=job["id"], lang="auto").get("words") or []
    lines = lines_from_words(words)
    clear = sum(len(ln["text"].split()) for ln in lines)

    def mut(d):
        m = d.setdefault("music", {})
        m["lyrics_tried"] = True
        if clear < 4:
            m["lyrics_lines"] = []
            note = "לא נשמעו מילים ברורות בשיר — התוכן נבנה לפי המוזיקה בלבד"
        else:
            m["lyrics_lines"] = lines
            if not (m.get("lyrics") or "").strip():
                m["lyrics"] = "\n".join(ln["text"] for ln in lines)
            note = f"מילות השיר תומללו: {len(lines)} שורות — כל שוט יראה את מה שנשמע בו"
        if d.get("production"):
            d["production"].setdefault("notes", []).append(note)
    projects.mutate(pid, mut, "מילות השיר", "agent:sound_editor")
    security.audit("agent:sound_editor", "lyrics.transcribe", asset.get("filename") or "", {"lines": len(lines)})
    return {"lines": len(lines), "words": clear}
