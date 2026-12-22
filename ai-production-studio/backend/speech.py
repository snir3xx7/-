"""Talking-to-camera shorts: optional transcription, silence and retake removal, word captions,
vertical framing with a blurred fill, loudness for social platforms, thumbnail, and a checking pass.

Transcription runs in a separately installed Python (faster-whisper or mlx-whisper) with a model
that is already on disk; this module never downloads anything. Without an engine (or with
transcription switched off) silences are found from the sound level alone and no captions are made.
"""
import difflib
import glob
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config, db, editor, jobs, media, projects, security, tools

RUNNER = Path(__file__).with_name("whisper_run.py")
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
FILLERS = {"רגע", "עוד", "פעם", "שוב", "סליחה", "אה", "אהה", "אמ", "אממ", "אממם", "אוקיי", "טוב", "יאללה", "מההתחלה"}
# words that, at the very start of a sentence, mean "I'm restarting" — cut them, keep the rest of the sentence
LEAD = {"רגע", "סליחה", "אה", "אהה", "אמ", "אממ", "אממם", "אוקיי", "יאללה", "שוב", "מההתחלה"}
DEFAULTS = {"transcribe": True, "captions": True, "remove_silence": True, "remove_retakes": True, "smart": True,
            "aspect": "9:16", "fill": "blur", "loudness": -14, "music": False, "thumbnail": True,
            "gap_max": 0.45, "caption_words": 3}


# ---------------------------------------------------------------- engine discovery

def _candidates() -> List[Tuple[str, str]]:
    c = [(str(ROOT / ".venv-speech" / "bin" / "python"), "מנוע התמלול של האולפן"),
         (os.path.expanduser("~/Library/Application Support/Ono/v2/venv/bin/python"), "מנוע התמלול של Uno")]
    for base in ("~/miniconda3", "~/miniforge3", "~/anaconda3"):  # a conda base that already has whisper
        b = os.path.expanduser(base + "/bin/python3")
        if os.path.exists(b):
            c.append((b, "Python של conda (קיים)"))
    for pat in ("~/.local/pipx/venvs/*/bin/python", "~/miniforge3/envs/*/bin/python", "~/miniconda3/envs/*/bin/python",
                "~/anaconda3/envs/*/bin/python", "~/.venv/bin/python", "~/mlx/.venv/bin/python"):
        for p in glob.glob(os.path.expanduser(pat)):
            c.append((p, "סביבת Python קיימת"))
    extra = os.environ.get("STUDIO_SPEECH_PYTHON")  # tests / custom installs
    if extra:
        c.insert(0, (extra, "מוגדר בהפעלה"))
    return c


