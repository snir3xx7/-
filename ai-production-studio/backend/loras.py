"""LoRA library: small add-on files that teach the image/video model a character, a style or a look.

The user adds LoRA files that already sit on the computer (the ComfyUI loras folder, the Hugging Face
cache, or a folder they approved). Nothing is downloaded or copied. Each LoRA gets:
  - the model family it was made for (a FLUX LoRA does nothing good in Wan),
  - words in the user's language that call it ("אנימה", "דנה", "וינטג׳"),
  - an optional trigger word that is added to the prompt, and a strength.

When a production starts, the studio picks the LoRAs whose words appear in the request (and, per shot,
in the shot's description); "בלי לורה" turns this off. Each engine gets only the LoRAs made for its
model family, through its own documented options:
  ComfyUI  → LoraLoaderModelOnly nodes put between the model loader and what used it,
  MLX      → --lora-paths/--lora-scales, only when the command's --help lists them,
  LTX      → --lora PATH STRENGTH, only when `generate --help` lists --lora.
"""
import json
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config, db, security

FAMILIES: Dict[str, str] = {"flux1": "FLUX.1", "flux2": "FLUX.2", "zimage": "Z-Image", "qwen": "Qwen-Image",
                            "sdxl": "SDXL / SD", "wan": "Wan 2.x", "ltx": "LTX-2.3"}
# order matters: the more specific names first
_FAMILY_WORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("flux2", ("flux.2", "flux2", "flux-2", "flux_2")), ("zimage", ("z-image", "zimage", "z_image")),
    ("qwen", ("qwen",)), ("ltx", ("ltx",)), ("wan", ("wan2", "wan_2", "wan-2", "wan")),
    ("flux1", ("flux",)), ("sdxl", ("sdxl", "sd_xl", "sd1.5", "sd15", "pony", "illustrious")),
]
MAX_PER_SHOT = 3
OFF_RE = re.compile(r"בלי\s+(?:לורה|lora|לורות)", re.I)
_lock = threading.Lock()


class LoraError(ValueError):
    pass


def _lib_path() -> Path:
    return config.DATA_DIR / "loras.json"


def library() -> List[Dict[str, Any]]:
    try:
        return json.loads(_lib_path().read_text(encoding="utf-8")) or []
    except (OSError, ValueError):
        return []


def _save(items: List[Dict[str, Any]]) -> None:
    p = _lib_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def family_of(text: str) -> str:
    t = (text or "").lower()
    for fam, words in _FAMILY_WORDS:
        if any(w in t for w in words):
            return fam
    return ""


# ---------------------------------------------------------------- where LoRA files may come from

def comfy_lora_dir() -> Optional[Path]:
    d = (config.load_settings().get("comfyui") or {}).get("dir") or ""
    p = Path(d) / "models" / "loras" if d else None
    return p if p and p.is_dir() else None


def roots() -> List[Path]:
    out: List[Path] = []
    c = comfy_lora_dir()
    if c:
        out.append(c)
    hf = Path.home() / ".cache" / "huggingface" / "hub"
    if hf.is_dir():
        out.append(hf)
    for f in config.load_settings().get("allowed_folders") or []:
        if os.path.isdir(f):
            out.append(Path(f))
    seen, res = set(), []
    for r in out:
        rp = os.path.realpath(r)
        if rp not in seen:
            seen.add(rp)
            res.append(Path(rp))
    return res


def check_path(path: str) -> Path:
    """An existing .safetensors file inside one of the approved places, after following links."""
    if not path or not os.path.isabs(path):
        raise LoraError("צריך נתיב מלא לקובץ")
    real = Path(os.path.realpath(path))
    if real.suffix.lower() != ".safetensors" or not real.is_file():
        raise LoraError("רק קובץ ‎.safetensors‎ שקיים במחשב")
    for r in roots():
        try:
            real.relative_to(r)
            return real
        except ValueError:
            continue
    raise LoraError("הקובץ לא נמצא בתיקייה מאושרת (תיקיית ה־loras של ComfyUI, מטמון Hugging Face, "
                    "או תיקייה שאישרת בהגדרות ← דיסק וקבצים)")


def candidates(limit: int = 400) -> List[Dict[str, Any]]:
    """LoRA-looking files in the approved places (names and sizes only; nothing is opened)."""
    have = {os.path.realpath(x["path"]) for x in library()}
    found: List[Dict[str, Any]] = []
    for r in roots():
        base = len(r.parts)
        for dp, dns, fns in os.walk(r, followlinks=False):
            if len(Path(dp).parts) - base >= 6:
                dns[:] = []
            dns[:] = [d for d in dns if not d.startswith(".") and d != "blobs"]
            for fn in fns:
                if not fn.lower().endswith(".safetensors"):
                    continue
                p = Path(dp) / fn
                real = os.path.realpath(p)
                try:
                    size = os.path.getsize(real)
                except OSError:
                    continue
                low = str(p).lower()
                # in the HF cache only files that call themselves a LoRA; in the loras folder everything
                if "huggingface" in str(r) and "lora" not in low:
                    continue
                if size > 4 * 1024 ** 3:  # a LoRA is small; this is a whole model
                    continue
                found.append({"path": str(p), "name": fn, "size": size, "family": family_of(low),
                              "added": real in have})
                if len(found) >= limit:
                    return found
    return found


