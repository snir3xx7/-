"""Ready-made ComfyUI workflows that keep a character identical across pictures.

Each takes up to N reference pictures (the approved character / location / prop
pictures) plus a prompt, so every shot frame is drawn from the same faces and
clothes instead of from words alone. Model files are NOT downloaded by the app:
Install-Characters.command shows source, size and destination and asks first.
"""
import json
from typing import Any, Dict, List

from . import config, db, security

HF = "https://huggingface.co"
MB = 1024 * 1024

BUILTIN: Dict[str, Dict[str, Any]] = {
    "qwen_edit_2511": {
        "name": "דמויות זהות — Qwen-Image-Edit 2511",
        "file": "qwen_edit_2511_characters.json",
        "license_he": "Apache 2.0 — מותר גם לשימוש מסחרי",
        "commercial": True,
        "slots": 3,
        "ref_style": "picture",  # the encoder names the inputs "Picture 1..3"
        "speed_he": "4 צעדים (Lightning) לכל תמונה",
        "custom_nodes": [{"name": "ComfyUI-GGUF", "repo": "https://github.com/city96/ComfyUI-GGUF",
                          "commit": "6ea2651e7df66d7585f6ffee804b20e92fb38b8a", "pip": "gguf==0.19.0",
                          "why_he": "טעינת המודל בגרסה דחוסה (GGUF) — במק אין תמיכה בגרסת fp8"}],
        "models": [
            {"folder": "diffusion_models", "file": "qwen-image-edit-2511-Q6_K.gguf", "size": 17947757152,
             "url": f"{HF}/unsloth/Qwen-Image-Edit-2511-GGUF/resolve/main/qwen-image-edit-2511-Q6_K.gguf"},
            {"folder": "text_encoders", "file": "qwen_2.5_vl_7b.safetensors", "size": 16584415576,
             "url": f"{HF}/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b.safetensors"},
            {"folder": "vae", "file": "qwen_image_vae.safetensors", "size": 253806246,
             "url": f"{HF}/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors"},
            {"folder": "loras", "file": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "size": 849608296,
             "url": f"{HF}/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/"
                    "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"},
        ],
        "mapping": {"prompt": {"node": "6", "field": "prompt"}, "negative": {"node": "7", "field": "prompt"},
                    "seed": {"node": "14", "field": "seed"}, "width": {"node": "10", "field": "width"},
                    "height": {"node": "10", "field": "height"}, "image": {"node": "11", "field": "image"},
                    "image2": {"node": "12", "field": "image"}, "image3": {"node": "13", "field": "image"}},
    },
    "qwen_image_21_turbo": {
        "name": "דמויות זהות — Qwen-Image 2.1 Turbo (חדש יותר)",
        "file": "qwen_image_21_turbo_characters.json",
        "license_he": "Qwen Research — לשימוש לא מסחרי בלבד (מחקר/הערכה). לשימוש מסחרי צריך רישיון נפרד מ־Qwen",
        "commercial": False,
        "slots": 4,
        "ref_style": "tag",  # the prompt names them <image1>..<image4>
        "speed_he": "8 צעדים (Turbo) לכל תמונה",
        "custom_nodes": [],
        "models": [
            {"folder": "diffusion_models", "file": "qwen_image_2.1_turbo_bf16.safetensors", "size": 14230280616,
             "url": f"{HF}/Comfy-Org/Qwen-Image-2.1/resolve/main/diffusion_models/qwen_image_2.1_turbo_bf16.safetensors"},
            {"folder": "text_encoders", "file": "qwen3vl_8b_bf16.safetensors", "size": 17534334616,
             "url": f"{HF}/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_bf16.safetensors"},
            {"folder": "vae", "file": "qwen_image_2.1_vae_bf16.safetensors", "size": 675509688,
             "url": f"{HF}/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors"},
        ],
        "mapping": {"prompt": {"node": "5", "field": "prompt"}, "negative": {"node": "5", "field": "negative_prompt"},
                    "seed": {"node": "9", "field": "noise_seed"}, "width": {"node": "6", "field": "width"},
                    "height": {"node": "6", "field": "height"}, "image": {"node": "11", "field": "image"},
                    "image2": {"node": "12", "field": "image"}, "image3": {"node": "13", "field": "image"},
                    "image4": {"node": "17", "field": "image"}},
    },
}
IMAGE_KEYS = ("image", "image2", "image3", "image4")


def load_api(key: str) -> Dict[str, Any]:
    return json.loads((config.APP_DIR / "comfy-workflows" / BUILTIN[key]["file"]).read_text())


def registered() -> Dict[str, str]:
    out = {}
    for r in db.q("SELECT id, data FROM workflows"):
        k = db.jload(r["data"], {}).get("builtin")
        if k:
            out[k] = r["id"]
    return out


def listing() -> List[Dict[str, Any]]:
    reg = registered()
    res = []
    for k, b in BUILTIN.items():
        res.append({"key": k, "name": b["name"], "license_he": b["license_he"], "commercial": b["commercial"],
                    "slots": b["slots"], "speed_he": b["speed_he"], "custom_nodes": b["custom_nodes"],
                    "models": b["models"], "total_gb": round(sum(m["size"] for m in b["models"]) / 1e9, 1),
                    "workflow_id": reg.get(k)})
    return res


def register(key: str) -> str:
    if key not in BUILTIN:
        raise KeyError(key)
    reg = registered()
    if key in reg:
        return reg[key]
    b = BUILTIN[key]
    api = load_api(key)
    wid = db.new_id("wf_")
    data = {"original": api, "format": "api", "api": api, "mapping": b["mapping"], "mapping_confirmed": True,
            "builtin": key, "ref_style": b["ref_style"]}
    db.x("INSERT INTO workflows(id,name,data,created) VALUES(?,?,?,?)", (wid, b["name"], db.jdump(data), db.now()))
    security.audit("user", "workflow.builtin", wid, {"key": key})
    return wid
