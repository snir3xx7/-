"""ComfyUI adapter. Talks to an already-running ComfyUI at the configured
local URL. Never installs or changes ComfyUI, never installs custom nodes.

Workflow import: only the *API format* can be submitted. Editor-format JSON
(with "nodes"/"links") is detected and explained. Mappings are explicit: the
user chooses which existing node input receives the prompt, seed, size, image.
"""
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import config, security


class ComfyError(RuntimeError):
    def __init__(self, msg: str, kind: str):
        super().__init__(msg)
        self.kind = kind  # unavailable | missing_node | missing_model | render_failed | bad_workflow | cancelled


MODEL_INPUT_NAMES = {"ckpt_name", "unet_name", "vae_name", "clip_name", "clip_name1", "clip_name2", "lora_name",
                     "model_name", "control_net_name", "upscale_model"}
FORBIDDEN_KEYS = ("http://", "https://", "api_key", "token", "password", "secret")


def base_url() -> str:
    return config.load_settings()["comfyui"]["url"].rstrip("/")


def _req(path: str, data: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None, timeout: float = 10,
         raw: bool = False):
    url = base_url() + path
    host = urllib.parse.urlparse(url).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ComfyError("כתובת ComfyUI חייבת להיות מקומית", "unavailable")
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return body if raw else json.loads(body.decode() or "null")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(body)
        except Exception:
            j = {"error": body[:500]}
        raise ComfyError(json.dumps(j, ensure_ascii=False)[:1500], "rejected")
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        raise ComfyError(f"שרת ComfyUI לא זמין ב־{base_url()} ({e.__class__.__name__})", "unavailable")


def test_connection() -> Dict[str, Any]:
    """Connection test only: reads /system_stats and /queue. Starts no render."""
    try:
        stats = _req("/system_stats", timeout=3)
        queue = _req("/queue", timeout=3)
        return {"ok": True, "system": stats.get("system", {}), "devices": stats.get("devices", []),
                "queue_running": len(queue.get("queue_running", [])), "queue_pending": len(queue.get("queue_pending", []))}
    except ComfyError as e:
        return {"ok": False, "kind": e.kind, "error": str(e)}


# launch flags that break a model on Apple silicon (seen on the user's Mac: every Qwen image came out black)
BAD_FLAGS = {"--force-fp16": "ComfyUI הופעל עם הדגל --force-fp16. עם מודל Qwen במק הוא גורם לתמונות שחורות. "
                             "הפעל את ComfyUI בלי הדגל הזה (מחק אותו מהפקודה או מסקריפט ההפעלה)."}


def launch_warnings() -> List[str]:
    """Flags the running ComfyUI was started with that are known to spoil images (from /system_stats argv)."""
    try:
        argv = (_req("/system_stats", timeout=3).get("system") or {}).get("argv") or []
    except ComfyError:
        return []
    return [msg for flag, msg in BAD_FLAGS.items() if flag in argv]


def free_memory(log=None) -> bool:
    """Ask ComfyUI to unload its models (POST /free), so a vision model can load without swapping.
    ComfyUI loads them again on the next render."""
    try:
        _req("/free", data=json.dumps({"unload_models": True, "free_memory": True}).encode(),
             headers={"Content-Type": "application/json"}, timeout=30)
        if log:
            log("ComfyUI פרק את המודלים מהזיכרון (ייטענו שוב ברינדור הבא)")
        return True
    except ComfyError:
        return False


def detect_format(wf: Any) -> str:
    if isinstance(wf, dict) and "nodes" in wf and "links" in wf:
        return "editor"
    if isinstance(wf, dict) and wf and all(isinstance(v, dict) and "class_type" in v for v in wf.values()):
        return "api"
    if isinstance(wf, dict) and isinstance(wf.get("prompt"), dict):
        return "api_wrapped"
    return "unknown"