# ---------------------------------------------------------------- the library

def _clean(data: Dict[str, Any], cur: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    d = {**(cur or {}), **data}
    path = str(check_path(str(d.get("path") or "")))
    fam = str(d.get("family") or "")
    if fam not in FAMILIES:
        raise LoraError("צריך לבחור לאיזה מודל ה־LoRA נועד")
    words = d.get("keywords") or []
    if isinstance(words, str):
        words = re.split(r"[,،\n]", words)
    words = [w.strip()[:40] for w in words if w and w.strip()][:20]
    name = str(d.get("name") or Path(path).stem).strip()[:80]
    trig = str(d.get("trigger") or "").strip()[:120]
    if re.search(r"[<>{}\\]", trig):
        raise LoraError("מילת ההפעלה מכילה תווים לא חוקיים")
    try:
        strength = max(0.05, min(2.0, float(d.get("strength", 0.8))))
    except (TypeError, ValueError):
        strength = 0.8
    return {"id": d.get("id") or db.new_id("lo_"), "name": name, "path": path, "family": fam,
            "keywords": words, "trigger": trig, "strength": round(strength, 2),
            "note": str(d.get("note") or "")[:300], "always": bool(d.get("always")),
            "enabled": bool(d.get("enabled", True))}


def add(data: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        items = library()
        rec = _clean({k: v for k, v in data.items() if k != "id"})
        if any(os.path.realpath(x["path"]) == rec["path"] for x in items):
            raise LoraError("הקובץ הזה כבר בספרייה")
        items.append(rec)
        _save(items)
    security.audit("user", "lora.add", rec["name"], {"family": rec["family"], "keywords": rec["keywords"]})
    return rec


def update(lid: str, data: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        items = library()
        i = next((n for n, x in enumerate(items) if x["id"] == lid), None)
        if i is None:
            raise LoraError("לא נמצא")
        items[i] = _clean({k: v for k, v in data.items() if k not in ("id", "path")}, items[i])
        _save(items)
    security.audit("user", "lora.update", items[i]["name"])
    return items[i]


def remove(lid: str) -> None:
    """Removes the entry only; the file on disk is never touched."""
    with _lock:
        items = [x for x in library() if x["id"] != lid]
        _save(items)
    security.audit("user", "lora.remove", lid)


# ---------------------------------------------------------------- choosing

def _norm(s: str) -> str:
    return re.sub(r"[֑-ׇ׳'\"״]", "", (s or "").lower())


def pick(text: str, llm_ok: bool = False) -> List[Dict[str, Any]]:
    """The LoRAs this request asks for, with the reason. Words first; the local model only when no word
    matched and it is available, and it may only choose ids from the library."""
    items = [x for x in library() if x.get("enabled", True)]
    if not items or OFF_RE.search(text or ""):
        return []
    t = _norm(text)
    out: List[Dict[str, Any]] = []
    for x in items:
        hit = next((w for w in x.get("keywords") or [] if _norm(w) and _norm(w) in t), None)
        if not hit and x["name"] and _norm(x["name"]) in t:
            hit = x["name"]
        if hit:
            out.append({"id": x["id"], "name": x["name"], "why": f"כתבת ״{hit}״"})
        elif x.get("always"):
            out.append({"id": x["id"], "name": x["name"], "why": "מסומן ״תמיד״"})
    if not any(o["why"].startswith("כתבת") for o in out) and llm_ok and any(x.get("note") for x in items):
        try:
            from . import llm
            menu = [{"id": x["id"], "name": x["name"], "about": x.get("note"), "words": x.get("keywords")}
                    for x in items]
            ans = llm.chat_json("You pick style/character add-ons (LoRAs) for a video request. Choose ONLY ids "
                                "from the list that clearly fit the request; none is a fine answer. "
                                'Return JSON {"ids": [...], "why_he": "short Hebrew reason"}.',
                                json.dumps({"request": text[:2000], "list": menu}, ensure_ascii=False),
                                actor="agent:visual", timeout=60)
            ok = {x["id"]: x for x in items}
            for i in (ans.get("ids") or [])[:MAX_PER_SHOT]:
                if i in ok and all(o["id"] != i for o in out):
                    out.append({"id": i, "name": ok[i]["name"],
                                "why": "המודל המקומי: " + str(ans.get("why_he") or "מתאים לבקשה")[:120]})
        except Exception:  # noqa: BLE001 — the words already decided; the model is only a helper
            pass
    return out[:MAX_PER_SHOT * 2]


def choose_for_production(doc: Dict[str, Any], text: str, llm_ok: bool) -> Dict[str, Any]:
    off = bool(OFF_RE.search(text or ""))
    return {"auto": not off, "chosen": [] if off else pick(text, llm_ok)}


def for_shot(doc: Dict[str, Any], shot_text: str, family: str) -> List[Dict[str, Any]]:
    """The library entries to use for one picture/take: what the production chose, plus what this shot's
    own words call (a character LoRA only in the shots with that character), for this model family only."""
    st = doc.get("loras") or {}
    if st.get("auto") is False or not family:
        return []
    ids = [c["id"] for c in st.get("chosen") or []]
    ids += [c["id"] for c in pick(shot_text) if c["id"] not in ids]
    by = {x["id"]: x for x in library() if x.get("enabled", True)}
    res = [by[i] for i in ids if i in by and by[i]["family"] == family]
    return [x for x in res if os.path.isfile(x["path"])][:MAX_PER_SHOT]


def skipped_for(doc: Dict[str, Any], family: str) -> List[str]:
    """Chosen LoRAs that this engine cannot use (made for another model)."""
    by = {x["id"]: x for x in library()}
    return [f"{by[c['id']]['name']} (נועד ל־{FAMILIES.get(by[c['id']]['family'])})"
            for c in (doc.get("loras") or {}).get("chosen") or [] if c["id"] in by and by[c["id"]]["family"] != family]


def add_triggers(prompt: str, entries: List[Dict[str, Any]]) -> str:
    words = [e["trigger"] for e in entries if e.get("trigger") and e["trigger"].lower() not in prompt.lower()]
    return (", ".join(words) + ", " + prompt) if words else prompt


# ---------------------------------------------------------------- engines

def comfy_family(wf_api: Dict[str, Any]) -> str:
    names = [str(v) for n in wf_api.values() for k, v in (n.get("inputs") or {}).items()
             if k in ("unet_name", "ckpt_name") and isinstance(v, str)]
    return family_of(" ".join(names))


LOADERS = {"UNETLoader", "CheckpointLoaderSimple", "UnetLoaderGGUF", "UNETLoaderGGUF"}


def comfy_apply(wf_api: Dict[str, Any], entries: List[Dict[str, Any]], log=None) -> Dict[str, Any]:
    """Put a LoraLoaderModelOnly chain after every model loader and point what used the loader's model to
    the end of the chain. Only files inside ComfyUI's own loras folder can be named there."""
    ldir = comfy_lora_dir()
    if not entries:
        return wf_api
    if not ldir:
        if log:
            log("LoRA לא הופעל ב־ComfyUI: לא ידועה תיקיית ComfyUI (הגדרות ← מנועים)")
        return wf_api
    usable = []
    for e in entries:
        try:
            usable.append((e, str(Path(os.path.realpath(e["path"])).relative_to(os.path.realpath(ldir)))))
        except ValueError:
            if log:
                log(f"LoRA «{e['name']}» דולג: ב־ComfyUI הקובץ צריך להיות בתוך {ldir}")
    if not usable:
        return wf_api
    out = json.loads(json.dumps(wf_api))
    nxt = max([int(k) for k in out if str(k).isdigit()] or [0]) + 1
    for lid, node in list(out.items()):
        if node.get("class_type") not in LOADERS:
            continue
        prev = [lid, 0]
        made = []
        for e, rel in usable:
            nid = str(nxt)
            nxt += 1
            out[nid] = {"class_type": "LoraLoaderModelOnly",
                        "inputs": {"model": prev, "lora_name": rel, "strength_model": e["strength"]},
                        "_meta": {"title": "LoRA: " + e["name"]}}
            made.append(nid)
            prev = [nid, 0]
        for nid, n in out.items():
            if nid in made:
                continue
            for k, v in (n.get("inputs") or {}).items():
                if isinstance(v, list) and len(v) == 2 and str(v[0]) == str(lid) and v[1] == 0:
                    n["inputs"][k] = list(prev)
    return out


_ltx_help: Dict[str, bool] = {}


def ltx_supports(cmd: str) -> bool:
    if cmd not in _ltx_help:
        try:
            r = subprocess.run([cmd, "generate", "--help"], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL)
            _ltx_help[cmd] = r.returncode == 0 and "--lora" in (r.stdout + r.stderr)
        except Exception:  # noqa: BLE001
            _ltx_help[cmd] = False
    return _ltx_help[cmd]


def status() -> Dict[str, Any]:
    return {"items": library(), "families": FAMILIES, "roots": [str(r) for r in roots()]}
