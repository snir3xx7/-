"""TEST DOUBLE of a ComfyUI server (stdlib only). Not ComfyUI.

Implements just enough of the HTTP API (/system_stats, /queue, /object_info,
/prompt, /history/{id}, /view, /upload/image, /interrupt) to exercise the
studio's adapter: submit, poll, download, missing node/model, render failure,
and re-attaching to an existing prompt_id after a restart.

The "render" output is a small MP4 generated with FFmpeg.
"""
import json
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

STATE = {"prompts": {}, "submitted": 0, "fail_next": 0, "delay": 1.5, "scale": 1.0, "last": None, "uploads": 0, "black": False,
         "argv": ["main.py"], "frees": 0,
         # "hold": new prompts wait in queue_pending (behind a "foreign" running prompt) until released;
         # interrupts / deletes are recorded so a test can tell whose prompt a cancel stopped
         "hold": False, "foreign": [], "interrupts": [], "deleted": []}
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/mock_comfy_out")
OUT.mkdir(parents=True, exist_ok=True)

OBJECT_INFO = {
    "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["video_model_a.safetensors"]]}}},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING"], "clip": ["CLIP"]}}},
    "KSampler": {"input": {"required": {"seed": ["INT"], "steps": ["INT"]}}},
    "EmptyLatentVideo": {"input": {"required": {"width": ["INT"], "height": ["INT"], "length": ["INT"]}}},
    "LoadImage": {"input": {"required": {"image": [["ref.png"]]}}},
    "SaveVideo": {"input": {"required": {"filename_prefix": ["STRING"]}}},
    # the two ready-made "identical characters" image workflows
    "UnetLoaderGGUF": {"input": {"required": {"unet_name": [["qwen-image-edit-2511-Q6_K.gguf",
                                                             "Wan2.2-I2V-A14B-HighNoise-Q5_K_M.gguf",
                                                             "Wan2.2-I2V-A14B-LowNoise-Q5_K_M.gguf",
                                                             "Wan2.2-Animate-14B-Q5_K_M.gguf"]]}}},
    # the ready-made "from frame to video" workflow (Wan 2.2 I2V A14B)
    "CLIPLoaderGGUF": {"input": {"required": {"clip_name": [["umt5-xxl-encoder-Q8_0.gguf"]], "type": [["wan"]]}}},
    "ModelSamplingSD3": {"input": {"required": {"model": ["MODEL"], "shift": ["FLOAT"]}}},
    "WanImageToVideo": {"input": {"required": {"width": ["INT"], "height": ["INT"], "length": ["INT"]},
                                  "optional": {"start_image": ["IMAGE"]}}},
    "KSamplerAdvanced": {"input": {"required": {"noise_seed": ["INT"], "steps": ["INT"]}}},
    "CreateVideo": {"input": {"required": {"images": ["IMAGE"], "fps": ["FLOAT"]}}},
    "UNETLoader": {"input": {"required": {"unet_name": [["qwen_image_2.1_turbo_bf16.safetensors"]],
                                          "weight_dtype": [["default"]]}}},
    "CLIPLoader": {"input": {"required": {"clip_name": [["qwen_2.5_vl_7b.safetensors", "qwen3vl_8b_bf16.safetensors"]],
                                          "type": [["qwen_image"]]}}},
    "VAELoader": {"input": {"required": {"vae_name": [["qwen_image_vae.safetensors", "wan_2.1_vae.safetensors",
                                                       "qwen_image_2.1_vae_bf16.safetensors"]]}}},
    "ModelSamplingAuraFlow": {"input": {"required": {"model": ["MODEL"], "shift": ["FLOAT"]}}},
    "LoraLoaderModelOnly": {"input": {"required": {"model": ["MODEL"], "lora_name": [[
        "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors",
        "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
        "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
        "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"]], "strength_model": ["FLOAT"]}}},
    "TextEncodeQwenImageEditPlus": {"input": {"required": {"clip": ["CLIP"], "prompt": ["STRING"]},
                                              "optional": {"vae": ["VAE"], "image1": ["IMAGE"], "image2": ["IMAGE"],
                                                           "image3": ["IMAGE"]}}},
    "TextEncodeQwenImage21": {"input": {"required": {"clip": ["CLIP"], "prompt": ["STRING"],
                                                     "negative_prompt": ["STRING"], "vae": ["VAE"]}}},
    "FluxKontextMultiReferenceLatentMethod": {"input": {"required": {"conditioning": ["CONDITIONING"]}}},
    "EmptySD3LatentImage": {"input": {"required": {"width": ["INT"], "height": ["INT"]}}},
    "EmptyLatentImage": {"input": {"required": {"width": ["INT"], "height": ["INT"]}}},
    "ManualSigmas": {"input": {"required": {"sigmas": ["STRING"]}}},
    "KSamplerSelect": {"input": {"required": {"sampler_name": [["euler"]]}}},
    "RandomNoise": {"input": {"required": {"noise_seed": ["INT"]}}},
    "CFGGuider": {"input": {"required": {"cfg": ["FLOAT"]}}},
    "SamplerCustomAdvanced": {"input": {"required": {}}},
    "VAEDecode": {"input": {"required": {}}},
    "VAEDecodeTiled": {"input": {"required": {"tile_size": ["INT"], "overlap": ["INT"], "temporal_size": ["INT"], "temporal_overlap": ["INT"]}}},
    "SaveImage": {"input": {"required": {"filename_prefix": ["STRING"]}}},
    # the ready-made "motion from a video" workflow (Wan 2.2 Animate)
    "CLIPVisionLoader": {"input": {"required": {"clip_name": [["clip_vision_h.safetensors"]]}}},
    "CLIPVisionEncode": {"input": {"required": {"clip_vision": ["CLIP_VISION"], "image": ["IMAGE"], "crop": [["none", "center"]]}}},
    "LoadVideo": {"input": {"required": {"file": [[], {"video_upload": True}]}}},
    "GetVideoComponents": {"input": {"required": {"video": ["VIDEO"]}}},
    "DWPreprocessor": {"input": {"required": {"image": ["IMAGE"]}}},
    "WanAnimateToVideo": {"input": {"required": {"width": ["INT"], "height": ["INT"], "length": ["INT"]}}},
    "TrimVideoLatent": {"input": {"required": {"samples": ["LATENT"], "trim_amount": ["INT"]}}},
    "ImageFromBatch": {"input": {"required": {"image": ["IMAGE"], "batch_index": ["INT"], "length": ["INT"]}}},
}


