"""Media operations through FFprobe/FFmpeg: metadata, frames, contact sheets,
estimated cuts, audio analysis (pure Python, no extra packages), technical QC
and the clearly-labelled demo assets."""
import array
import json
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import tools

Log = Optional[Callable[[str], None]]


def probe(path: Path) -> Dict[str, Any]:
    rc, out, err = tools.run([tools.ffprobe(), "-v", "error", "-print_format", "json", "-show_format",
                              "-show_streams", str(path)], timeout=60)
    if rc != 0:
        raise tools.ToolError("הקובץ לא נפתח ב־FFprobe: " + err.strip()[-300:], "decode_error")
    data = json.loads(out or "{}")
    fmt = data.get("format", {})
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    res: Dict[str, Any] = {"duration": _f(fmt.get("duration")), "format": fmt.get("format_name"),
                           "size": int(fmt.get("size") or 0), "has_video": bool(v), "has_audio": bool(a)}
    if v:
        res.update({"width": v.get("width"), "height": v.get("height"), "vcodec": v.get("codec_name"),
                    "fps": _rate(v.get("avg_frame_rate") or v.get("r_frame_rate")),
                    "nb_frames": int(v.get("nb_frames") or 0) or None,
                    "pix_fmt": v.get("pix_fmt"), "color_transfer": v.get("color_transfer"),
                    "hdr": v.get("color_transfer") in ("arib-std-b67", "smpte2084")})
        rot = 0
        try:
            rot = int(float((v.get("tags") or {}).get("rotate") or 0))
            for sd in v.get("side_data_list") or []:
                if "rotation" in sd:
                    rot = int(float(sd["rotation"]))
        except (TypeError, ValueError):
            rot = 0
        if rot % 180:
            # phone videos: stored landscape + rotation flag; FFmpeg auto-rotates when decoding
            res["width"], res["height"] = res["height"], res["width"]
            res["rotation"] = rot
        if res.get("duration") is None:
            res["duration"] = _f(v.get("duration"))
    if a:
        res.update({"acodec": a.get("codec_name"), "sample_rate": int(a.get("sample_rate") or 0),
                    "channels": a.get("channels"), "audio_duration": _f(a.get("duration"))})
    return res


def _f(x) -> Optional[float]:
    try:
        return round(float(x), 3)
    except Exception:
        return None


def _rate(r: Optional[str]) -> Optional[float]:
    if not r or r == "0/0":
        return None
    try:
        n, d = r.split("/")
        return round(float(n) / float(d), 3) if float(d) else None
    except Exception:
        return _f(r)


def frame_at(src: Path, t: float, dst: Path, width: int = 480) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", str(src),
                            "-frames:v", "1", "-vf", f"scale={width}:-2", str(dst)], timeout=60)
    if rc != 0 or not dst.exists():
        raise tools.ToolError("חילוץ פריים נכשל: " + err[-200:], "decode_error")
    return dst


def image_thumb(src: Path, dst: Path, width: int = 480) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(src), "-frames:v", "1",
                            "-vf", f"scale='min({width},iw)':-2", str(dst)], timeout=60)
    if rc != 0:
        raise tools.ToolError("יצירת תמונה ממוזערת נכשלה: " + err[-200:], "decode_error")
    return dst


def contact_sheet(src: Path, dst: Path, duration: float, cols: int = 4, rows: int = 4) -> Path:
    n = cols * rows
    step = max(duration / n, 0.04)
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-i", str(src), "-vf",
                            f"fps=1/{step:.3f},scale=320:-2,tile={cols}x{rows}:padding=4:color=black",
                            "-frames:v", "1", str(dst)], timeout=300)
    if rc != 0:
        raise tools.ToolError("דף תמונות ממוזערות נכשל: " + err[-200:], "decode_error")
    return dst


