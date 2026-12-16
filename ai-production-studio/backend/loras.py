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
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config, db, security

FAMILIES: Dict[str, str] = {"flux1": "FLUX.1", "flux2": "FLUX.2", "zimage": "Z-Image", "qwen": "Qwen-Image",
                            "sdxl": "SDXL / SD", "wan": "Wan 2.x", "ltx": "LTX-2.3",
                            "h3": "MiniMax H3"}
# order matters: the more specific names first
_FAMILY_WORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("flux2", ("flux.2", "flux2", "flux-2", "flux_2")), ("zimage", ("z-image", "zimage", "z_image")),
    ("h3", ("minimax", "_h3", "-h3", "h3_", "h3-", " h3")), ("qwen", ("qwen",)), ("ltx", ("ltx",)), ("wan", ("wan2", "wan_2", "wan-2", "wan")),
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


def uploads_dir() -> Path:
    return config.DATA_DIR / "loras"


def roots() -> List[Path]:
    out: List[Path] = []
    if uploads_dir().is_dir():
        out.append(uploads_dir())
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
    """What the request's words call, plus every LoRA the user uploaded into this project (that is why they
    uploaded it). Each engine later takes only those made for its own model."""
    off = bool(OFF_RE.search(text or ""))
    if off:
        return {"auto": False, "chosen": []}
    chosen = pick(text, llm_ok)
    by = {x["id"]: x for x in library() if x.get("enabled", True)}
    for lid in doc.get("lora_uploads") or []:
        if lid in by and all(c["id"] != lid for c in chosen):
            chosen.append({"id": lid, "name": by[lid]["name"], "why": "העלית את הקובץ לפרויקט"})
    return {"auto": True, "chosen": chosen}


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


# ---------------------------------------------------------------- an uploaded file: what model it is for

COMFY_FAMILIES = {"flux1", "flux2", "zimage", "qwen", "sdxl", "wan"}   # used through ComfyUI workflows
UPLOAD_SUBDIR = "studio-uploads"
MAX_UPLOAD = 3 * 1024 ** 3
DEFAULT_STRENGTH = {"flux1": 0.9, "flux2": 0.9, "zimage": 0.9, "qwen": 0.9, "sdxl": 0.8, "wan": 0.8, "ltx": 0.8,
                    "h3": 0.8}
# typical layer names of each model family inside a LoRA file (checked in this order)
_KEY_HINTS: List[Tuple[str, Tuple[str, ...]]] = [
    ("ltx", ("audio_attn", "audio_ff", "audio_to_video", "video_to_audio")),
    ("qwen", ("img_mlp", "txt_mlp", "img_mod", "txt_mod")),
    ("zimage", ("noise_refiner", "context_refiner")),
    ("flux1", ("double_blocks", "single_blocks", "single_transformer_blocks")),
    ("wan", ("cross_attn.k_img", "self_attn.q", "cross_attn.q", "blocks.0.ffn")),
    ("sdxl", ("input_blocks", "down_blocks", "lora_unet_", "lora_te")),
]
_GENERIC_TAGS = {"1girl", "1boy", "solo", "woman", "man", "girl", "boy", "person", "looking at viewer", "realistic",
                 "photo", "simple background", "white background", "smile", "upper body", "portrait"}
_NAME_NOISE = re.compile(r"^(?:v?\d+(?:\.\d+)*|lora|lyco|locon|safetensors|rank\d+|r\d+|e\d+|ep\d+|step\d+|"
                         r"fp16|bf16|fp8|final|model|i2v|t2v|14b|5b|1\.3b|dev|schnell|xl)$", re.I)