def describe(wf: Dict[str, Any]) -> Dict[str, Any]:
    fmt = detect_format(wf)
    if fmt == "api_wrapped":
        wf = wf["prompt"]
        fmt = "api"
    if fmt == "editor":
        return {"format": "editor", "nodes": [{"id": n.get("id"), "class_type": n.get("type"),
                                               "title": (n.get("title") or n.get("type"))} for n in wf["nodes"]],
                "explain_he": "זהו קובץ workflow של העורך (nodes + links). כדי להריץ צריך את ייצוא ה־API: "
                              "ב־ComfyUI בחר Workflow → Export (API). הייצוא מכיל לכל צומת class_type ו־inputs "
                              "עם ערכים בפועל, ללא מיקומים גרפיים."}
    if fmt != "api":
        return {"format": "unknown", "nodes": [], "explain_he": "הקובץ אינו workflow מוכר של ComfyUI."}
    nodes = []
    for nid, n in wf.items():
        fields = []
        for k, v in (n.get("inputs") or {}).items():
            linked = isinstance(v, list) and len(v) == 2 and isinstance(v[1], int)
            fields.append({"name": k, "value": None if linked else v, "linked": linked,
                           "type": type(v).__name__})
        nodes.append({"id": nid, "class_type": n.get("class_type"),
                      "title": (n.get("_meta") or {}).get("title") or n.get("class_type"), "fields": fields})
    suggestions = suggest_mapping(wf)
    problems = scan_forbidden(wf)
    return {"format": "api", "nodes": nodes, "suggested_mapping": suggestions, "problems": problems,
            "explain_he": "workflow בפורמט API — אפשר למפות שדות ולהריץ."}


def scan_forbidden(wf: Dict[str, Any]) -> List[str]:
    probs = []
    for nid, n in wf.items():
        for k, v in (n.get("inputs") or {}).items():
            if isinstance(v, str) and any(f in v.lower() for f in FORBIDDEN_KEYS):
                probs.append(f"צומת {nid}.{k} מכיל כתובת רשת או פרטי גישה — הוסר/נחסם בהרצה")
    return probs


IMAGE_KEYS = ("image", "image2", "image3", "image4")


def _nid_order(k: str):
    return (0, int(k)) if str(k).isdigit() else (1, str(k))


def suggest_mapping(wf: Dict[str, Any]) -> Dict[str, Any]:
    m: Dict[str, Any] = {}
    for nid in sorted(wf, key=_nid_order):
        n = wf[nid]
        ct = n.get("class_type", "")
        ins = n.get("inputs") or {}
        title = ((n.get("_meta") or {}).get("title") or "").lower()
        txt_field = "text" if "text" in ins else ("prompt" if "prompt" in ins else None)
        if txt_field and isinstance(ins[txt_field], str) and "TextEncode" in ct:
            if "neg" in title and "negative" not in m:
                m["negative"] = {"node": nid, "field": txt_field}
            elif "prompt" not in m:
                m["prompt"] = {"node": nid, "field": txt_field}
            elif "negative" not in m and "pos" not in title:
                m["negative"] = {"node": nid, "field": txt_field}
        for key in ("seed", "noise_seed"):
            if key in ins and not isinstance(ins[key], list) and "seed" not in m:
                m["seed"] = {"node": nid, "field": key}
        if "width" in ins and "height" in ins and not isinstance(ins["width"], list) and "width" not in m:
            m["width"] = {"node": nid, "field": "width"}
            m["height"] = {"node": nid, "field": "height"}
        if ct == "LoadImage":
            # several image inputs (reference pictures): image, image2, image3, image4 in node order
            for key in IMAGE_KEYS:
                if key not in m:
                    m[key] = {"node": nid, "field": "image"}
                    break
        if ("length" in ins or "frames" in ins or "num_frames" in ins) and "frames" not in m:
            k = "length" if "length" in ins else ("frames" if "frames" in ins else "num_frames")
            if not isinstance(ins[k], list):
                m["frames"] = {"node": nid, "field": k}
    return m


def validate(wf: Dict[str, Any]) -> Dict[str, Any]:
    """Check node classes and model files against the running server's /object_info."""
    info = _req("/object_info", timeout=20)
    missing_nodes, missing_models = [], []
    for nid, n in wf.items():
        ct = n.get("class_type")
        if ct not in info:
            missing_nodes.append({"node": nid, "class_type": ct})
            continue
        spec = info[ct].get("input", {})
        allspec = {**spec.get("required", {}), **spec.get("optional", {})}
        for k, v in (n.get("inputs") or {}).items():
            if k in MODEL_INPUT_NAMES and isinstance(v, str):
                opts = allspec.get(k, [None])[0]
                if isinstance(opts, list) and v not in opts:
                    missing_models.append({"node": nid, "field": k, "value": v})
    return {"ok": not missing_nodes and not missing_models, "missing_nodes": missing_nodes,
            "missing_models": missing_models}


