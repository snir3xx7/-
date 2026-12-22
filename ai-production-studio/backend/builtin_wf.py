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
        "kind": "image", "installer": "Install-Characters.command",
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
        "kind": "image", "installer": "Install-Characters.command",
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
    "zimage_turbo": {
        "name": "תמונה מטקסט — Z-Image Turbo (מהיר, ריאליסטי)",
        "kind": "image", "installer": "Install-Characters.command",
        "file": "zimage_t2i.json",
        "license_he": "Apache 2.0 — מותר גם לשימוש מסחרי",
        "commercial": True,
        "slots": 0,
        "ref_style": "picture",
        "speed_he": "8 צעדים לכל תמונה, בלי תמונות רפרנס",
        "custom_nodes": [],
        "models": [
            {"folder": "diffusion_models", "file": "z_image_turbo_bf16.safetensors", "size": 12309866400,
             "url": f"{HF}/Comfy-Org/Z-Image-Turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors"},
            {"folder": "text_encoders", "file": "qwen_3_4b.safetensors", "size": 8044982048,
             "url": f"{HF}/Comfy-Org/Z-Image-Turbo/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors"},
            {"folder": "vae", "file": "ae.safetensors", "size": 335304388,
             "url": f"{HF}/Comfy-Org/Z-Image-Turbo/resolve/main/split_files/vae/ae.safetensors"},
        ],
        "mapping": {"prompt": {"node": "57:27", "field": "text"}, "seed": {"node": "57:3", "field": "seed"},
                    "width": {"node": "57:13", "field": "width"}, "height": {"node": "57:13", "field": "height"}},
    },
    "wan22_i2v_a14b": {
        "name": "מפריים לווידאו — Wan 2.2 I2V A14B (4 צעדים)",
        "kind": "video", "installer": "Install-Video.command",
        "file": "wan22_i2v_a14b_gguf.json",
        "license_he": "Apache 2.0 — מותר גם לשימוש מסחרי (Wan 2.2, ה־LoRA של LightX2V, UMT5)",
        "commercial": True,
        "slots": 1,
        "ref_style": "picture",
        "speed_he": "4 צעדים (LightX2V) · 16 פריימים לשנייה · כ־480p · עד כ־5 שניות לשוט",
        # Apple silicon: GGUF (no fp8 on MPS), wan_2.1_vae (the 2.2 VAE is for the 5B model only)
        "custom_nodes": [{"name": "ComfyUI-GGUF", "repo": "https://github.com/city96/ComfyUI-GGUF",
                          "commit": "6ea2651e7df66d7585f6ffee804b20e92fb38b8a", "pip": "gguf==0.19.0",
                          "why_he": "טעינת המודל בגרסה דחוסה (GGUF) — במק אין תמיכה בגרסת fp8"}],
        "models": [
            {"folder": "diffusion_models", "file": "Wan2.2-I2V-A14B-HighNoise-Q5_K_M.gguf", "size": 10792055296,
             "url": f"{HF}/QuantStack/Wan2.2-I2V-A14B-GGUF/resolve/main/HighNoise/Wan2.2-I2V-A14B-HighNoise-Q5_K_M.gguf"},
            {"folder": "diffusion_models", "file": "Wan2.2-I2V-A14B-LowNoise-Q5_K_M.gguf", "size": 10792055296,
             "url": f"{HF}/QuantStack/Wan2.2-I2V-A14B-GGUF/resolve/main/LowNoise/Wan2.2-I2V-A14B-LowNoise-Q5_K_M.gguf"},
            {"folder": "loras", "file": "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", "size": 1226977424,
             "url": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/"
                    "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"},
            {"folder": "loras", "file": "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", "size": 1226977424,
             "url": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/"
                    "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"},
            {"folder": "text_encoders", "file": "umt5-xxl-encoder-Q8_0.gguf", "size": 6043068256,
             "url": f"{HF}/city96/umt5-xxl-encoder-gguf/resolve/main/umt5-xxl-encoder-Q8_0.gguf"},
            {"folder": "vae", "file": "wan_2.1_vae.safetensors", "size": 253815318,
             "url": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors"},
        ],
        "mapping": {"prompt": {"node": "8", "field": "text"}, "negative": {"node": "9", "field": "text"},
                    "seed": {"node": "13", "field": "noise_seed"}, "width": {"node": "12", "field": "width"},
                    "height": {"node": "12", "field": "height"}, "frames": {"node": "12", "field": "length"},
                    "fps": {"node": "16", "field": "fps"}, "image": {"node": "11", "field": "image"}},
        # how the studio sizes a take for this model (see pipeline._video_plan)
        "video": {"native_fps": 16, "frame_step": 4, "max_frames": 81, "max_pixels": 640 * 384, "min_fps": 8,
                  "timeout_s": 3600, "needs_image": True, "free_memory_first": True},
    },
    "wan22_animate": {
        "name": "תנועה מסרטון לדמות — Wan 2.2 Animate (6 צעדים)",
        "kind": "video", "installer": "Install-Video.command",
        "file": "wan22_animate_gguf.json",
        "license_he": "Apache 2.0 — מותר גם לשימוש מסחרי (Wan 2.2 Animate, LightX2V, DWPose)",
        "commercial": True,
        "slots": 1,
        "ref_style": "picture",
        "speed_he": "הדמות מהתמונה המאושרת זזה כמו האדם בסרטון התנועה של השוט · 16 פריימים לשנייה · עד כ־5 שניות",
        "custom_nodes": [{"name": "ComfyUI-GGUF", "repo": "https://github.com/city96/ComfyUI-GGUF",
                          "commit": "6ea2651e7df66d7585f6ffee804b20e92fb38b8a", "pip": "gguf==0.19.0",
                          "why_he": "טעינת המודל בגרסה דחוסה (GGUF) — במק אין תמיכה בגרסת fp8"},
                         {"name": "comfyui_controlnet_aux", "repo": "https://github.com/Fannovel16/comfyui_controlnet_aux",
                          "commit": "31f5a0558a8453ba1305d5fc10b4f75ed8f82b7c",
                          "pip": "opencv-python-headless==5.1.0.95 matplotlib==3.11.2 scikit-image==0.26.0",
                          "why_he": "זיהוי תנוחת הגוף והפנים בסרטון התנועה (DWPose)"}],
        "models": [
            {"folder": "diffusion_models", "file": "Wan2.2-Animate-14B-Q5_K_M.gguf", "size": 13003659072,
             "url": f"{HF}/QuantStack/Wan2.2-Animate-14B-GGUF/resolve/main/Wan2.2-Animate-14B-Q5_K_M.gguf"},
            {"folder": "loras", "file": "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors", "size": 738005744,
             "url": f"{HF}/Kijai/WanVideo_comfy/resolve/main/Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"},
            {"folder": "clip_vision", "file": "clip_vision_h.safetensors", "size": 1264219396,
             "url": f"{HF}/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/clip_vision/clip_vision_h.safetensors"},
            {"folder": "text_encoders", "file": "umt5-xxl-encoder-Q8_0.gguf", "size": 6043068256,
             "url": f"{HF}/city96/umt5-xxl-encoder-gguf/resolve/main/umt5-xxl-encoder-Q8_0.gguf"},
            {"folder": "vae", "file": "wan_2.1_vae.safetensors", "size": 253815318,
             "url": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors"},
            # the pose detector's own files, put where the add-on looks first (so it never downloads on its own)
            {"folder": "../custom_nodes/comfyui_controlnet_aux/ckpts/hr16/yolox-onnx", "file": "yolox_l.torchscript.pt",
             "size": 217697649, "url": f"{HF}/hr16/yolox-onnx/resolve/main/yolox_l.torchscript.pt"},
            {"folder": "../custom_nodes/comfyui_controlnet_aux/ckpts/hr16/DWPose-TorchScript-BatchSize5",
             "file": "dw-ll_ucoco_384_bs5.torchscript.pt", "size": 135059124,
             "url": f"{HF}/hr16/DWPose-TorchScript-BatchSize5/resolve/main/dw-ll_ucoco_384_bs5.torchscript.pt"},
        ],
        "mapping": {"prompt": {"node": "9", "field": "text"}, "negative": {"node": "10", "field": "text"},
                    "seed": {"node": "16", "field": "seed"}, "width": {"node": "15", "field": "width"},
                    "height": {"node": "15", "field": "height"}, "frames": {"node": "15", "field": "length"},
                    "fps": {"node": "20", "field": "fps"}, "image": {"node": "7", "field": "image"},
                    "motion_video": {"node": "11", "field": "file"}},
        "video": {"native_fps": 16, "frame_step": 4, "max_frames": 77, "max_pixels": 640 * 384, "min_fps": 8,
                  "timeout_s": 5400, "needs_image": True, "needs_motion": True, "free_memory_first": True},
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
        res.append({"key": k, "kind": b["kind"], "installer": b["installer"], "name": b["name"], "license_he": b["license_he"], "commercial": b["commercial"],
                    "slots": b["slots"], "speed_he": b["speed_he"], "custom_nodes": b["custom_nodes"],
                    "models": b["models"], "total_gb": round(sum(m["size"] for m in b["models"]) / 1e9, 1),
                    "workflow_id": reg.get(k)})
    return res


def register(key: str) -> str:
    if key not in BUILTIN:
        raise KeyError(key)
    reg = registered()
    if key in reg:
        refresh()
        return reg[key]
    b = BUILTIN[key]
    api = load_api(key)
    wid = db.new_id("wf_")
    data = {"original": api, "format": "api", "api": api, "mapping": b["mapping"], "mapping_confirmed": True,
            "builtin": key, "ref_style": b["ref_style"]}
    if b.get("video"):
        data["video"] = b["video"]
    db.x("INSERT INTO workflows(id,name,data,created) VALUES(?,?,?,?)", (wid, b["name"], db.jdump(data), db.now()))
    security.audit("user", "workflow.builtin", wid, {"key": key})
    return wid


def refresh() -> List[str]:
    """After an update: a ready-made workflow already added keeps its id, but takes the shipped graph, mapping
    and sizing (e.g. a lighter decode), so an old copy never runs. Returns the keys that changed."""
    changed = []
    for r in db.q("SELECT id, data FROM workflows"):
        data = db.jload(r["data"], {})
        key = data.get("builtin")
        if key not in BUILTIN:
            continue
        b = BUILTIN[key]
        try:
            api = load_api(key)
        except (OSError, ValueError):
            continue
        new = dict(data, original=api, api=api, mapping=b["mapping"], ref_style=b["ref_style"])
        if b.get("video"):
            new["video"] = b["video"]
        if new != data:
            db.x("UPDATE workflows SET data=? WHERE id=?", (db.jdump(new), r["id"]))
            changed.append(key)
    if changed:
        security.audit("system", "workflow.builtin.refresh", ",".join(changed), {})
    return changed