def read_header(path: Path) -> Tuple[Dict[str, Any], List[str]]:
    """The safetensors header only (metadata + tensor names); the weights are never read or run."""
    with open(path, "rb") as f:
        head = f.read(8)
        if len(head) != 8:
            raise LoraError("הקובץ קצר מדי — לא קובץ ‎.safetensors‎")
        n = int.from_bytes(head, "little")
        if n <= 1 or n > 64 * 1024 * 1024:
            raise LoraError("זה לא נראה כמו קובץ ‎.safetensors‎ תקין")
        try:
            h = json.loads(f.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise LoraError("כותרת הקובץ לא נקראה — לא קובץ ‎.safetensors‎ תקין")
    if not isinstance(h, dict):
        raise LoraError("כותרת הקובץ לא תקינה")
    meta = h.pop("__metadata__", None) or {}
    return ({str(k): str(v)[:20000] for k, v in meta.items()} if isinstance(meta, dict) else {}), list(h.keys())


def _top_tag(meta: Dict[str, Any]) -> str:
    try:
        freq = json.loads(meta.get("ss_tag_frequency") or "{}")
    except ValueError:
        return ""
    counts: Dict[str, int] = {}
    for tags in (freq.values() if isinstance(freq, dict) else []):
        for t, c in (tags.items() if isinstance(tags, dict) else []):
            t = str(t).strip()
            if t and t.lower() not in _GENERIC_TAGS:
                counts[t] = counts.get(t, 0) + int(c or 0)
    return max(counts, key=counts.get) if counts else ""


def inspect(path: Path, filename: str = "") -> Dict[str, Any]:
    """Which model the LoRA was made for, its trigger word, calling words and a strength, from the file itself:
    the training metadata first, then the layer names, then the file name. Nothing in the file is executed."""
    meta, keys = read_header(path)
    lora_like = any(("lora" in k.lower() or "alpha" in k.lower() or ".down" in k or "_down" in k) for k in keys[:4000])
    if not lora_like:
        raise LoraError("בקובץ אין שכבות LoRA — אולי זה מודל שלם ולא LoRA")
    fam, why = "", ""
    arch = " ".join(meta.get(k, "") for k in ("modelspec.architecture", "ss_base_model_version", "ss_sd_model_name",
                                               "modelspec.title", "base_model", "ss_base_model"))
    arch_l = arch.lower()
    if arch.strip():
        fam = family_of(arch) or ("sdxl" if re.search(r"stable-diffusion|sd_v1|sd_v2|\bsd1|\bsd2", arch_l) else "")
        why = "לפי נתוני האימון שבקובץ" if fam else ""
    if not fam:
        ks = " ".join(keys[:6000])
        fam = next((f for f, hints in _KEY_HINTS if any(h in ks for h in hints)), "")
        if fam == "flux1" and "flux2" in (filename or "").lower().replace(".", "").replace("-", "").replace("_", ""):
            fam = "flux2"
        why = "לפי מבנה השכבות בקובץ" if fam else ""
        by_name = family_of(filename)
        if by_name and by_name != fam and (not fam or fam in ("sdxl", "wan")):
            fam, why = by_name, "לפי שם הקובץ"
    if not fam:
        fam = family_of(filename)
        why = "לפי שם הקובץ" if fam else ""
    trig = (meta.get("modelspec.trigger_phrase") or meta.get("trigger_word") or meta.get("ss_trigger") or "").strip()
    if not trig:
        trig = _top_tag(meta)
    trig = re.sub(r"[<>{}\\]", "", trig)[:120]
    stem = Path(filename or path.name).stem
    words = [w for w in re.split(r"[\s_\-.()\[\]]+", stem) if w and not _NAME_NOISE.match(w)
             and family_of(w) == "" and len(w) > 1]
    title = (meta.get("modelspec.title") or meta.get("ss_output_name") or "").strip()
    name = (title or " ".join(words) or stem)[:80]
    keywords = list(dict.fromkeys([w.lower() for w in words] + ([trig] if trig and len(trig) < 40 else [])))[:12]
    return {"family": fam, "family_why": why, "family_label": FAMILIES.get(fam, ""), "trigger": trig,
            "keywords": keywords, "name": name, "strength": DEFAULT_STRENGTH.get(fam, 0.8),
            "rank": meta.get("ss_network_dim") or "", "trained_on": meta.get("ss_num_train_images") or ""}


def target_dir(family: str) -> Path:
    """Where an uploaded LoRA lives: ComfyUI can only use files inside its own loras folder, so LoRAs of the
    models it runs go to a separate sub-folder there (new files only, nothing is overwritten); the others
    (LTX, H3: given by full path) stay in the studio's folder."""
    c = comfy_lora_dir()
    if family in COMFY_FAMILIES and c:
        return c / UPLOAD_SUBDIR
    return uploads_dir()


def place_upload(tmp: Path, filename: str, extra_words: Any = None, name: str = "", family: str = "") -> Dict[str, Any]:
    """An uploaded file (already on disk at `tmp`): check it, find its model, move it to where that model's
    engine can use it, and add it to the library with its trigger word and calling words."""
    info = inspect(tmp, filename)
    fam = family if family in FAMILIES else info["family"]
    if not fam:
        return {"ok": False, "needs_family": True, "info": info, "tmp": tmp.name,
                "he": "לא הצלחתי לזהות לאיזה מודל ה־LoRA נועד. בחר מודל, והוא יתווסף."}
    d = target_dir(fam)
    d.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w.\-]+", "_", Path(filename).stem)[:80] or "lora"
    dst = d / f"{stem}.safetensors"
    i = 1
    while dst.exists():
        dst = d / f"{stem}-{i}.safetensors"
        i += 1
    shutil.move(str(tmp), str(dst))
    words = info["keywords"]
    if extra_words:
        more = re.split(r"[,،\n]", extra_words) if isinstance(extra_words, str) else list(extra_words)
        words = list(dict.fromkeys([w.strip() for w in more if w and w.strip()] + words))
    try:
        rec = add({"path": str(dst), "family": fam, "name": name or info["name"], "keywords": words,
                   "trigger": info["trigger"], "strength": info["strength"],
                   "note": f"הועלה לאולפן. זוהה כ־{FAMILIES[fam]} {info['family_why'] if not family else '(בחירה שלך)'}".strip()})
    except LoraError:
        dst.unlink(missing_ok=True)
        raise
    security.audit("user", "lora.upload", rec["name"], {"family": fam, "dir": str(d), "why": info["family_why"]})
    return {"ok": True, "item": rec, "info": info, "where": str(dst)}


def describe(rec: Dict[str, Any], info: Dict[str, Any]) -> str:
    s = f"הוספתי את ה־LoRA ״{rec['name']}״ לספרייה. הוא נועד ל־{FAMILIES.get(rec['family'], rec['family'])}"
    s += f" ({info.get('family_why')})" if info.get("family_why") else ""
    s += f", חוזק {rec['strength']}"
    if rec.get("trigger"):
        s += f", ומילת ההפעלה ״{rec['trigger']}״ תתווסף לפרומפט לבד"
    s += ". הוא יופעל בהפקות במנוע של המודל הזה"
    if rec.get("keywords"):
        s += " כשתכתוב אחת מהמילים: " + ", ".join(rec["keywords"][:6])
    return s + "."


def status() -> Dict[str, Any]:
    return {"items": library(), "families": FAMILIES, "roots": [str(r) for r in roots()]}