def apply_mapping(wf: Dict[str, Any], mapping: Dict[str, Any], values: Dict[str, Any],
                  prune_unset: bool = False) -> Dict[str, Any]:
    """prune_unset: reference-picture inputs (image2…) with no value are removed together with every link to
    them, so a workflow made for 3 references also runs with 1 (or with none: plain text-to-image)."""
    out = json.loads(json.dumps(wf))
    if prune_unset:
        for key in IMAGE_KEYS:
            if key in mapping and values.get(key) is None:
                nid = str(mapping[key]["node"])
                if out.get(nid, {}).get("class_type") != "LoadImage":
                    continue
                out.pop(nid, None)
                for n in out.values():
                    for k, v in list((n.get("inputs") or {}).items()):
                        if isinstance(v, list) and len(v) == 2 and str(v[0]) == nid:
                            del n["inputs"][k]
    for key, val in values.items():
        if val is None or key not in mapping:
            continue
        tgt = mapping[key]
        node = out.get(str(tgt["node"]))
        if node is None or tgt["field"] not in (node.get("inputs") or {}):
            raise ComfyError(f"המיפוי של {key} מצביע לשדה שלא קיים ({tgt['node']}.{tgt['field']})", "bad_workflow")
        node["inputs"][tgt["field"]] = val
    for nid, n in out.items():
        for k, v in list((n.get("inputs") or {}).items()):
            if isinstance(v, str) and any(f in v.lower() for f in FORBIDDEN_KEYS):
                raise ComfyError(f"הצומת {nid}.{k} מכיל כתובת רשת או פרטי גישה — ההרצה נחסמה", "bad_workflow")
    return out


def upload_image(path: Path) -> str:
    boundary = uuid.uuid4().hex
    data = path.read_bytes()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
           f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
    r = _req("/upload/image", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
             timeout=60)
    return r.get("name") or path.name


def submit(wf: Dict[str, Any], client_id: str) -> str:
    body = json.dumps({"prompt": wf, "client_id": client_id}).encode()
    try:
        r = _req("/prompt", data=body, headers={"Content-Type": "application/json"}, timeout=30)
    except ComfyError as e:
        if e.kind == "rejected":
            txt = str(e)
            if "class_type" in txt or "not found" in txt.lower() and "node" in txt.lower():
                raise ComfyError("צומת חסר: " + txt, "missing_node")
            if "value_not_in_list" in txt or "not in list" in txt:
                raise ComfyError("מודל או ערך חסר: " + txt, "missing_model")
            raise ComfyError("ComfyUI דחה את העבודה: " + txt, "render_failed")
        raise
    if r.get("node_errors"):
        raise ComfyError("שגיאות צמתים: " + json.dumps(r["node_errors"], ensure_ascii=False)[:800], "render_failed")
    return r["prompt_id"]


def history(prompt_id: str) -> Optional[Dict[str, Any]]:
    h = _req("/history/" + urllib.parse.quote(prompt_id), timeout=10)
    return h.get(prompt_id) if isinstance(h, dict) else None


def queue_state(prompt_id: str) -> str:
    """'running' when ComfyUI is working on this prompt now, 'pending' when it waits its turn, '' when not queued."""
    q = _req("/queue", timeout=10)
    for key, state in (("queue_running", "running"), ("queue_pending", "pending")):
        for item in q.get(key, []):
            if len(item) > 1 and item[1] == prompt_id:
                return state
    return ""


def in_queue(prompt_id: str) -> bool:
    return bool(queue_state(prompt_id))


def interrupt(prompt_id: str) -> None:
    """Stop only OUR prompt. A prompt that still waits is taken off the queue; the global stop (/interrupt) is
    sent only while ComfyUI is running this very prompt, so another app's render on the same ComfyUI (for example
    the AI studio's) is never stopped by a cancel here. The prompt id goes with it: ComfyUI versions that know
    the field stop only that prompt even if the running one changed a moment ago."""
    try:
        state = queue_state(prompt_id)
        if state == "pending":
            _req("/queue", data=json.dumps({"delete": [prompt_id]}).encode(),
                 headers={"Content-Type": "application/json"})
        elif state == "running":
            _req("/interrupt", data=json.dumps({"prompt_id": prompt_id}).encode(),
                 headers={"Content-Type": "application/json"})
    except ComfyError:
        pass


