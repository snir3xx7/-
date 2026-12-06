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

STATE = {"prompts": {}, "submitted": 0, "fail_next": 0, "delay": 1.5, "scale": 1.0}
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/mock_comfy_out")
OUT.mkdir(parents=True, exist_ok=True)

OBJECT_INFO = {
    "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["video_model_a.safetensors"]]}}},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING"], "clip": ["CLIP"]}}},
    "KSampler": {"input": {"required": {"seed": ["INT"], "steps": ["INT"]}}},
    "EmptyLatentVideo": {"input": {"required": {"width": ["INT"], "height": ["INT"], "length": ["INT"]}}},
    "LoadImage": {"input": {"required": {"image": [["ref.png"]]}}},
    "SaveVideo": {"input": {"required": {"filename_prefix": ["STRING"]}}},
}


def render(pid, wf):
    time.sleep(STATE["delay"])
    if STATE["fail_next"] > 0:
        STATE["fail_next"] -= 1
        STATE["prompts"][pid]["status"] = {"status_str": "error", "completed": False,
                                           "messages": [["execution_error", {"exception_message": "mock OOM"}]]}
        return
    w = h = None
    frames = 48
    for n in wf.values():
        ins = n.get("inputs", {})
        if "width" in ins:
            w, h = ins["width"], ins["height"]
            frames = ins.get("length", frames)
    w, h = int(int(w or 640) * STATE["scale"]) // 2 * 2, int(int(h or 360) * STATE["scale"]) // 2 * 2
    name = f"mock_{pid[:8]}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc2=s={w}x{h}:r=24:d={max(1, frames / 24):.2f}", "-pix_fmt", "yuv420p", str(OUT / name)],
                   check=True)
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
            return self._json({"system": {"comfyui_version": "MOCK-0.0", "python_version": "mock"},
                               "devices": [{"name": "mock-mps"}]})
        if u.path == "/object_info":
            return self._json(OBJECT_INFO)
        if u.path == "/queue":
            running = [[0, p, {}, {}, []] for p, v in STATE["prompts"].items() if "outputs" not in v and
                       not v.get("status")]
            return self._json({"queue_running": running, "queue_pending": []})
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
            return self._json({"submitted": STATE["submitted"], "prompts": list(STATE["prompts"].keys())})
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
            pid = str(uuid.uuid4())
            STATE["prompts"][pid] = {}
            threading.Thread(target=render, args=(pid, wf), daemon=True).start()
            return self._json({"prompt_id": pid, "number": STATE["submitted"], "node_errors": {}})
        if u.path == "/upload/image":
            return self._json({"name": "ref.png", "subfolder": "", "type": "input"})
        if u.path in ("/interrupt", "/queue"):
            return self._json({})
        if u.path == "/mock/config":
            STATE.update(json.loads(body))
            return self._json(STATE | {"prompts": len(STATE["prompts"])})
        self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    port = int(sys.argv[1] if len(sys.argv) > 1 else 8188)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