def _models_for(engine: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if engine == "faster":
        marker = os.path.expanduser("~/Library/Application Support/Ono/v2/models/"
                                    "mobiuslabsgmbh--faster-whisper-large-v3-turbo.path")
        if os.path.exists(marker):
            p = open(marker, encoding="utf-8").read().strip()
            if os.path.exists(os.path.join(p, "model.bin")):
                out.append({"path": p, "label": "Whisper large-v3-turbo (מהתקנת Uno)"})
        for p in glob.glob(str(config.DATA_DIR / "models" / "whisper" / "*" / "model.bin")) + glob.glob(
                os.path.expanduser("~/.cache/huggingface/hub/models--*whisper*/snapshots/*/model.bin")):
            d = os.path.dirname(p)
            if not any(o["path"] == d for o in out):
                out.append({"path": d, "label": "Whisper — " + d.split("models--")[-1].split("/")[0]})
    else:
        for p in glob.glob(os.path.expanduser("~/.cache/huggingface/hub/models--mlx-community--whisper*/snapshots/*")):
            if os.path.exists(os.path.join(p, "config.json")):
                out.append({"path": p, "label": "MLX Whisper — " + p.split("models--")[-1].split("/")[0]})
    test_model = os.environ.get("STUDIO_SPEECH_MODEL")
    if test_model:
        out.insert(0, {"path": test_model, "label": "מוגדר בהפעלה"})
    return out


def engines() -> List[Dict[str, Any]]:
    from .syscheck import _pkg_version
    res, seen = [], set()
    for py, label in _candidates():
        if not os.path.exists(py):
            continue
        rp = os.path.abspath(py)  # not realpath: different venvs share one interpreter binary
        if rp in seen:
            continue
        seen.add(rp)
        v = _pkg_version(py, ["faster-whisper", "mlx-whisper"])
        for pkg, eng in (("faster-whisper", "faster"), ("mlx-whisper", "mlx")):
            if pkg in v:
                res.append({"python": py, "engine": eng, "version": v[pkg], "label": label,
                            "models": _models_for(eng)})
    return res


def auto_pick() -> Optional[Dict[str, Any]]:
    """Nothing chosen yet: use a transcription engine that is already installed together with a model already
    on disk (MLX first on a Mac). Nothing is installed or downloaded; the choice is saved and logged."""
    best = None
    for e in engines():
        if e["models"] and (best is None or (e["engine"] == "mlx" and best["engine"] != "mlx")):
            best = e
    if not best:
        return None
    m = best["models"][0]
    s = {"python": best["python"], "engine": best["engine"], "model": m["path"], "label": best["label"],
         "model_label": m["label"], "language": "he", "auto": True}
    config.save_settings({"speech": s})
    security.audit("producer", "speech.autoselect", best["python"], {"engine": best["engine"], "model": m["path"]})
    return s


def selected() -> Optional[Dict[str, Any]]:
    s = config.load_settings().get("speech") or {}
    if not s.get("python") or not s.get("model"):
        if s.get("disabled"):
            return None
        try:
            return auto_pick()
        except Exception:  # noqa: BLE001
            return None
    if not os.path.exists(s["python"]):
        return None
    return s


def status() -> Dict[str, Any]:
    s = selected()
    if s:
        return {"ready": True, **s, "reason_he": ""}
    return {"ready": False, "reason_he": "אין מנוע תמלול מוגדר. בלי תמלול אפשר עדיין לחתוך שתיקות לפי עוצמת הקול, "
                                          "אבל בלי כתוביות ובלי זיהוי טייקים חוזרים."}


def is_runner_call(args: List[str]) -> bool:
    """tools.run asks this: the configured speech Python running exactly our runner script."""
    s = selected()
    return bool(s and len(args) >= 2 and os.path.abspath(args[0]) == os.path.abspath(s["python"])
                and os.path.realpath(args[1]) == os.path.realpath(str(RUNNER)))


# ---------------------------------------------------------------- transcription

def transcribe(pid: str, asset: Dict[str, Any], log=None, cancel=None, job_id=None,
               lang: Optional[str] = None) -> Dict[str, Any]:
    """lang None: the language chosen in settings (Hebrew by default); "auto": the engine detects it (songs)."""
    s = selected()
    if not s:
        raise tools.ToolError("אין מנוע תמלול מוגדר (מסך חיבורים ← תמלול דיבור)", "not_configured")
    src = projects.asset_path(pid, asset)
    d = projects.assets_dir(pid, "analysis") / "speech"
    d.mkdir(parents=True, exist_ok=True)
    wav = d / f"{asset['id']}-16k.wav"
    out = d / (f"{asset['id']}-words.json" if lang is None else f"{asset['id']}-words-{lang}.json")
    if out.exists():
        return json.loads(out.read_text("utf-8"))
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                            "-c:a", "pcm_s16le", str(wav)], timeout=1800, log=log, cancel_check=cancel, actor="speech")
    if rc != 0:
        raise tools.ToolError("חילוץ הקול נכשל: " + err[-300:], "decode_error")
    dur = float((asset.get("meta") or {}).get("duration") or 60)
    t0 = time.time()
    rc, so, se = tools.run([s["python"], str(RUNNER), str(wav), str(out), s["model"], ("" if lang == "auto" else lang) if lang is not None else (s.get("language") or "he"),
                            s.get("engine") or "faster"], timeout=max(300, dur * 4 + 120), log=log,
                           cancel_check=cancel, actor="agent:transcriber", job_id=job_id)
    if rc != 0 or not out.exists():
        raise tools.ToolError("התמלול נכשל: " + (se or so)[-600:], "render_failed")
    data = json.loads(out.read_text("utf-8"))
    try:
        from . import producer
        producer.record_rate("transcribe_media", time.time() - t0, dur)
    except Exception:  # noqa: BLE001
        pass
    security.audit("agent:transcriber", "speech.transcribe", asset["filename"], {"words": len(data.get("words", []))})
    return data