def scene_cuts(src: Path, threshold: float = 0.3, log: Log = None, cancel=None) -> List[float]:
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", "-i", str(src), "-an", "-vf",
                            f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"], timeout=1800, log=log,
                           cancel_check=cancel)
    cuts = [float(m.group(1)) for m in re.finditer(r"pts_time:([0-9.]+)", err)]
    return sorted(set(round(c, 3) for c in cuts))


def image_blank(src: Path) -> Optional[str]:
    """A picture that is all black (or one flat colour) is a failed render, not a result. Returns why, or None."""
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", "-i", str(src), "-vf", "signalstats,metadata=print",
                            "-frames:v", "1", "-f", "null", "-"], timeout=60)
    g = lambda k: [float(m.group(1)) for m in re.finditer(rf"lavfi\.signalstats\.{k}=([0-9.]+)", err)]  # noqa: E731
    lo, hi, avg = g("YMIN"), g("YMAX"), g("YAVG")
    if not hi:
        return None
    if hi[0] <= 20:
        return f"התמונה שחורה לגמרי (בהירות מקסימלית {hi[0]:.0f}/255)"
    if hi[0] - lo[0] <= 3:
        return f"התמונה בצבע אחיד בלי שום פרט (בהירות {avg[0]:.0f}/255)"
    return None


def luma_stats(src: Path, start: float, dur: float) -> Dict[str, float]:
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", "-ss", f"{start:.3f}", "-t", f"{max(dur, 0.1):.3f}",
                            "-i", str(src), "-an", "-vf", "fps=4,signalstats,metadata=print", "-f", "null", "-"],
                           timeout=300)
    ys = [float(m.group(1)) for m in re.finditer(r"lavfi\.signalstats\.YAVG=([0-9.]+)", err)]
    sats = [float(m.group(1)) for m in re.finditer(r"lavfi\.signalstats\.SATAVG=([0-9.]+)", err)]
    diffs = [float(m.group(1)) for m in re.finditer(r"lavfi\.signalstats\.YDIF=([0-9.]+)", err)]
    avg = lambda a: round(sum(a) / len(a), 2) if a else None  # noqa: E731
    return {"yavg": avg(ys), "sat": avg(sats), "ydif": avg(diffs[1:] if len(diffs) > 1 else diffs)}


def _span(rng: Optional[Tuple[float, float]]) -> List[str]:
    return ["-ss", f"{rng[0]:.3f}", "-t", f"{max(0.1, rng[1] - rng[0]):.3f}"] if rng else []


def detect_intervals(src: Path, kind: str, log: Log = None,
                     rng: Optional[Tuple[float, float]] = None) -> List[Dict[str, float]]:
    if kind == "black":
        vf = "blackdetect=d=0.2:pix_th=0.10"
        pat = r"black_start:([0-9.]+) black_end:([0-9.]+)"
    else:
        vf = "freezedetect=n=0.003:d=0.8"
        pat = None
    rc, _, err = tools.run([tools.ffmpeg(), "-hide_banner", *_span(rng), "-i", str(src), "-an", "-vf", vf,
                            "-f", "null", "-"], timeout=1800, log=log)
    off = rng[0] if rng else 0.0
    res = []
    if kind == "black":
        for m in re.finditer(pat, err):
            res.append({"start": float(m.group(1)) + off, "end": float(m.group(2)) + off})
    else:
        starts = [float(m.group(1)) for m in re.finditer(r"freeze_start: ([0-9.]+)", err)]
        ends = [float(m.group(1)) for m in re.finditer(r"freeze_end: ([0-9.]+)", err)]
        for i, s in enumerate(starts):
            res.append({"start": s + off, "end": ends[i] + off if i < len(ends) else None})
    return res


def decode_check(src: Path, log: Log = None, rng: Optional[Tuple[float, float]] = None) -> List[str]:
    rc, _, err = tools.run([tools.ffmpeg(), "-v", "error", *_span(rng), "-i", str(src), "-f", "null", "-"],
                           timeout=3600, log=log)
    lines = [l for l in err.splitlines() if l.strip()]
    if rc != 0 and not lines:
        lines = [f"rc={rc}"]
    return lines[:20]


