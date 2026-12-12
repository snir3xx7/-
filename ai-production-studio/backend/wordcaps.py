"""Word-by-word captions for a finished film (the "TikTok" look): up to three words on screen, the word being
heard right now in yellow.

The words come from a local transcription (the engine already on the computer) of what the film actually
plays: the song or narration from the timeline, or the clips' own sound. Times are moved from each source to
the film's time. Words the engine is unsure of are dropped; with too few clear words no captions are made,
and the reason is said — no invented text on screen.
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from . import projects

HILITE = "&H0000E5FF&"   # ASS colours are BGR: yellow
MIN_P = 0.35


def _asset(doc, aid):
    return next((a for a in doc.get("assets", []) if a["id"] == aid), None)


def sources(doc: Dict[str, Any], tl: Dict[str, Any]) -> List[Tuple[Dict[str, Any], float, float, float]]:
    """(asset, start in film, in-point in source, length) for every sound the film plays."""
    out = []
    for a in tl.get("audio") or []:
        if a.get("role") in ("song", "vo") and not a.get("mute"):
            asset = _asset(doc, a["asset_id"])
            if asset:
                out.append((asset, float(a.get("start") or 0), float(a.get("in") or 0), float(a.get("dur") or 0)))
    for c in tl.get("video") or []:
        if c.get("use_audio"):
            asset = _asset(doc, c["asset_id"])
            if asset:
                out.append((asset, float(c["start"]), float(c.get("in") or 0), float(c["dur"])))
    return out


def place(words: List[Dict[str, Any]], start: float, inp: float, dur: float, total: float) -> List[Dict[str, Any]]:
    out = []
    for w in words:
        if w.get("p", 1.0) < MIN_P or not w.get("w"):
            continue
        if w["s"] < inp or (dur and w["s"] >= inp + dur):
            continue
        s = start + w["s"] - inp
        e = min(start + w["e"] - inp, start + dur if dur else total, total)
        if s < total and e > s:
            out.append({"w": w["w"], "s": round(s, 3), "e": round(e, 3)})
    return out


def groups(words: List[Dict[str, Any]], per: int = 3) -> List[List[Dict[str, Any]]]:
    out: List[List[Dict[str, Any]]] = []
    g: List[Dict[str, Any]] = []
    for w in sorted(words, key=lambda x: x["s"]):
        if g and (len(g) >= per or w["s"] - g[-1]["e"] > 0.6 or re.search(r"[.,?!]$", g[-1]["w"])):
            out.append(g)
            g = []
        g.append(w)
    if g:
        out.append(g)
    return out


def _esc(x: str) -> str:
    return str(x).replace("{", "(").replace("}", ")").replace("\\", "/")


def items(words: List[Dict[str, Any]], per: int = 3) -> List[Dict[str, Any]]:
    """One plain line per group (for the .srt file) and one burned event per word with that word highlighted."""
    res: List[Dict[str, Any]] = []
    gs = groups(words, per)
    for gi, g in enumerate(gs):
        g_end = g[-1]["e"] + 0.25
        if gi + 1 < len(gs):
            g_end = min(g_end, gs[gi + 1][0]["s"])
        text = " ".join(w["w"] for w in g)
        res.append({"text": text, "start": g[0]["s"], "end": round(g_end, 3), "kind": "caption", "burn": False,
                    "auto": "words"})
        for k, w in enumerate(g):
            s = w["s"]
            e = g[k + 1]["s"] if k + 1 < len(g) else g_end
            if e - s < 0.05:
                continue
            rich = " ".join(("{\\c" + HILITE + "}" + _esc(x["w"]) + "{\\c&H00FFFFFF&}") if j == k else _esc(x["w"])
                            for j, x in enumerate(g))
            res.append({"text": text, "rich": rich, "start": round(s, 3), "end": round(e, 3), "kind": "caption",
                        "style": "short", "burn": True, "srt": False, "auto": "words"})
    return res


def build(pid: str, doc: Dict[str, Any], tl: Dict[str, Any], log=None, cancel=None) -> Dict[str, Any]:
    from . import speech
    if not speech.status().get("ready"):
        return {"ok": False, "why": "לא נוצרו כתוביות: אין מנוע תמלול במחשב (מסך חיבורים ← תמלול דיבור)"}
    srcs = sources(doc, tl)
    if not srcs:
        return {"ok": False, "why": "לא נוצרו כתוביות: בסרט אין שיר, קריינות או דיבור"}
    total = float(tl.get("duration") or 0)
    words: List[Dict[str, Any]] = []
    for asset, start, inp, dur in srcs:
        if log:
            log(f"מתמלל לכתוביות: {asset.get('filename')}")
        data = speech.transcribe(pid, asset, log=log, cancel=cancel, lang="auto")
        words += place(data.get("words") or [], start, inp, dur, total)
    if len(words) < 3:
        return {"ok": False, "why": "לא נוצרו כתוביות: לא נשמעו מספיק מילים ברורות (למשל מוזיקה בלי מילים)"}
    its = items(words)
    return {"ok": True, "items": its, "words": len(words),
            "lines": len([i for i in its if not i.get("rich")])}


def apply(tl: Dict[str, Any], its: List[Dict[str, Any]]) -> Dict[str, Any]:
    """A copy of the timeline with these captions in place of earlier automatic ones (the user's own text stays)."""
    t2 = dict(tl)
    t2["text"] = [t for t in (tl.get("text") or []) if t.get("auto") != "words"] + its
    t2["subtitles"] = {**(tl.get("subtitles") or {}), "enabled": True}
    return t2