def silence_intervals(pid: str, asset: Dict[str, Any], noise_db: float = -35, min_d: float = 0.45,
                      log=None) -> List[Tuple[float, float]]:
    src = projects.asset_path(pid, asset)
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", "-nostats", "-i", str(src), "-vn", "-af",
                            f"silencedetect=noise={noise_db}dB:d={min_d}", "-f", "null", "-"], timeout=1800, log=log,
                           actor="speech")
    out, start = [], None
    for line in err.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            out.append((start, float(m.group(1))))
            start = None
    if start is not None:
        out.append((start, float((asset.get("meta") or {}).get("duration") or start)))
    return out


# ---------------------------------------------------------------- deciding what stays

def _norm(t: str) -> str:
    return re.sub(r"[^\w\s]", "", t).strip()


def sentences(words: List[Dict[str, Any]], gap: float = 0.6) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    cur: List[Dict[str, Any]] = []
    for i, w in enumerate(words):
        if cur and (w["s"] - cur[-1]["e"] > gap or re.search(r"[.?!]$", cur[-1]["w"])):
            out.append({"words": cur})
            cur = []
        cur.append(w)
    if cur:
        out.append({"words": cur})
    for s in out:
        s["text"] = " ".join(w["w"] for w in s["words"])
        s["start"], s["end"] = s["words"][0]["s"], s["words"][-1]["e"]
    return out


