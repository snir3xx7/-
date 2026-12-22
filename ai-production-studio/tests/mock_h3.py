"""A stand-in for MLX-Serve's video API (tests only): answers /health, /v1/models and /v1/video/generations
with a few grey frames and a short tone, the same JSON shape as the real server. Saves each request body.

Run as a server:  python mock_h3.py PORT LOGFILE
"""
import base64
import json
import math
import os
import struct
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "ddalcu/MiniMax-H3-FL2VA-MLX-Serve-4bit"
ACE_MODEL = "ddalcu/ACE-Step-1.5-XL-Turbo-MLX-Serve-4bit"
REF_MODEL = "gabrielrocco/MiniMax-H3-Ref2VA-MLX-Serve-4bit"   # listed first when MOCK_H3_REF=1, like a real list


def make_handler(log_path):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/health":
                return self._send(200, {"status": "ok"})
            if self.path == "/v1/models":
                ref = [{"id": REF_MODEL}] if os.environ.get("MOCK_H3_REF") else []
                return self._send(200, {"data": [{"id": "some-chat-model"}, {"id": "ddalcu/MiniMax-H3-Image-MLX-Serve-4bit"},
                                                 {"id": ACE_MODEL, "modality": "music"},
                                                 *ref, {"id": MODEL}]})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            with open(log_path, "a") as f:
                f.write(json.dumps({"path": self.path, "body": body}) + "\n")
            if self.path == "/v1/unload-model":
                return self._send(200, {"ok": True})
            if self.path == "/v1/audio/music-generations":
                if body.get("model") != ACE_MODEL or not body.get("prompt"):
                    return self._send(400, {"error": {"message": "bad music request"}})
                sr, secs = 48000, min(3, int(body.get("duration_seconds") or 1))
                pcm = b"".join(struct.pack("<hh", int(6000 * math.sin(2 * math.pi * 330 * k / sr)),
                                           int(6000 * math.sin(2 * math.pi * 330 * k / sr))) for k in range(sr * secs))
                hdr = (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, sr, sr * 4, 4, 16)
                       + b"data" + struct.pack("<I", len(pcm)))
                b = hdr + pcm
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            if self.path != "/v1/video/generations":
                return self._send(404, {"error": "not found"})
            if body.get("ref_images") and body.get("model") != REF_MODEL:
                return self._send(400, {"error": {"message": "this model takes no references"}})
            if body.get("ref_images") and body.get("first_frame_image"):
                return self._send(400, {"error": {"message": "first frame or references, not both"}})
            if "lora_path" in body:
                return self._send(400, {"error": {"message": "use lora_paths"}})
            w, h, n = 64, 32, 9   # a small answer whatever was asked
            frames = bytearray()
            for i in range(n):
                frames += bytes([min(255, 40 + i * 20)]) * (w * h * 3)
            sr, secs = 32000, n / 24
            pcm = b"".join(struct.pack("<hh", int(8000 * math.sin(2 * math.pi * 440 * k / sr)),
                                       int(8000 * math.sin(2 * math.pi * 440 * k / sr)))
                           for k in range(int(sr * secs)))
            self._send(200, {"frames": n, "height": h, "width": w, "fps": 24, "format": "rgb8",
                             "data": base64.b64encode(bytes(frames)).decode(), "audio_sample_rate": sr,
                             "audio_channels": 2, "audio_format": "pcm_s16le",
                             "audio_data": base64.b64encode(pcm).decode()})
    return H


def serve(port, log_path):
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(log_path))
    return srv


if __name__ == "__main__":
    serve(int(sys.argv[1]), sys.argv[2]).serve_forever()
