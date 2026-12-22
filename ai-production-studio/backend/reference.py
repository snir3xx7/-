"""Make me something like this video": a video the user attached as inspiration is measured, not copied.

What is taken from it: pacing (how often the picture changes), the beat of its music, and its look (light,
colour, camera, mood — read from a few frames by the local vision model). The production then plans new
shots on the user's own idea with that pacing and look. Nothing from the video ends up in the film.
Every number shown to the user was measured; what could not be measured is said, not guessed.
"""
import math
from typing import Any, Dict, List, Optional

from . import config, db, jobs, media, projects, security

STYLE_SYS = ("You see frames from a video someone loves. Describe only its visual style, not its story or people: "
             "lighting, colour palette, camera framing and movement, setting type and mood. Return JSON with keys: "
             "look_en (one English phrase of at most 25 words for an image prompt: light, colours, lens, mood), "
             "style_he (one short Hebrew sentence), camera_he (short Hebrew), mood_he (one to three Hebrew words).")


def pacing(duration: float, cuts: List[float]) -> Dict[str, Any]:
    cuts = sorted(c for c in cuts if 0.2 < c < duration - 0.2)
    shots = len(cuts) + 1
    avg = duration / shots if shots else duration
    return {"duration": round(duration, 2), "shots": shots, "avg_shot": round(avg, 2),
            "cuts_per_min": round(60 * len(cuts) / duration, 1) if duration else 0}


def shots_for(target: float, avg_shot: Optional[float], max_shot: float = 5.0) -> int:
    """How many shots the new film gets to keep the reference's pace; no shot longer than the engine can make."""
    target = max(1.0, float(target or 10))
    lo = math.ceil(target / max_shot)
    n = round(target / avg_shot) if avg_shot and avg_shot > 0 else lo
    return int(max(lo, min(n, max(2, int(target / 1.5)), 40), 1))


def keep_change(an: Dict[str, Any], idea: str) -> Dict[str, List[str]]:
    keep, change = [], []
    p = an.get("pacing") or {}
    if p.get("avg_shot"):
        keep.append(f"קצב: שוט חדש בערך כל {p['avg_shot']:g} שניות ({p['shots']} שוטים ב־{p['duration']:g} שניות)")
    if an.get("bpm"):
        keep.append(f"קצב המוזיקה: בערך {an['bpm']:g} פעימות לדקה (החיתוכים ייפלו על הקצב אם תצרף שיר)")
    st = an.get("style") or {}
    if st.get("style_he"):
        keep.append("מראה: " + st["style_he"])
    if st.get("camera_he"):
        keep.append("מצלמה: " + st["camera_he"])
    if st.get("mood_he"):
        keep.append("אווירה: " + st["mood_he"])
    if an.get("hook"):
        keep.append(f"פתיחה: בסרטון נאמר בהתחלה ״{an['hook']}״ — הפתיחה תהיה בסגנון דומה (בלי להעתיק)")
    change.append("הנושא: " + (idea.strip()[:120] or "הרעיון שלך"))
    change.append("כל התמונות חדשות, נוצרות במחשב שלך — שום דבר מהסרטון לא מועתק לסרט")
    return {"keep": keep, "change": change}


def analyze(pid: str, asset: Dict[str, Any], log=None, cancel=None) -> Dict[str, Any]:
    from . import llm, speech
    src = projects.asset_path(pid, asset)
    pr = media.probe(src)
    dur = float(pr.get("duration") or 0)
    if dur <= 0:
        raise ValueError("לא הצלחתי לקרוא את אורך הסרטון")
    out: Dict[str, Any] = {"asset_id": asset["id"], "filename": asset.get("filename"), "missing": []}
    if log:
        log("מודד את קצב החיתוכים בסרטון ההשראה")
    out["pacing"] = pacing(dur, media.scene_cuts(src, 0.3, log=log, cancel=cancel))
    if pr.get("has_audio"):
        try:
            a = media.analyze_audio(src, log=log)
            out["bpm"] = (a.get("tempo") or {}).get("bpm_median")
        except Exception:  # noqa: BLE001
            out["missing"].append("קצב המוזיקה (הניתוח נכשל)")
    s = config.load_settings()["llm"]
    if s.get("enabled") and s.get("vision") and llm.status().get("available"):
        try:
            frames = []
            for k, frac in enumerate((0.12, 0.38, 0.62, 0.88)):
                fp = projects.assets_dir(pid, "analysis") / f"ref_{asset['id']}_{k}.jpg"
                media.frame_at(src, dur * frac, fp, 512)
                frames.append(fp)
            if log:
                log("מודל הראייה קורא את הסגנון מ־4 פריימים")
            ans = llm.chat_json(STYLE_SYS + " Return JSON only.", "Describe the style of these frames.",
                                images=frames, actor="agent:visual",
                                model=(s.get("qc_vision_model") or "").strip() or None)
            out["style"] = {k: str(ans.get(k) or "").strip()[:300] for k in ("look_en", "style_he", "camera_he", "mood_he")}
        except Exception as e:  # noqa: BLE001
            out["missing"].append(f"הסגנון החזותי (מודל הראייה נכשל: {str(e)[:120]})")
    else:
        out["missing"].append("הסגנון החזותי (אין מודל ראייה מחובר)")
    if pr.get("has_audio") and speech.status().get("ready"):
        try:
            words = speech.transcribe(pid, asset, log=log, cancel=cancel).get("words") or []
            first = [w["w"] for w in words if w["s"] < 6][:14]
            if first:
                out["hook"] = " ".join(first)
        except Exception:  # noqa: BLE001
            out["missing"].append("הדיבור בפתיחה (התמלול נכשל)")
    out["at"] = db.now()
    return out


def summary_he(an: Dict[str, Any]) -> str:
    kc = an.get("keep_change") or {}
    s = "מה לקחתי מסרטון ההשראה: " + ("; ".join(kc.get("keep") or []) or "לא הצלחתי למדוד דבר")
    if an.get("missing"):
        s += ". לא נמדד: " + "; ".join(an["missing"])
    return s


@jobs.handler("analyze_reference")
def h_analyze_reference(job, ctx):
    pid = job["project_id"]
    doc = projects.get(pid)
    asset = next(a for a in doc["assets"] if a["id"] == job["params"]["asset_id"])
    an = analyze(pid, asset, log=ctx.log, cancel=ctx.cancelled)
    an["keep_change"] = keep_change(an, doc["brief"].get("concept") or "")

    def mut(d):
        d["reference_video"] = {**(d.get("reference_video") or {}), "asset_id": asset["id"], "analysis": an}
        if (an.get("style") or {}).get("look_en"):
            d["brief"]["style_ref_en"] = an["style"]["look_en"]
        if d.get("production"):
            d["production"].setdefault("notes", []).append(summary_he(an))
    projects.mutate(pid, mut, "ניתוח סרטון ההשראה", "agent:visual")
    security.audit("agent:visual", "reference.analyze", asset.get("filename") or "", {"shots": an["pacing"]["shots"]})
    return {"shots": an["pacing"]["shots"], "avg_shot": an["pacing"]["avg_shot"]}