# ---------------------------------------------------------------- audio analysis

SR = 11025
HOP = 256


def _pcm(src: Path) -> array.array:
    rc, _, err = 0, "", ""
    import subprocess
    p = subprocess.run([tools.ffmpeg(), "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                       capture_output=True, timeout=600, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise tools.ToolError("פענוח האודיו נכשל: " + p.stderr.decode("utf-8", "replace")[-200:], "decode_error")
    a = array.array("h")
    a.frombytes(p.stdout[: len(p.stdout) // 2 * 2])
    return a


def analyze_audio(src: Path, log: Log = None) -> Dict[str, Any]:
    """Measured: RMS energy, onset envelope, silences, peaks.
    Estimated: tempo (per window), beat grid, accents, section boundaries."""
    pcm = _pcm(src)
    n = len(pcm)
    if n < SR:
        raise tools.ToolError("האודיו קצר מדי לניתוח (פחות משנייה)", "bad_input")
    dur = n / SR
    frames = n // HOP
    rms: List[float] = []
    peak_abs = 0
    for i in range(frames):
        seg = pcm[i * HOP:(i + 1) * HOP]
        s = 0
        for v in seg:
            s += v * v
        m = max(seg) if seg else 0
        mn = -min(seg) if seg else 0
        peak_abs = max(peak_abs, m, mn)
        rms.append(math.sqrt(s / HOP) / 32768.0)
    fps = SR / HOP
    db_ = [20 * math.log10(r + 1e-6) for r in rms]
    # onset envelope: positive change in log energy, lightly smoothed
    onset = [0.0] + [max(0.0, db_[i] - db_[i - 1]) for i in range(1, frames)]
    onset = _smooth(onset, 2)
    if log:
        log(f"פוענחו {dur:.1f} שניות, {frames} חלונות אנרגיה")

    # tempo per 8 s window by autocorrelation (60-180 BPM)
    def tempo_of(env: List[float]) -> Optional[float]:
        if len(env) < fps * 3:
            return None
        mean = sum(env) / len(env)
        e = [v - mean for v in env]
        best, best_lag = 0.0, None
        lo, hi = int(fps * 60 / 180), int(fps * 60 / 60)
        for lag in range(lo, min(hi, len(e) - 1)):
            c = 0.0
            for i in range(len(e) - lag):
                c += e[i] * e[i + lag]
            c /= (len(e) - lag)
            # mild preference for 90-140 BPM range to reduce octave errors
            bpm = 60 * fps / lag
            w = 1.0 if 85 <= bpm <= 150 else 0.85
            if c * w > best:
                best, best_lag = c * w, lag
        return round(60 * fps / best_lag, 1) if best_lag else None

    win = int(fps * 8)
    tempos = []
    for st in range(0, max(1, frames - win // 2), win // 2):
        t = tempo_of(onset[st:st + win])
        if t:
            tempos.append({"t": round(st / fps, 2), "bpm": t})
    bpms = sorted(x["bpm"] for x in tempos)
    median_bpm = bpms[len(bpms) // 2] if bpms else None
    variable = bool(bpms) and (bpms[-1] - bpms[0]) > max(6.0, 0.08 * (median_bpm or 100))

    # beats: walk the onset envelope with the local period, snapping to peaks
    beats: List[float] = []
    if median_bpm:
        t = 0.0
        # start at first strong onset
        thr = sorted(onset)[int(len(onset) * 0.9)] if onset else 0
        first = next((i for i, v in enumerate(onset) if v >= thr), 0)
        i = first
        while i < frames:
            local = next((x["bpm"] for x in reversed(tempos) if x["t"] <= i / fps), median_bpm)
            period = fps * 60 / local
            lo, hi = int(i - period * 0.1), int(i + period * 0.1) + 1
            window = onset[max(0, lo):min(frames, hi)]
            if window:
                j = max(range(len(window)), key=lambda k: window[k]) + max(0, lo)
                beats.append(round(j / fps, 3))
                i = int(j + period)
            else:
                i = int(i + period)
    # accents: strongest onsets, at least 1.5 s apart
    order = sorted(range(frames), key=lambda k: onset[k], reverse=True)
    accents: List[float] = []
    for k in order:
        t = k / fps
        if onset[k] <= 0:
            break
        if all(abs(t - a) > 1.5 for a in accents):
            accents.append(round(t, 2))
        if len(accents) >= max(4, int(dur / 6)):
            break
    accents.sort()
    # silences (below -45 dBFS for >= 0.4 s)
    silences = []
    run_start = None
    for i, d in enumerate(db_):
        if d < -45:
            if run_start is None:
                run_start = i
        else:
            if run_start is not None and (i - run_start) / fps >= 0.4:
                silences.append({"start": round(run_start / fps, 2), "end": round(i / fps, 2)})
            run_start = None
    if run_start is not None and (frames - run_start) / fps >= 0.4:
        silences.append({"start": round(run_start / fps, 2), "end": round(dur, 2)})
    # energy curve in 0.5 s steps, and section boundaries by energy novelty
    step = max(1, int(fps / 2))
    energy = []
    for i in range(0, frames, step):
        seg = rms[i:i + step]
        energy.append(round(sum(seg) / len(seg), 5))
    sm = _smooth(energy, 3)
    min_len = 4.0 if dur >= 24 else max(2.5, dur / 6)
    nov = [abs(sm[i + 2] - sm[i - 2]) if 2 <= i < len(sm) - 2 else 0 for i in range(len(sm))]
    cand = sorted(range(len(nov)), key=lambda k: nov[k], reverse=True)
    bounds: List[float] = []
    for k in cand:
        t = k * 0.5
        if nov[k] <= 0 or t < min_len or t > dur - min_len:
            continue
        if all(abs(t - b) >= min_len for b in bounds):
            bounds.append(t)
        if len(bounds) >= max(1, int(dur / 10)):
            break
    # snap boundaries to nearest beat if close
    snapped = []
    for b in sorted(bounds):
        nb = min(beats, key=lambda x: abs(x - b)) if beats else b
        snapped.append(round(nb if abs(nb - b) < 0.6 else b, 2))
    edges = [0.0] + snapped + [round(dur, 2)]
    sections = []
    for i in range(len(edges) - 1):
        a, b = edges[i], edges[i + 1]
        seg = energy[int(a * 2):max(int(a * 2) + 1, int(b * 2))]
        sections.append({"id": f"sec{i + 1}", "start": a, "end": b, "energy": round(sum(seg) / max(1, len(seg)), 5)})
    _label_sections(sections)
    peaks = _peaks(pcm, 800)
    peak_db = round(20 * math.log10(peak_abs / 32768.0 + 1e-9), 2)
    return {
        "duration": round(dur, 3), "sample_rate_analyzed": SR, "peak_dbfs": peak_db,
        "tempo": {"bpm_median": median_bpm, "variable": variable, "windows": tempos,
                  "kind": "estimate"},
        "beats": beats, "accents": accents, "silences": silences, "energy": energy,
        "sections": sections, "waveform": peaks,
        "what_was_analyzed_he": "כל האודיו פוענח לערוץ מונו ב־11kHz; נמדדו אנרגיה, שיאים ושקטים. "
                                "BPM, פעימות, הדגשות וגבולות מקטעים הם הערכות שניתן לתקן ביד. "
                                "לא בוצע תמלול ולא זוהו מילים.",
    }


def _smooth(a: List[float], r: int) -> List[float]:
    out = []
    for i in range(len(a)):
        seg = a[max(0, i - r):i + r + 1]
        out.append(sum(seg) / len(seg))
    return out


def _peaks(pcm: array.array, n: int) -> List[float]:
    if not pcm:
        return []
    size = max(1, len(pcm) // n)
    res = []
    for i in range(0, len(pcm), size):
        seg = pcm[i:i + size]
        res.append(round(max(abs(max(seg)), abs(min(seg))) / 32768.0, 3))
    return res[:n]


def _label_sections(sections: List[Dict[str, Any]]) -> None:
    if not sections:
        return
    es = sorted(s["energy"] for s in sections)
    hi = es[int(len(es) * 0.67)] if len(es) > 2 else es[-1]
    for i, s in enumerate(sections):
        if i == 0 and len(sections) > 2 and s["energy"] < hi:
            lab = "פתיחה"
        elif i == len(sections) - 1 and len(sections) > 2 and s["energy"] < hi:
            lab = "סיום"
        elif s["energy"] >= hi:
            lab = "פזמון"
        else:
            lab = "בית"
        s["label"] = lab
        s["label_source"] = "estimate"
    # a lower-energy middle section after a chorus late in the song → bridge
    for i in range(2, len(sections) - 1):
        if sections[i]["label"] == "בית" and sections[i - 1]["label"] == "פזמון" and i >= len(sections) * 0.6:
            sections[i]["label"] = "גשר"


# ---------------------------------------------------------------- technical QC

def technical_qc(path: Path, spec: Dict[str, Any], log: Log = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []

    def add(name, ok, detail, at=None, severity="error"):
        checks.append({"name": name, "status": "pass" if ok else severity if severity in ("warn", "info") else "fail",
                       "detail": detail, "at": at})

    try:
        meta = probe(path)
    except tools.ToolError as e:
        add("נפתח", False, str(e))
        return {"status": "fail", "checks": checks, "meta": None}
    add("נפתח", True, f"{meta.get('vcodec')} {meta.get('width')}x{meta.get('height')}")
    if not meta.get("has_video"):
        add("ערוץ וידאו", False, "אין ערוץ וידאו בקובץ")
        return {"status": "fail", "checks": checks, "meta": meta}
    dur = meta.get("duration") or 0
    target = float(spec.get("duration") or 0)
    if target:
        add("אורך", dur + 0.05 >= target, f"{dur:.2f} ש׳ (יעד {target:.2f} ש׳)")
    w, h = spec.get("width"), spec.get("height")
    if w and h:
        ok_res = meta.get("width") == w and meta.get("height") == h
        # a model renders at its own size; the edit scales every clip to the delivery size, so a different size
        # (same aspect) is information, not a reason to render again — the same settings give the same size
        small = (meta.get("width") or 0) * 2 < w
        add("רזולוציה", ok_res, f"{meta.get('width')}x{meta.get('height')} (יעד {w}x{h})" +
            ("" if ok_res else " — יוגדל לגודל היעד בעריכה" + (" (פחות מחצי מהיעד: החדות תיפגע)" if small else "")),
            severity="warn" if small else "info")
        ar_ok = abs(meta["width"] / meta["height"] - w / h) < 0.02
        add("יחס מסך", ar_ok, f"{meta['width'] / meta['height']:.3f} (יעד {w / h:.3f})")
    if spec.get("fps"):
        fps_ok = abs((meta.get("fps") or 0) - spec["fps"]) < 0.6
        add("FPS", fps_ok, f"{meta.get('fps')} (יעד {spec['fps']})" + ("" if fps_ok else " — מותאם בעריכה"),
            severity="info")
    rng = spec.get("range")  # footage takes: check only the part that is used
    errs = decode_check(path, log, rng)
    add("פענוח מלא", not errs, "ללא שגיאות פענוח" if not errs else "; ".join(errs[:3]))
    blacks = detect_intervals(path, "black", log, rng)
    add("פריימים שחורים", not blacks, "לא נמצאו" if not blacks else f"{len(blacks)} קטעים",
        at=blacks[0]["start"] if blacks else None, severity="warn")
    freezes = detect_intervals(path, "freeze", log, rng)
    add("פריימים קפואים", not freezes, "לא נמצאו" if not freezes else f"{len(freezes)} קטעים",
        at=freezes[0]["start"] if freezes else None, severity="warn")
    status = "fail" if any(c["status"] == "fail" for c in checks) else \
        ("warn" if any(c["status"] == "warn" for c in checks) else "pass")
    return {"status": status, "checks": checks, "meta": meta}


# ---------------------------------------------------------------- demo assets

def _font() -> Optional[str]:
    for f in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
              "/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(f).exists():
            return f
    return None


def _label_filter(text: str, size: int = 48, y: str = "h-th-40") -> str:
    if "drawtext" not in tools.ffmpeg_filters():
        return ""
    font = _font()
    if not font:
        return ""
    safe = re.sub(r"[^A-Za-z0-9 #._\-]", "", text)
    return (f",drawtext=fontfile='{font}':text='{safe}':fontsize={size}:fontcolor=white:"
            f"box=1:boxcolor=black@0.55:boxborderw=12:x=(w-tw)/2:y={y}")


def demo_clip(dst: Path, label: str, duration: float, w: int, h: int, fps: int, hue: int, log: Log = None,
              cancel=None) -> Path:
    """Synthetic test footage (moving gradient). Always labelled DEMO."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    src = (f"gradients=s={w}x{h}:r={fps}:d={duration:.3f}:c0=0x{hue:06x}:c1=0x101018:speed=0.02:type=radial,"
           f"format=yuv420p")
    vf = "hue=h=t*8" + _label_filter("DEMO " + label, max(24, h // 18)) + _label_filter("not model output",
                                                                                        max(16, h // 36), "40")
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", src, "-vf", vf,
                            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-t", f"{duration:.3f}",
                            str(dst)], timeout=600, log=log, cancel_check=cancel)
    if rc != 0:
        # older ffmpeg without the gradients source
        rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i",
                                f"testsrc2=s={w}x{h}:r={fps}:d={duration:.3f}", "-vf",
                                "format=yuv420p" + _label_filter("DEMO " + label, max(24, h // 18)),
                                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(dst)],
                               timeout=600, log=log, cancel_check=cancel)
    if rc != 0:
        raise tools.ToolError("יצירת קליפ דמו נכשלה: " + err[-300:], "render_failed")
    return dst


def demo_image(dst: Path, kind: str, w: int = 1280, h: int = 720) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if kind == "object":
        src = f"color=c=0x2b2f3a:s={w}x{h}"
        vf = (f"drawbox=x={w // 2 - 120}:y={h // 2 - 160}:w=240:h=320:color=0xc9a227:t=fill,"
              f"drawbox=x={w // 2 - 120}:y={h // 2 - 160}:w=240:h=40:color=0x8a6d10:t=fill")
    else:
        src = f"gradients=s={w}x{h}:c0=0xffb347:c1=0x1a1033:x0=0:y0=0:x1={w}:y1={h}:d=1"
        vf = "format=rgb24"
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", src, "-vf", vf,
                            "-frames:v", "1", str(dst)], timeout=60)
    if rc != 0:
        tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x884422:s={w}x{h}",
                   "-frames:v", "1", str(dst)], timeout=60)
    return dst


def demo_song(dst: Path, duration: float = 24.0, bpm: float = 100.0) -> Path:
    """A synthetic test track: quiet intro, louder 'chorus', soft ending.
    Labelled as a test signal; not music from any real source."""
    beat = 60.0 / bpm
    third = duration / 3
    expr = (f"(0.15+0.35*between(t,{third:.2f},{2 * third:.2f}))*sin(2*PI*220*t)*(1+0.2*sin(2*PI*0.5*t))"
            f"+(0.25+0.35*between(t,{third:.2f},{2 * third:.2f}))*exp(-30*mod(t,{beat:.4f}))*sin(2*PI*60*t)")
    rc, _, err = tools.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i",
                            f"aevalsrc='{expr}':s=44100:d={duration:.2f}", "-ac", "2", "-c:a", "pcm_s16le", str(dst)],
                           timeout=120)
    if rc != 0:
        raise tools.ToolError("יצירת אודיו בדיקה נכשלה: " + err[-200:], "render_failed")
    return dst