def decide(words: List[Dict[str, Any]], opts: Dict[str, Any], llm_drop: Optional[Dict[int, str]] = None
           ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Returns (kept sentences, removed sentences with the reason)."""
    sents = sentences(words)
    removed: List[Dict[str, Any]] = []
    for s in sents:
        ws = s["words"]
        cut = 0
        while cut < len(ws):
            t = _norm(ws[cut]["w"])
            if t in LEAD:
                cut += 1
            elif t == "עוד" and cut + 1 < len(ws) and _norm(ws[cut + 1]["w"]) == "פעם":
                cut += 2
            else:
                break
        if 0 < cut < len(ws) and any(_norm(w["w"]) not in FILLERS for w in ws[cut:]):
            gone = ws[:cut]
            removed.append({"words": gone, "text": " ".join(w["w"] for w in gone), "start": gone[0]["s"],
                            "end": gone[-1]["e"], "why": "פתיחה מחדש (\"רגע\" / \"עוד פעם\")"})
            s["words"] = ws[cut:]
            s["text"] = " ".join(w["w"] for w in s["words"])
            s["start"] = s["words"][0]["s"]
    keep = [True] * len(sents)
    for i, s in enumerate(sents):
        toks = _norm(s["text"]).split()
        if toks and all(t in FILLERS for t in toks):
            keep[i] = False
            removed.append({**s, "why": "מילות מילוי / \"רגע\" / \"עוד פעם\""})
    if opts.get("remove_retakes", True):
        for i, s in enumerate(sents):
            if not keep[i]:
                continue
            a = _norm(s["text"])
            for j in range(i + 1, min(len(sents), i + 4)):
                if not keep[j]:
                    continue
                b = _norm(sents[j]["text"])
                if len(a) >= 3 and (difflib.SequenceMatcher(None, a, b).ratio() >= 0.72 or b.startswith(a)):
                    keep[i] = False
                    removed.append({**s, "why": f"טייק חוזר — נשאר הטייק המאוחר (״{sents[j]['text'][:40]}״)"})
                    break
    for i, why in (llm_drop or {}).items():
        if 0 <= i < len(sents) and keep[i]:
            keep[i] = False
            removed.append({**sents[i], "why": "המודל המקומי: " + why})
    kept = [s for i, s in enumerate(sents) if keep[i]]
    return kept, removed


def segments_from_words(kept: List[Dict[str, Any]], dur: float, gap_max: float, remove_silence: bool,
                        pad: float = 0.08) -> List[Tuple[float, float]]:
    segs: List[List[float]] = []
    for s in kept:
        ws = s["words"]
        a = ws[0]["s"]
        for k in range(1, len(ws)):
            if remove_silence and ws[k]["s"] - ws[k - 1]["e"] > gap_max:
                segs.append([a, ws[k - 1]["e"]])
                a = ws[k]["s"]
        segs.append([a, ws[-1]["e"]])
    segs = [[max(0.0, x - pad), min(dur, y + pad)] for x, y in segs if y > x]
    segs.sort()
    merged: List[List[float]] = []
    for x, y in segs:
        if merged and x - merged[-1][1] < 0.12:
            merged[-1][1] = max(merged[-1][1], y)
        else:
            merged.append([x, y])
    return [(round(x, 3), round(y, 3)) for x, y in merged if y - x >= 0.25]


def segments_from_silence(sil: List[Tuple[float, float]], dur: float, pad: float = 0.1) -> List[Tuple[float, float]]:
    segs, t = [], 0.0
    for a, b in sorted(sil):
        if a > t:
            segs.append((max(0.0, t - pad), min(dur, a + pad)))
        t = max(t, b)
    if t < dur:
        segs.append((max(0.0, t - pad), dur))
    merged: List[List[float]] = []
    for x, y in segs:
        if merged and x - merged[-1][1] < 0.12:
            merged[-1][1] = y
        else:
            merged.append([x, y])
    return [(round(x, 3), round(y, 3)) for x, y in merged if y - x >= 0.3]


def _out_time(segs: List[Tuple[float, float]], t: float) -> Optional[float]:
    acc = 0.0
    for a, b in segs:
        if a - 1e-3 <= t <= b + 1e-3:
            return acc + min(max(t, a), b) - a
        acc += b - a
    return None


def captions(kept: List[Dict[str, Any]], segs: List[Tuple[float, float]], per: int = 3) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    group: List[Dict[str, Any]] = []

    def flush():
        if not group:
            return
        s, e = _out_time(segs, group[0]["s"]), _out_time(segs, group[-1]["e"])
        if s is not None and e is not None and e > s:
            items.append({"text": " ".join(w["w"] for w in group), "start": round(s, 3), "end": round(e + 0.05, 3),
                          "kind": "caption", "style": "short", "burn": True})
        group.clear()
    for snt in kept:
        for w in snt["words"]:
            if _out_time(segs, w["s"]) is None:  # this word was cut out
                flush()
                continue
            if group and (len(group) >= per or w["s"] - group[-1]["e"] > 0.35 or re.search(r"[.,?!]$", group[-1]["w"])):
                flush()
            group.append(w)
        flush()
    for i in range(len(items) - 1):
        items[i]["end"] = min(items[i]["end"], items[i + 1]["start"])
    return [c for c in items if c["end"] - c["start"] >= 0.15]


def _llm_drops(kept_sents: List[Dict[str, Any]]) -> Dict[int, str]:
    from . import llm
    if not llm.status().get("available") or len(kept_sents) < 3:
        return {}
    lines = "\n".join(f"{i}: {s['text'][:160]}" for i, s in enumerate(kept_sents))
    try:
        o = llm.chat_json("You edit a short talking-to-camera video. Return JSON only: "
                          "{\"drop\": [{\"i\": number, \"why_he\": \"short Hebrew reason\"}]}. Drop ONLY sentences that "
                          "are mistakes, false starts, talking to the camera person, or repeated. Never drop content. "
                          "If unsure, drop nothing.", lines, actor="agent:film_editor")
        out = {}
        for d in o.get("drop") or []:
            i = int(d.get("i"))
            if 0 <= i < len(kept_sents):
                out[i] = str(d.get("why_he") or "")[:80]
        # never let the model remove more than a third of the talk
        if sum(kept_sents[i]["end"] - kept_sents[i]["start"] for i in out) > \
                sum(s["end"] - s["start"] for s in kept_sents) / 3:
            return {}
        return out
    except Exception:  # noqa: BLE001
        return {}


# ---------------------------------------------------------------- building the edit

ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080), "4:5": (1080, 1350)}


def build(pid: str, asset_id: str, opts: Dict[str, Any], log=None, cancel=None, job_id=None) -> Dict[str, Any]:
    o = {**DEFAULTS, **(opts or {})}
    if not o["transcribe"]:
        o["captions"] = False
        o["remove_retakes"] = False
    doc = projects.get(pid)
    a = next((x for x in doc["assets"] if x["id"] == asset_id), None)
    if not a or a["type"] != "video":
        raise tools.ToolError("הסרטון לא נמצא בפרויקט", "bad_input")
    meta = a.get("meta") or {}
    dur = float(meta.get("duration") or 0)
    if not meta.get("has_audio"):
        raise tools.ToolError("בסרטון אין ערוץ קול — מסלול שורט מדבר צריך דיבור", "bad_input")
    report: Dict[str, Any] = {"source": a["filename"], "source_duration": dur, "options": o, "removed": [], "notes": []}
    words: List[Dict[str, Any]] = []
    kept: List[Dict[str, Any]] = []
    if o["transcribe"]:
        if not selected():
            report["notes"].append("ביקשת תמלול, אבל אין מנוע תמלול מוגדר — עברתי לחיתוך לפי עוצמת קול, בלי כתוביות.")
            o["transcribe"] = o["captions"] = o["remove_retakes"] = False
        else:
            tr = transcribe(pid, a, log, cancel, job_id)
            words = tr.get("words") or []
            report["transcript"] = {"words": len(words), "model": tr.get("model"), "seconds": tr.get("seconds")}
            if log:
                log(f"תמלול: {len(words)} מילים")
    if words:
        k1, rem = decide(words, o)
        drops = _llm_drops(k1) if o.get("smart") else {}
        if drops:
            rem += [{**k1[i], "why": "המודל המקומי: " + why} for i, why in sorted(drops.items())]
            k1 = [x for i, x in enumerate(k1) if i not in drops]
            report["notes"].append(f"המודל המקומי הציע להוציא {len(drops)} משפטים (הגבלה: לא יותר משליש מהדיבור).")
        kept = k1
        report["removed"] = [{"text": r["text"], "start": r["start"], "end": r["end"], "why": r["why"]} for r in rem]
        segs = segments_from_words(kept, dur, float(o["gap_max"]), bool(o["remove_silence"]))
    elif o["remove_silence"]:
        segs = segments_from_silence(silence_intervals(pid, a, log=log), dur)
    else:
        segs = [(0.0, dur)]
    # snap cuts to the 30 fps frame grid so picture and sound stay in sync across many cuts
    segs = [(round(x * 30) / 30, round(y * 30) / 30) for x, y in segs]
    segs = [(x, min(y, dur)) for x, y in segs if y - x >= 0.2]
    if not segs:
        raise tools.ToolError("לא נמצא דיבור בסרטון (הכול שקט?)", "bad_input")
    W, H = ASPECTS.get(o["aspect"], (1080, 1920))
    hdr = bool(meta.get("hdr"))
    clips, t = [], 0.0
    for i, (x, y) in enumerate(segs, 1):
        clips.append({"id": f"v_T{i:02d}", "shot_id": f"T{i:02d}", "take_id": None, "asset_id": a["id"],
                      "origin": "upload", "start": round(t, 3), "dur": round(y - x, 3), "in": x, "speed": 1.0,
                      "src_dur": dur, "still": False, "use_audio": True, "hdr": hdr,
                      "transition_in": {"type": "cut", "dur": 0, "reason": "חיתוך בין מילים"},
                      "exposure": 0.0, "reason": f"{x:.2f}–{y:.2f} במקור", "locked": False, "reframe_x": 0.5,
                      "reframe_reviewed": True})
        t += y - x
    total = round(t, 3)
    texts = captions(kept, segs, int(o["caption_words"])) if (o["captions"] and words) else []
    audio = []
    music = (doc.get("music") or {})
    if o.get("music") and music.get("asset_id"):
        ma = next((x for x in doc["assets"] if x["id"] == music["asset_id"]), None)
        if ma:
            audio.append({"id": "a_song", "asset_id": ma["id"], "role": "song", "start": 0.0, "in": 0.0,
                          "dur": total, "volume": 0.22, "fade_in": 0.5, "fade_out": 1.0, "duck_under_vo": False,
                          "mute": False, "note": "מוזיקת רקע נמוכה מתחת לדיבור"})
    tl = {"version": 1, "kind": "talking", "fps": 30, "width": W, "height": H, "aspect": o["aspect"],
          "fill": o["fill"], "video": clips, "audio": audio, "text": texts, "end_fade": 0.0, "duration": total,
          "loudness": {"target": float(o["loudness"]), "tp": -1.5} if o.get("loudness") else None,
          "decisions": [f"{len(segs)} קטעים נשמרו מתוך {dur:.1f} ש׳ → {total:.1f} ש׳"]
          + [f"הוצא: ״{r['text'][:50]}״ — {r['why']}" for r in report["removed"][:30]],
          "issues": [], "built": db.now(), "subtitles": {"enabled": bool(texts), "burn": bool(texts)},
          "locked_ranges": [], "origin_summary": {"upload": len(clips)}}
    report.update({"segments": len(segs), "output_duration": total, "captions": len(texts),
                   "removed_seconds": round(dur - total, 2), "hdr": hdr})

    def mut(d):
        d["timeline"] = tl
        d["brief"]["aspect"] = o["aspect"]
        d["brief"]["resolution"] = f"{W}x{H}"
        d["brief"]["duration"] = total
        d["talking"] = {"asset_id": a["id"], "report": report, "built": db.now()}
    projects.mutate(pid, mut, f"שורט מדבר מ־{a['filename']}", "agent:film_editor")
    return report


# ---------------------------------------------------------------- checking agent

def measure_loudness(path: Path, log=None) -> Optional[Dict[str, float]]:
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                            "ebur128=peak=true", "-f", "null", "-"], timeout=900, log=log, actor="agent:qc")
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    if not i:
        return None
    return {"lufs": float(i[-1]), "true_peak": float(tp[-1]) if tp else None}


def qc_pass(pid: str, doc: Dict[str, Any], tl: Dict[str, Any], out: Path, n: int, log=None) -> Dict[str, Any]:
    """One full independent check of the finished file. Run more than once; every run reads the file again."""
    checks: List[Dict[str, Any]] = []

    def add(name, ok, detail, warn=False):
        checks.append({"name": name, "status": "pass" if ok else ("warn" if warn else "fail"), "detail": detail})
    ver = editor.verify(pid, doc, tl, out, vertical=False, log=log)
    checks += ver["checks"]
    m = media.probe(out)
    add("מידות לפי היחס שנבחר", (m.get("width"), m.get("height")) == (tl["width"], tl["height"]),
        f"{m.get('width')}x{m.get('height')} (יעד {tl['width']}x{tl['height']})")
    add("יש קול", bool(m.get("has_audio")), m.get("acodec") or "אין")
    lt = (tl.get("loudness") or {}).get("target")
    if lt is not None and m.get("has_audio"):
        L = measure_loudness(out, log)
        if L:
            add("עוצמה לרשתות", abs(L["lufs"] - lt) <= 1.5, f"{L['lufs']:.1f} LUFS (יעד {lt:.0f})",
                warn=abs(L["lufs"] - lt) <= 3)
            if L.get("true_peak") is not None:
                add("שיא לא נחתך", L["true_peak"] <= -0.5, f"{L['true_peak']:.1f} dBFS", warn=L["true_peak"] <= 0)
    caps = [t for t in tl.get("text") or [] if t.get("kind") == "caption"]
    if caps:
        inside = all(0 <= c["start"] < c["end"] <= tl["duration"] + 0.06 for c in caps)
        overl = any(caps[i]["end"] > caps[i + 1]["start"] + 1e-3 for i in range(len(caps) - 1))
        add("כתוביות בתוך הסרטון ובלי חפיפות", inside and not overl, f"{len(caps)} כתוביות")
    st = "fail" if any(c["status"] == "fail" for c in checks) else ("warn" if any(c["status"] == "warn" for c in checks)
                                                                   else "pass")
    return {"round": n, "status": st, "checks": checks}


def thumbnail(pid: str, doc: Dict[str, Any], tl: Dict[str, Any], dst: Path, film: Path) -> Optional[Path]:
    """A frame from the finished short, at the first caption (the opening words) or a third in."""
    t = min(1.5, tl["duration"] / 3)
    caps = [c for c in tl.get("text") or [] if c.get("kind") == "caption"]
    if caps:
        t = caps[0]["start"] + 0.1
    try:
        media.frame_at(film, t, dst, int(tl["width"]))
        return dst
    except tools.ToolError:
        return None


@jobs.handler("talking_short")
def h_talking_short(job, ctx):
    pid = job["project_id"]
    p = job["params"]
    ctx.log("שלב 1/4: עורך — תמלול (אם נבחר), הוצאת שתיקות וטייקים, כתוביות")
    rep = build(pid, p["asset_id"], p.get("options") or {}, ctx.log, ctx.cancelled, job["id"])
    ctx.set_partial({"report": rep})
    doc = projects.get(pid)
    tl = doc["timeline"]
    n = len([e for e in doc.get("exports", []) if e.get("kind") == "film"]) + 1
    out = projects.assets_dir(pid, "exports") / f"short-v{doc['_version']}-{n}.mp4"
    ctx.log("שלב 2/4: רנדר")
    r = editor.render(pid, doc, tl, out, preview=False, log=ctx.log, cancel=ctx.cancelled, job_id=job["id"])
    lt = (tl.get("loudness") or {}).get("target")
    if lt is not None:
        # one-pass loudnorm lands within ~2 LU; measure the real file and correct the gain exactly (picture untouched)
        L = measure_loudness(out, ctx.log)
        if L and abs(L["lufs"] - lt) > 0.5:
            gain = lt - L["lufs"]
            if L.get("true_peak") is not None:
                gain = min(gain, -1.5 - L["true_peak"]) if gain > 0 else gain
            fixed = out.with_name(out.stem + "-gain.mp4")
            rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(out), "-map", "0", "-c:v", "copy",
                                    "-af", f"volume={gain:.2f}dB,alimiter=limit=0.84:level=disabled", "-c:a", "aac", "-b:a", "256k",
                                    "-ar", "48000", "-movflags", "+faststart", str(fixed)], timeout=1800, log=ctx.log,
                                   cancel_check=ctx.cancelled, actor="agent:sound_editor", job_id=job["id"])
            if rc == 0 and fixed.exists():
                os.replace(fixed, out)
                ctx.log(f"תיקון עוצמה: {L['lufs']:.1f} → יעד {lt:.0f} LUFS ({gain:+.1f}dB)")
    ctx.log("שלב 3/4: סוכן בקרה — שתי בדיקות נפרדות של הקובץ המוגמר")
    rounds = [qc_pass(pid, doc, tl, out, 1, ctx.log), qc_pass(pid, doc, tl, out, 2, ctx.log)]
    for rd in rounds:
        for c in rd["checks"]:
            ctx.log(f"  בדיקה {rd['round']} · {c['status']}: {c['name']} — {c['detail']}")
    agree = [c["status"] for c in rounds[0]["checks"]] == [c["status"] for c in rounds[1]["checks"]]
    final = "fail" if any(rd["status"] == "fail" for rd in rounds) else rounds[-1]["status"]
    ctx.log("שלב 4/4: תמונה ממוזערת ומסירה")
    thumb = thumbnail(pid, doc, tl, out.with_name(out.stem + "-thumb.jpg"), out) \
        if (p.get("options") or {}).get("thumbnail", True) else None
    ver = {"status": final, "checks": rounds[-1]["checks"], "rounds": rounds, "rounds_agree": agree}
    try:  # the measured length of the delivered file (what the producer may quote)
        measured = round(float(media.probe(out).get("duration") or 0), 2) or None
    except Exception:  # noqa: BLE001
        measured = None
    exp = {"id": db.new_id("e_"), "kind": "film", "path": tools.rel(out), "duration": measured, "poster": tools.rel(thumb) if thumb else None,
           "aspect": tl["aspect"], "verification": ver, "origins": {"upload": len(tl["video"])}, "created": db.now(),
           "doc_version": doc["_version"], "srt": tools.rel(Path(r["srt"])) if r.get("srt") else None,
           "label_he": "שורט מדבר", "talking_report": rep}

    def mut(d):
        d.setdefault("exports", []).append(exp)
        d.setdefault("production", {})["delivery"] = exp
    projects.mutate(pid, mut, "שורט מדבר — מסירה", "agent:delivery")
    if final == "fail":
        raise tools.ToolError("סוכן הבקרה מצא בעיה בקובץ: " + "; ".join(
            c["name"] for c in rounds[-1]["checks"] if c["status"] == "fail"), "verify_failed")
    return {"path": exp["path"], "verification": final, "report": rep}