MODEL_INPUTS = ("ckpt_name", "unet_name", "model_name", "vae_name", "clip_name", "clip_name1", "clip_name2",
                "clip_name3", "lora_name", "upscale_model", "control_net_name", "clip_vision")


def model_files(api: Dict[str, Any]) -> List[str]:
    """The model files a workflow loads (by name, as ComfyUI knows them), so every take says what made it."""
    out = set()
    for node in (api or {}).values():
        for k, v in ((node or {}).get("inputs") or {}).items():
            if k in MODEL_INPUTS and isinstance(v, str) and v:
                out.add(v)
    return sorted(out)


def lost_after_s() -> float:
    """How long a prompt may be missing from both the queue and the history before it counts as lost."""
    return float(config.load_settings()["comfyui"].get("lost_after_s") or 30)


def wait(prompt_id: str, log: Callable[[str], None], cancel: Callable[[], bool], timeout: float) -> Dict[str, Any]:
    """Polls /history (alternative to /ws). Returns the history entry."""
    t0 = time.time()
    last = ""
    misses = 0
    gone_since: Optional[float] = None
    while True:
        if cancel():
            interrupt(prompt_id)
            raise ComfyError("בוטל", "cancelled")
        if time.time() - t0 > timeout:
            raise ComfyError("חריגה מזמן ההמתנה לרנדר", "render_failed")
        try:
            h = history(prompt_id)
            misses = 0
        except ComfyError as e:
            # a busy ComfyUI (a big model loading) or a moment of no answer must not lose a long render:
            # keep waiting for about a minute of failed checks in a row before giving up
            misses += 1
            if e.kind != "unavailable" or misses > 40:
                raise
            if misses == 1:
                log("ComfyUI לא ענה לרגע — ממשיך לחכות לרנדר…")
            time.sleep(1.5)
            continue
        if h:
            st = h.get("status", {})
            if st.get("status_str") == "error" or (st.get("completed") is False and st.get("messages")):
                msgs = [m for m in st.get("messages", []) if m and m[0] == "execution_error"]
                raise ComfyError("הרנדר נכשל: " + json.dumps(msgs, ensure_ascii=False)[:800], "render_failed")
            return h
        try:
            qs = queue_state(prompt_id)
            state = "בתור/רץ" if qs else "ממתין לתוצאה"
        except ComfyError:
            qs, state = None, "ממתין לתוצאה"
        if qs == "":
            # neither in the queue nor in the history: ComfyUI was restarted (or its queue cleared) and this prompt
            # is gone. Waiting for it would only run out the clock (up to an hour), so say so and let it be resent.
            gone_since = gone_since or time.time()
            if time.time() - gone_since >= lost_after_s():
                raise ComfyError("העבודה נעלמה מ־ComfyUI (כנראה הופעל מחדש) — תישלח שוב", "lost")
        else:
            gone_since = None
        if state != last:
            log(f"ComfyUI: {state} (prompt_id={prompt_id})")
            last = state
        time.sleep(1.5)


def outputs_of(h: Dict[str, Any]) -> List[Dict[str, str]]:
    res = []
    for nid, out in (h.get("outputs") or {}).items():
        for key in ("images", "gifs", "videos", "video"):
            for f in out.get(key, []) or []:
                if isinstance(f, dict) and f.get("filename"):
                    res.append({"node": nid, "filename": f["filename"], "subfolder": f.get("subfolder", ""),
                                "type": f.get("type", "output")})
    return res


def download(item: Dict[str, str], dst_dir: Path) -> Path:
    qs = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item["subfolder"], "type": item["type"]})
    data = _req("/view?" + qs, raw=True, timeout=300)
    name = security.sanitize_filename(item["filename"])
    dst = security.safe_join(dst_dir, name)
    dst.write_bytes(data)
    return dst


def new_client_id() -> str:
    return "studio-" + uuid.uuid4().hex[:10]


def random_seed() -> int:
    return random.randint(1, 2 ** 31 - 1)