def render(pid, wf):
    while STATE["hold"] and pid in STATE["prompts"] and not STATE["prompts"][pid].get("deleted"):
        time.sleep(0.1)
    if pid not in STATE["prompts"] or STATE["prompts"][pid].get("deleted"):
        return
    STATE["prompts"][pid]["started"] = True
    time.sleep(STATE["delay"])
    if pid not in STATE["prompts"]:   # "ComfyUI restarted": the prompt is gone, no history
        return
    if STATE["fail_next"] > 0:
        STATE["fail_next"] -= 1
        STATE["prompts"][pid]["status"] = {"status_str": "error", "completed": False,
                                           "messages": [["execution_error", {"exception_message": "mock OOM"}]]}
        return
    w = h = None
    frames = 48
    fps = 24
    for n in wf.values():
        ins = n.get("inputs", {})
        if "fps" in ins and not isinstance(ins["fps"], list):
            fps = float(ins["fps"])
        if "width" in ins:
            w, h = ins["width"], ins["height"]
            frames = ins.get("length", frames)
    if any(n.get("class_type") == "SaveImage" for n in wf.values()):
        name = f"mock_{pid[:8]}.png"
        src = f"color=c=black:s={int(w or 512)}x{int(h or 512)}" if STATE["black"] else \
            f"testsrc2=s={int(w or 512)}x{int(h or 512)}"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-frames:v", "1", str(OUT / name)],
                       check=True)
        STATE["prompts"][pid]["outputs"] = {"16": {"images": [{"filename": name, "subfolder": "", "type": "output"}]}}
        STATE["prompts"][pid]["status"] = {"status_str": "success", "completed": True, "messages": []}
        return
    w, h = int(int(w or 640) * STATE["scale"]) // 2 * 2, int(int(h or 360) * STATE["scale"]) // 2 * 2
    name = f"mock_{pid[:8]}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc2=s={w}x{h}:r={fps}:d={max(1, frames / fps):.3f}", "-pix_fmt", "yuv420p", str(OUT / name)],
                   check=True)
    if any(n.get("class_type") == "CreateVideo" for n in wf.values()):  # real ComfyUI: SaveVideo → "images", animated
        STATE["prompts"][pid]["outputs"] = {"17": {"images": [{"filename": name, "subfolder": "video", "type": "output"}],
                                                   "animated": [True]}}
    else:
        STATE["prompts"][pid]["outputs"] = {"9": {"videos": [{"filename": name, "subfolder": "", "type": "output"}]}}
    STATE["prompts"][pid]["status"] = {"status_str": "success", "completed": True, "messages": []}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/system_stats":
            return self._json({"system": {"comfyui_version": "MOCK-0.0", "python_version": "mock", "argv": STATE["argv"]},
                               "devices": [{"name": "mock-mps"}]})
        if u.path == "/object_info":
            return self._json(OBJECT_INFO)
        if u.path == "/queue":
            live = [(p, v) for p, v in STATE["prompts"].items() if "outputs" not in v and not v.get("status")
                    and not v.get("deleted")]
            running = [[0, p, {}, {}, []] for p in STATE["foreign"]] + \
                [[0, p, {}, {}, []] for p, v in live if v.get("started")]
            pending = [[1, p, {}, {}, []] for p, v in live if not v.get("started")]
            return self._json({"queue_running": running, "queue_pending": pending})
        if u.path.startswith("/history/"):
            pid = u.path.split("/")[-1]
            v = STATE["prompts"].get(pid)
            if v and v.get("status"):
                return self._json({pid: {"outputs": v.get("outputs", {}), "status": v["status"]}})
            return self._json({})
        if u.path == "/view":
            q = parse_qs(u.query)
            p = OUT / q["filename"][0]
            b = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if u.path == "/mock/state":
            return self._json({"submitted": STATE["submitted"], "prompts": list(STATE["prompts"].keys()),
                               "interrupts": STATE["interrupts"], "deleted": STATE["deleted"],
                               "last": STATE["last"], "uploads": STATE["uploads"], "frees": STATE["frees"],
                               "last_upload": STATE.get("last_upload"), "log": STATE.get("log", [])})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        if u.path == "/prompt":
            data = json.loads(body)
            wf = data["prompt"]
            for nid, node in wf.items():
                if node["class_type"] not in OBJECT_INFO:
                    return self._json({"error": {"type": "invalid_prompt", "message":
                                                 f"Cannot execute because node {node['class_type']} does not exist."},
                                       "node_errors": {}}, 400)
            STATE["submitted"] += 1
            STATE["last"] = wf
            # what each submission was, in order: its kind (image / video) and the LoRA files it used
            STATE.setdefault("log", []).append({
                "kind": "image" if any(n.get("class_type") == "SaveImage" for n in wf.values()) else "video",
                "loras": [n["inputs"].get("lora_name") for n in wf.values() if n.get("class_type") == "LoraLoaderModelOnly"],
                "prompts": [n["inputs"].get("prompt") for n in wf.values()
                            if n.get("class_type") == "TextEncodeQwenImageEditPlus" and n["inputs"].get("prompt")]})
            pid = str(uuid.uuid4())
            STATE["prompts"][pid] = {}
            threading.Thread(target=render, args=(pid, wf), daemon=True).start()
            return self._json({"prompt_id": pid, "number": STATE["submitted"], "node_errors": {}})
        if u.path == "/upload/image":
            STATE["uploads"] += 1
            ext = ".png"
            try:   # keep what was sent (a motion video is checked by the tests)
                head, rest = body.split(b"\r\n\r\n", 1)
                fn = head.split(b'filename="', 1)[1].split(b'"', 1)[0].decode()
                ext = Path(fn).suffix or ".png"
                data = rest.rsplit(b"\r\n--", 2)[0]
                OUT.mkdir(parents=True, exist_ok=True)
                (OUT / f"upload_{STATE['uploads']}{ext}").write_bytes(data)
                STATE["last_upload"] = str(OUT / f"upload_{STATE['uploads']}{ext}")
            except (IndexError, ValueError):
                pass
            return self._json({"name": f"ref_{STATE['uploads']}{ext}", "subfolder": "", "type": "input"})
        if u.path == "/free":
            STATE["frees"] += 1
            return self._json({})
        if u.path == "/interrupt":
            STATE["interrupts"].append(json.loads(body or b"{}").get("prompt_id"))
            return self._json({})
        if u.path == "/queue":
            for d in json.loads(body or b"{}").get("delete", []):
                STATE["deleted"].append(d)
                if d in STATE["prompts"]:
                    STATE["prompts"][d]["deleted"] = True
            return self._json({})
        if u.path == "/mock/forget":   # what a restart of ComfyUI does: queue and history are gone
            STATE["prompts"].clear()
            return self._json({})
        if u.path == "/mock/config":
            STATE.update(json.loads(body))
            return self._json(STATE | {"prompts": len(STATE["prompts"])})
        self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    port = int(sys.argv[1] if len(sys.argv) > 1 else 8188)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
