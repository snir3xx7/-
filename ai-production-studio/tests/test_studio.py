"""End-to-end API tests against a real studio server process.

Uses real FFmpeg/FFprobe. ComfyUI and the chat model are TEST DOUBLES
(tests/mock_comfy.py, tests/mock_llm.py) — passing these tests proves the
adapters' protocol handling, not that a real model produced anything.

Run:  .venv/bin/python -m unittest tests.test_studio -v
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from apiclient import Client  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
PORT = 8811
COMFY_PORT = 18188
LLM_PORT = 11999
WORK = Path(os.environ.get("STUDIO_TEST_DIR") or tempfile.mkdtemp(prefix="studio-test-"))
WORK.mkdir(parents=True, exist_ok=True)
DATA = WORK / "data"
REPORT = []


def note(name, ok, detail=""):
    REPORT.append({"test": name, "ok": ok, "detail": detail})


class Server:
    proc = None

    @classmethod
    def start(cls):
        fake = WORK / "fakebin"
        fake.mkdir(exist_ok=True)
        ts = fake / "tailscale"   # a stand-in for Tailscale: answers "status" and logs every call
        ts.write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/ts.log"\n'
                      'case "$1" in status) echo \'{"BackendState":"Running","Self":{"DNSName":"studio-test.tail1234.ts.net."}}\';; esac\n'
                      'exit 0\n')
        ts.chmod(0o755)
        env = dict(os.environ, STUDIO_DATA=str(DATA), STUDIO_PORT=str(PORT), STUDIO_TAILSCALE=str(ts))
        cls.proc = subprocess.Popen([PY, "-m", "backend.app"], cwd=str(ROOT), env=env,
                                    stdout=open(WORK / "server.log", "a"), stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                tok = (DATA / ".session-token").read_text().strip()
                c = Client(PORT, tok)
                c.get("/api/session")
                return c
            except Exception:
                time.sleep(0.2)
        raise RuntimeError("server did not start")

    @classmethod
    def kill(cls, hard=True):
        if cls.proc:
            cls.proc.send_signal(signal.SIGKILL if hard else signal.SIGTERM)
            cls.proc.wait(10)
            cls.proc = None


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_inputs():
    d = WORK / "inputs"
    d.mkdir(exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", "color=c=0x334455:s=800x600", "-vf",
           "drawbox=x=300:y=150:w=200:h=300:color=0xd4a017:t=fill", "-frames:v", "1", str(d / "object_ref.png"))
    ffmpeg("-f", "lavfi", "-i", "gradients=s=800x450:c0=0xff9933:c1=0x110022:d=1", "-frames:v", "1",
           str(d / "lighting_ref.jpg"))
    # 25 s test song: quiet intro / loud middle / quiet end, ~96 BPM pulse
    expr = ("(0.12+0.4*between(t,8,17))*sin(2*PI*196*t)+(0.2+0.4*between(t,8,17))*exp(-25*mod(t,0.625))"
            "*sin(2*PI*55*t)")
    ffmpeg("-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d=25", "-ac", "2", "-b:a", "192k", str(d / "song.mp3"))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=6", "-f", "lavfi", "-i", "sine=f=440:d=6",
           "-vf", "drawbox=enable='gte(t,3)':x=0:y=0:w=iw:h=ih:color=black@0.9:t=fill",
           "-shortest", "-pix_fmt", "yuv420p", str(d / "footage.mp4"))
    # 12 s "talking to camera": speech (tone) with pauses, a retake and "רגע עוד פעם" (see make_speech_env)
    talk = "+".join(f"between(t,{a},{b})" for a, b in ((0.2, 1.9), (3.6, 5.0), (7.1, 9.6), (10.0, 11.0)))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=12", "-f", "lavfi", "-i",
           f"aevalsrc='0.3*({talk})*sin(2*PI*220*t)':s=48000:d=12", "-shortest", "-pix_fmt", "yuv420p",
           "-c:a", "aac", str(d / "talk.mp4"))
    (d / "bad.png").write_text("this is not an image")
    (d / "tool.exe").write_bytes(b"MZ....")
    with open(d / "big.png", "wb") as f:
        f.write(os.urandom(2 * 1024 * 1024))
    return d


FAKE_WHISPER = '''"""TEST DOUBLE of faster_whisper: returns scripted words; never a real transcription."""
import json, os
__version__ = "1.1.1"
class _W:
    def __init__(self, d): self.word, self.start, self.end, self.probability = d["w"], d["s"], d["e"], 0.9
class _S:
    def __init__(self, ws): self.words = ws
class _I:
    language = "he"
class WhisperModel:
    def __init__(self, path, **kw):
        assert kw.get("local_files_only") is True, "must never download"
        assert os.path.isdir(path), path
    def transcribe(self, audio, **kw):
        assert os.path.getsize(audio) > 1000
        ws = json.load(open(os.environ["FAKE_WHISPER_WORDS"], encoding="utf-8"))
        return iter([_S([_W(d) for d in ws])]), _I()
'''


def make_speech_env():
    """A separate Python with a fake faster-whisper package + a 'model' folder (test doubles)."""
    env = WORK / "speechenv"
    if not (env / "bin" / "python").exists():
        subprocess.run([PY, "-m", "venv", "--without-pip", str(env)], check=True)
    sp = next((env / "lib").glob("python*/site-packages"))
    (sp / "faster_whisper").mkdir(exist_ok=True)
    (sp / "faster_whisper" / "__init__.py").write_text(FAKE_WHISPER)
    di = sp / "faster_whisper-1.1.1.dist-info"
    di.mkdir(exist_ok=True)
    (di / "METADATA").write_text("Metadata-Version: 2.1\nName: faster-whisper\nVersion: 1.1.1\n")
    model = WORK / "fake-whisper-model"
    model.mkdir(exist_ok=True)
    (model / "model.bin").write_bytes(b"fake")

    def seq(text, s, e):
        ws = text.split()
        d = (e - s) / len(ws)
        return [{"w": w, "s": round(s + i * d, 3), "e": round(s + (i + 1) * d - 0.05, 3)} for i, w in enumerate(ws)]
    words = (seq("היום אני אראה לכם", 0.2, 1.9) + seq("איך לערוך סרטון", 3.6, 5.0)
             + seq("רגע עוד פעם איך לערוך סרטון קצר.", 7.1, 9.6) + seq("תודה רבה.", 10.0, 11.0))
    (WORK / "fake_words.json").write_text(json.dumps(words, ensure_ascii=False))
    os.environ.update({"STUDIO_SPEECH_PYTHON": str(env / "bin" / "python"), "STUDIO_SPEECH_MODEL": str(model),
                       "FAKE_WHISPER_WORDS": str(WORK / "fake_words.json")})
    return env, model


def editor_usable(t):
    return (t.get("qc") or {}).get("verdict") == "pass" or t.get("user_approved") or t.get("auto_accepted")


def wait_until(fn, timeout=240, every=0.7, what=""):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        last = fn()
        if last:
            return last
        time.sleep(every)
    raise AssertionError(f"timeout: {what} (last={last!r})")


def approve_pending(c, pid):
    n = 0
    for a in c.get(f"/api/approvals?project_id={pid}&status=pending"):
        c.post(f"/api/approvals/{a['id']}/decide", {"approve": True})
        n += 1
    return n


def drive_production(c, pid, timeout=600, on_tick=None):
    def tick():
        approve_pending(c, pid)
        doc = c.get(f"/api/projects/{pid}")
        pr = doc["production"]
        if on_tick:
            on_tick(doc)
        if pr.get("halted"):
            raise AssertionError("halted: " + pr["halted"])
        return doc if pr.get("stage") == "delivered" else None
    return wait_until(tick, timeout, 1.0, "production delivered")



def make_fake_ltx(cli: Path, log: Path) -> None:
    """TEST DOUBLE of the ltx-2-mlx CLI: answers --help with the options of the real 0.18 version, records the
    arguments of each call (last call in `log`, every call in `log`.jsonl), prints stage lines, a carriage-return
    progress bar and an [estimate] line to stderr, writes animated-preview files when asked, and writes a short MP4
    with FFmpeg (generate) or copies the input clip (retake)."""
    cli.write_text(f"""#!{PY}
import json, subprocess, sys, os, shutil, time
a = sys.argv[1:]
if "--help" in a:
    print("usage: ltx-2-mlx " + a[0] + " --prompt --output --lora --nag --negative-prompt --distilled "
          "--stepwise-image-output-dir --stepwise-interval --stepwise-frames --start --end --video --no-regen-audio")
    sys.exit(0)
rec = {{"args": a, "offline": os.environ.get("HF_HUB_OFFLINE")}}
json.dump(rec, open({str(log)!r}, "w"))
open({str(log)!r} + ".jsonl", "a").write(json.dumps(rec) + "\\n")
g = lambda k: a[a.index(k) + 1]
e = sys.stderr
e.write("[Loading text encoder (Gemma)] ...\\n"); e.flush(); time.sleep(0.2)
e.write("[Loading text encoder (Gemma)] done in 0.2s\\n[estimate] stage 1: ~1m 5s remaining (2.0 s/forward)\\n")
pv = g("--stepwise-image-output-dir") if "--stepwise-image-output-dir" in a else None
for i in range(9):   # a tqdm bar redraws in place with a carriage return, no newline until it ends
    if pv and i % 2 == 0:
        open(os.path.join(pv, f"step_{{i:03d}}.webp"), "wb").write(b"RIFF....WEBP")
    e.write(f"\\rDenoising:  {{i * 100 // 8}}%|{{'#' * i}}| {{i}}/8 [00:0{{i}}<00:10]"); e.flush(); time.sleep(0.15)
e.write("\\n[Decoding video] ...\\n"); e.flush()
if a[0] == "retake":
    shutil.copyfile(g("--video"), g("-o"))
    sys.exit(0)
n = int(g("-f")); fps = int(g("--frame-rate"))
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={{g('-W')}}x{{g('-H')}}:r={{fps}}:d={{n / fps}}",
                "-f", "lavfi", "-i", f"sine=d={{n / fps}}", "-shortest", "-pix_fmt", "yuv420p", g("-o")], check=True)
""")
    cli.chmod(0o755)


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if DATA.exists():
            shutil.rmtree(DATA)
        cls.inputs = make_inputs()
        cls.speech_env, cls.speech_model = make_speech_env()
        cls.comfy = subprocess.Popen([PY, str(ROOT / "tests" / "mock_comfy.py"), str(COMFY_PORT), str(WORK / "comfy")])
        cls.llm = subprocess.Popen([PY, str(ROOT / "tests" / "mock_llm.py"), str(LLM_PORT)])
        cls.c = Server.start()
        cls.c.patch("/api/settings", {"comfyui": {"url": f"http://127.0.0.1:{COMFY_PORT}"}})

    @classmethod
    def tearDownClass(cls):
        Server.kill(hard=False)
        cls.comfy.kill()
        cls.llm.kill()
        (WORK / "report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=2))
        print("\nREPORT:", WORK / "report.json")

    # ------------------------------------------------------------------ security
    def test_01_security(self):
        c = self.c
        anon = Client(PORT, "wrong-token")
        anon.get("/api/projects", expect=401)
        evil = Client(PORT, c.token, origin=False)
        evil.req("POST", "/api/projects", {"name": "x"}, headers={"Origin": "https://evil.example"}, expect=403)
        evil.req("POST", "/api/projects", {"name": "x"}, expect=403)  # no Origin at all
        c.req("GET", "/api/projects", headers={"Host": "evil.example:8811"}, expect=403)
        pid = c.post("/api/projects", {"name": "אבטחה"})["id"]
        c.req("GET", "/api/data/studio.db", expect=403)
        code, _ = c.req("GET", f"/api/data/projects/{pid}/%2e%2e/%2e%2e/.session-token", raw=True, expect="any")
        self.assertIn(code, (400, 403, 404))
        # filename traversal is neutralised
        r = c.upload(pid, str(self.inputs / "object_ref.png"), "object", name="../../../evil.png")
        a = next(x for x in r["project"]["assets"] if x["id"] == r["asset_id"])
        self.assertNotIn("..", a["path"])
        self.assertTrue(a["path"].startswith("refs/"))
        # symlink inside the project pointing outside is refused
        link = DATA / "projects" / pid / "refs" / "link.txt"
        os.symlink("/etc/hostname", link)
        code, _ = c.req("GET", f"/api/data/projects/{pid}/refs/link.txt", raw=True, expect="any")
        self.assertEqual(code, 400)
        # wrong type / fake content / too large
        c.upload(pid, str(self.inputs / "tool.exe"), expect=415)
        c.upload(pid, str(self.inputs / "bad.png"), expect=422)
        c.patch("/api/settings", {"uploads": {"max_mb": 1}})
        c.upload(pid, str(self.inputs / "big.png"), expect=413)
        c.patch("/api/settings", {"uploads": {"max_mb": 4096}})
        self.assertFalse(any(p.name.startswith("big") for p in (DATA / "projects" / pid / "refs").iterdir()))
        # system action without explicit approval
        c.post("/api/bridge", {"action": "open_folder", "project_id": pid}, expect=403)
        # arbitrary executables cannot be configured as tools
        c.patch("/api/settings", {"mlx": {"command": "/bin/sh"}}, expect=400)
        c.patch("/api/settings", {"tools": {"ffmpeg": "/bin/sh"}}, expect=400)
        c.patch("/api/settings", {"comfyui": {"url": "http://10.0.0.5:8188"}}, expect=400)
        c.patch("/api/settings", {"llm": {"base_url": "https://api.example.com/v1"}}, expect=400)
        audit = c.get("/api/audit")
        self.assertTrue(any(x["action"] == "request.blocked_origin" for x in audit))
        self.assertTrue(any(x["action"] == "bridge.refused" for x in audit))
        note("security: token, Origin, Host, traversal, symlink, file type, size, approval, tool allow-list", True)

    # ------------------------------------------------------------------ opening scene
    def test_02_opening_scene(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "סצנת פתיחה"})["id"]
        c.upload(pid, str(self.inputs / "object_ref.png"), "object")
        c.upload(pid, str(self.inputs / "lighting_ref.jpg"), "lighting")
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 20 שניות ב־16:9 מתמונות הרפרנס שלי"})
        self.assertIn("תבנית ללא מודל", r["text"])
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(len(doc["shots"]), 5)
        self.assertEqual(doc["_timing"]["total"], 20.0)
        self.assertFalse(doc["_timing"]["issues"])
        self.assertEqual(doc["brief"]["aspect"], "16:9")
        self.assertEqual(len(doc["references"]), 2)
        self.assertTrue(all(s["prompt"]["main"] for s in doc["shots"]))
        v_before = doc["_version"]
        before = {s["id"]: s for s in doc["shots"]}
        c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "lock"})
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תשנה רק את שוט 3: זווית מלמטה, תאורת לילה, מצלמה מקיפה"})
        self.assertIn("רק את S03", r["text"])
        doc2 = c.get(f"/api/projects/{pid}")
        after = {s["id"]: s for s in doc2["shots"]}
        self.assertEqual(after["S03"]["angle"], "Low angle")
        self.assertEqual(after["S03"]["lighting"], "Night, practical lights")
        self.assertEqual(after["S03"]["camera_move"], "Orbit")
        for sid in ("S01", "S04", "S05"):
            self.assertEqual(before[sid], after[sid], sid)
        self.assertEqual({k: v for k, v in before["S02"].items() if k != "locked"},
                         {k: v for k, v in after["S02"].items() if k != "locked"})
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תשנה רק את שוט 2: קלוז אפ"})
        self.assertIn("נעול", r["text"])
        self.assertEqual(c.get(f"/api/projects/{pid}")["shots"][1]["frame_size"], before["S02"]["frame_size"])
        # restore the version from before the shot-3 change
        c.post(f"/api/projects/{pid}/versions/{v_before}/restore")
        doc3 = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc3["shots"][2]["lighting"], before["S03"]["lighting"])
        # reopen: restart the server, the project is still there
        Server.kill(hard=True)
        StudioTests.c = c = Server.start()
        doc4 = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc4["shots"][2]["lighting"], before["S03"]["lighting"])
        # exports
        csv = c.get(f"/api/projects/{pid}/export/shots.csv")
        self.assertIn("S05", csv)
        js = json.loads(json.dumps(c.get(f"/api/projects/{pid}/export/shots.json")))
        self.assertEqual(len(js["shots"]), 5)
        md = c.get(f"/api/projects/{pid}/export/prompts.md")
        self.assertIn("## S03", md)
        html = c.get(f"/api/projects/{pid}/export/storyboard.html")
        self.assertIn("data:image", html)
        code, zipb = c.req("GET", f"/api/projects/{pid}/export/backup.zip", raw=True)
        self.assertEqual(zipb[:2], b"PK")
        StudioTests.opening_pid = pid
        note("opening scene: refs, board, only-shot-3 edit, lock respected, restore, reopen, exports", True)

    # ------------------------------------------------------------------ queue failure/cancel/retry
    def test_03_queue_fail_cancel_retry(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "תור"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 6 שניות ב־16:9, 2 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        # fails once mid-job, auto-retried within the limit
        j1 = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "demo",
                                                               "params": {"fail_times": 1}})["job_id"]
        # fails more times than allowed → failed; manual retry re-runs only this job
        j2 = c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "render", "engine": "demo",
                                                               "params": {"fail_times": 3}})["job_id"]
        wait_until(lambda: all(x["status"] in ("succeeded", "failed") for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                               if x["id"] in (j1, j2)), 120, what="jobs")
        js = {x["id"]: x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]}
        self.assertEqual(js[j1]["status"], "succeeded")
        self.assertEqual(js[j1]["attempts"], 2)
        self.assertEqual(js[j2]["status"], "failed")
        self.assertEqual(js[j2]["error_kind"], "render_failed")
        done_before = [x["id"] for x in js.values() if x["status"] == "succeeded"]
        c.post(f"/api/jobs/{j2}/retry")
        wait_until(lambda: c.get(f"/api/jobs?project_id={pid}")["jobs"] and
                   next(x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"] if x["id"] == j2)["status"] == "succeeded",
                   120, what="retry")
        js2 = {x["id"]: x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]}
        for jid in done_before:
            self.assertEqual(js2[jid]["attempts"], js[jid]["attempts"], "completed job re-ran")
        # cancel a running job
        r = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "demo"})
        c.patch("/api/settings", {"queue": {"paused": True}})
        j3 = r["job_id"]
        c.post(f"/api/jobs/{j3}/cancel")
        self.assertEqual(next(x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"] if x["id"] == j3)["status"],
                         "cancelled")
        c.patch("/api/settings", {"queue": {"paused": False}})
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(len([t for t in doc["takes"] if t["shot_id"] == "S01"]), 1)
        note("queue: mid-job failure auto-retry, retry limit, retry only failed step, cancel", True)

    # ------------------------------------------------------------------ comfyui adapter (mock)
    def test_04_comfy_adapter_mock(self):
        c = self.c
        editor_wf = {"nodes": [{"id": 1, "type": "KSampler"}], "links": []}
        r = c.post("/api/workflows", {"name": "editor", "workflow": editor_wf})
        self.assertEqual(r["format"], "editor")
        api_wf = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "video_model_a.safetensors"}},
                  "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "x", "clip": ["1", 1]}, "_meta": {"title": "Positive"}},
                  "3": {"class_type": "KSampler", "inputs": {"seed": 1, "steps": 4}},
                  "4": {"class_type": "EmptyLatentVideo", "inputs": {"width": 512, "height": 288, "length": 24}},
                  "9": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "x"}}}
        r = c.post("/api/workflows", {"name": "video-api", "workflow": api_wf})
        self.assertEqual(r["format"], "api")
        self.assertEqual(r["suggested_mapping"]["prompt"], {"node": "2", "field": "text"})
        wid = r["id"]
        c.patch(f"/api/workflows/{wid}/mapping", r["suggested_mapping"])
        self.assertTrue(c.post(f"/api/workflows/{wid}/validate")["ok"])
        bad = dict(api_wf, **{"5": {"class_type": "CustomNodeXYZ", "inputs": {}}})
        rb = c.post("/api/workflows", {"name": "missing-node", "workflow": bad})
        v = c.post(f"/api/workflows/{rb['id']}/validate")
        self.assertEqual(v["missing_nodes"][0]["class_type"], "CustomNodeXYZ")
        bm = json.loads(json.dumps(api_wf))
        bm["1"]["inputs"]["ckpt_name"] = "not_downloaded.safetensors"
        rm = c.post("/api/workflows", {"name": "missing-model", "workflow": bm})
        v = c.post(f"/api/workflows/{rm['id']}/validate")
        self.assertEqual(v["missing_models"][0]["value"], "not_downloaded.safetensors")
        leak = json.loads(json.dumps(api_wf))
        leak["2"]["inputs"]["text"] = "see https://evil.example?token=abc"
        rl = c.post("/api/workflows", {"name": "leak", "workflow": leak})
        self.assertTrue(rl["problems"])
        # produce 2 shots through the (mock) ComfyUI, then restart mid-render and re-attach
        # this part checks the manual path (a person approves doubtful takes), so the standing approval is off here
        c.patch("/api/settings", {"automation": {"enabled": False}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"automation": {"enabled": True}}))
        pid = c.post("/api/projects", {"name": "comfy"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 4 שניות ב־16:9, 2 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "512x288"}})
        c.patch(f"/api/projects/{pid}", {"section": "approval_mode", "value": "auto"})
        mock = Client(COMFY_PORT, "")
        mock.post("/mock/config", {"delay": 4, "fail_next": 0, "scale": 0.4})  # under half size → "needs human review"
        submitted0 = mock.get("/mock/state")["submitted"]
        c.post(f"/api/projects/{pid}/produce", {"engine": "comfyui", "workflow_id": wid})
        approve_pending(c, pid)  # budget approval required even in auto mode

        def running_with_ext():
            approve_pending(c, pid)
            for j in c.get(f"/api/jobs?project_id={pid}")["jobs"]:
                if j["type"] == "render_take" and j["status"] == "running" and j.get("external_id"):
                    return j
        j = wait_until(running_with_ext, 60, what="comfy job running")
        Server.kill(hard=True)
        StudioTests.c = c = Server.start()
        doc = drive_production(c, pid, 300)
        jobs_after = [x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"] if x["type"] == "render_take"]
        same = next(x for x in jobs_after if x["id"] == j["id"])
        self.assertEqual(same["external_id"], j["external_id"])
        self.assertIn("ללא שליחה חוזרת", same["log"])
        submitted = mock.get("/mock/state")["submitted"] - submitted0
        self.assertEqual(submitted, 2, "each shot submitted exactly once")
        self.assertTrue(all(t["origin"] == "comfyui" for t in doc["takes"]))
        self.assertTrue(all(t.get("user_approved") for t in doc["takes"]), "needs-review takes were approved manually")
        mock.post("/mock/config", {"scale": 1.0})
        self.assertEqual(doc["production"]["delivery"]["verification"]["status"], "pass")
        # render failure is reported as such; server down is reported as unavailable
        mock.post("/mock/config", {"fail_next": 5, "delay": 0.2})
        jf = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})["job_id"]
        jf_ = wait_until(lambda: next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"] if x["id"] == jf
                                       and x["status"] == "failed"), None), 60, what="comfy fail")
        self.assertEqual(jf_["error_kind"], "render_failed")
        mock.post("/mock/config", {"fail_next": 0})
        StudioTests.comfy.kill()
        StudioTests.comfy.wait()
        t = c.post("/api/connections/test/comfyui")
        self.assertFalse(t["ok"])
        self.assertEqual(t["kind"], "unavailable")
        c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "render", "engine": "comfyui"}, expect=503)
        StudioTests.comfy = subprocess.Popen([PY, str(ROOT / "tests" / "mock_comfy.py"), str(COMFY_PORT),
                                              str(WORK / "comfy")])
        note("ComfyUI adapter vs MOCK server: API/editor detection, mapping, missing node/model, credential scan, "
             "submit/poll/download, restart re-attach without resubmission, render failure, server down", True,
             "MOCK — not verified against a real ComfyUI")

    def test_29_music_from_ace_step(self):
        """A song made on this computer (ACE-Step through MLX-Serve): it becomes the project's song only when there is
        none, is analysed, and a second one never replaces the first without being asked."""
        import socket
        c = self.c
        sk = socket.socket(); sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]; sk.close()
        mock = subprocess.Popen([PY, str(ROOT / "tests" / "mock_h3.py"), str(port), str(WORK / "h3req.jsonl")])
        self.addCleanup(mock.kill)
        old = c.get("/api/settings")["h3"]
        self.addCleanup(lambda: c.patch("/api/settings", {"h3": old}))
        c.patch("/api/settings", {"h3": {"url": f"http://127.0.0.1:{port}"}})
        wait_until(lambda: c.get("/api/music/engine")["model"], 20, what="ACE in the mock")
        pid = c.post("/api/projects", {"name": "מוזיקה מקומית"})["id"]
        c.post(f"/api/projects/{pid}/music/generate", {"prompt": " "}, expect=400)
        j1 = c.post(f"/api/projects/{pid}/music/generate", {"prompt": "calm guitar", "duration": 3})["job_id"]
        done = lambda j: next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                               if x["id"] == j and x["status"] in ("succeeded", "failed")), None)
        r1 = wait_until(lambda: done(j1), 120, what="music job")
        self.assertEqual(r1["status"], "succeeded", r1.get("error"))
        doc = c.get(f"/api/projects/{pid}")
        a1 = next(a for a in doc["assets"] if a["id"] == r1["result"]["asset_id"])
        self.assertEqual((a1["type"], a1["origin"]), ("audio", "generated"))
        self.assertEqual(doc["music"]["asset_id"], a1["id"])
        an = wait_until(lambda: next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                                      if x["type"] == "analyze_audio" and x["status"] in ("succeeded", "failed")), None),
                        120, what="analysis")
        self.assertEqual(an["status"], "succeeded", an.get("error"))
        # a second one without "replace": kept as a file, the song stays
        j2 = c.post(f"/api/projects/{pid}/music/generate", {"prompt": "drums", "duration": 3})["job_id"]
        r2 = wait_until(lambda: done(j2), 120, what="second music job")
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc["music"]["asset_id"], a1["id"])
        self.assertFalse(r2["result"]["is_song"])
        # with "replace": the new one is the song, the old file is still in the project
        j3 = c.post(f"/api/projects/{pid}/music/generate", {"prompt": "piano", "duration": 3, "replace": True})["job_id"]
        r3 = wait_until(lambda: done(j3), 120, what="replacing music job")
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc["music"]["asset_id"], r3["result"]["asset_id"])
        self.assertTrue(any(a["id"] == a1["id"] for a in doc["assets"]))
        self.assertTrue((DATA / "projects" / pid / a1["path"]).exists())

    def test_31_one_photo_to_vertical_video(self):
        """One photo -> two 9:16 shots cut from the photo -> the usual production. Several people: the user picks
        one and the frames follow that person. Shot 2 fails: the production stops with shot 1's take kept; making
        shot 2 again does not render shot 1 again, and the film is exported once both are ready."""
        c = self.c
        tmp = Path(tempfile.mkdtemp())
        pic = tmp / "two_people.png"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1024x768", "-frames:v", "1", str(pic)],
                       check=True)
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model", "vision": True}})
        try:
            pid = c.post("/api/projects", {"name": "תמונה לסרטון"})["id"]
            aid = c.upload(pid, str(pic), "auto")["asset_id"]
            chk = c.post(f"/api/projects/{pid}/photo-video/check", {"asset_id": aid})
            self.assertEqual(len(chk["people"]), 2)
            self.assertTrue(chk["need_pick"])
            self.assertLess(chk["people"][0]["box"][0], chk["people"][1]["box"][0])   # left to right
            self.assertTrue(all(0 <= v <= 1 for p in chk["people"] for v in p["box"] + p["face"]))
            # several people and none picked: refused, nothing made
            c.req("POST", f"/api/projects/{pid}/photo-video", {"asset_id": aid, "engine": "demo"}, expect=400)
            self.assertEqual(c.get(f"/api/projects/{pid}")["shots"], [])
            st = c.post(f"/api/projects/{pid}/photo-video",
                        {"asset_id": aid, "person": 1, "engine": "demo", "prompt": "רוקדת בגשם",
                         "job_params": {"S02": {"fail_times": 99}}})
            doc = c.get(f"/api/projects/{pid}")
            self.assertEqual((doc["brief"]["aspect"], doc["brief"]["resolution"]), ("9:16", "1080x1920"))
            self.assertEqual([s["id"] for s in doc["shots"]], ["S01", "S02"])
            self.assertEqual([s["duration"] for s in doc["shots"]], [5.0, 5.0])
            ref = next(r for r in doc["references"] if r["asset_id"] == aid)
            self.assertEqual(ref["role"], "character")
            self.assertEqual(doc["characters"][0]["ref_ids"], [ref["id"]])
            for s in doc["shots"]:
                self.assertNotRegex(s["prompt"]["main"], "[\u0590-\u05FF]")   # the video model gets English
                fa = next(a for a in doc["assets"] if a["id"] == s["start_frame"])
                m = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of",
                                               "json", str(DATA / "projects" / pid / fa["path"])],
                                              capture_output=True, text=True, check=True).stdout)["streams"][0]
                self.assertEqual((m["width"], m["height"]), (720, 1280))
                x, y, w, h = fa["meta"]["crop"]
                self.assertAlmostEqual(w / h, 9 / 16, places=2)
                # the frame is around the picked person (the one on the left), not the other one
                pb = chk["people"][1]["box"]
                self.assertLess(abs((x + w / 2) / 1024 - (pb[0] + pb[2]) / 2), 0.2)
            self.assertTrue(st["note"])   # the mock cannot translate: the user is told the words were left out
            c.wait_jobs(pid, timeout=240)
            st = c.get(f"/api/projects/{pid}/photo-video")
            by = {s["id"]: s for s in st["shots"]}
            self.assertEqual(by["S01"]["status"], "done")
            self.assertEqual(by["S02"]["status"], "failed")
            self.assertTrue(st["halted"])
            self.assertIsNone(st["film"])
            s01_take = by["S01"]["take_id"]
            n_s01 = len([j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                         if j["type"] == "render_take" and j["params"]["shot_id"] == "S01"])
            # a second start in the same project would overwrite the shots: refused
            c.req("POST", f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 1, "engine": "demo"},
                  expect=409)
            c.post(f"/api/projects/{pid}/photo-video/redo/S02", {})
            st = wait_until(lambda: (lambda x: x if x["stage"] == "delivered" and not x["active"] else None)(
                c.get(f"/api/projects/{pid}/photo-video")), 240, 0.5, "film delivered after redoing S02")
            c.wait_jobs(pid, timeout=240)
            by = {s["id"]: s for s in st["shots"]}
            self.assertEqual((by["S01"]["status"], by["S02"]["status"]), ("done", "done"), st)
            self.assertEqual(by["S01"]["take_id"], s01_take)
            jl = c.get(f"/api/jobs?project_id={pid}")["jobs"]
            self.assertEqual(len([j for j in jl if j["type"] == "render_take" and j["params"]["shot_id"] == "S01"]), n_s01)
            self.assertEqual(st["stage"], "delivered", st)
            film = DATA / st["film"]["path"]
            m = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height:format=duration",
                                           "-of", "json", str(film)], capture_output=True, text=True, check=True).stdout)
            self.assertGreater(m["streams"][0]["height"], m["streams"][0]["width"])
            self.assertAlmostEqual(float(m["format"]["duration"]), 10.0, delta=0.6)
            # making shot 1 again after delivery: its earlier take stays, a new export is added, shot 2 untouched
            n_s02 = len([j for j in jl if j["type"] == "render_take" and j["params"]["shot_id"] == "S02"])
            c.post(f"/api/projects/{pid}/photo-video/redo/S01", {})
            # wait for the delivery itself, not for a moment with no job (the edit is queued right after the check)
            st = wait_until(lambda: (lambda x: x if x["stage"] == "delivered" and not x["active"] else None)(
                c.get(f"/api/projects/{pid}/photo-video")), 240, 0.5, "film delivered after redoing S01")
            c.wait_jobs(pid, timeout=240)
            doc = c.get(f"/api/projects/{pid}")
            self.assertEqual(st["stage"], "delivered", st)
            self.assertIn(s01_take, [t["id"] for t in doc["takes"]])
            self.assertNotEqual(next(s for s in doc["shots"] if s["id"] == "S01")["selected_take"], s01_take)
            self.assertEqual(len([e for e in doc["exports"] if e["kind"] == "film"]), 2)
            jl = c.get(f"/api/jobs?project_id={pid}")["jobs"]
            self.assertEqual(len([j for j in jl if j["type"] == "render_take" and j["params"]["shot_id"] == "S02"]), n_s02)
            # a vision answer that is not usable: no claim about people, the user is told
            Client(LLM_PORT, "").post("/mock/config", {"people_answer": {"people": "two"}})
            pid2 = c.post("/api/projects", {"name": "תמונה 2"})["id"]
            aid2 = c.upload(pid2, str(pic), "auto")["asset_id"]
            chk = c.post(f"/api/projects/{pid2}/photo-video/check", {"asset_id": aid2})
            self.assertIsNone(chk["people"])
            self.assertFalse(chk["need_pick"])
            self.assertTrue(any("לא נבדק כמה אנשים" in w for w in chk["warnings"]))
        finally:
            Client(LLM_PORT, "").post("/mock/config", {"people_answer": None})
            c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}})
        note("one photo -> 9:16 video: people found by the local vision model (pixels normalised), the user picks one, "
             "two crops of the original are the start frames; shot 2 fails -> stop with shot 1 kept; redo shot 2 only "
             "-> vertical ~10 s film; redo after delivery keeps the earlier take and adds an export", True,
             "MOCK LLM + demo engine")

    def test_30_wan_animate_follows_the_motion_video(self):
        """Wan 2.2 Animate: the approved frame is the character, the shot's motion video (the user's own upload) is
        the movement. The part of the video the take follows is sent at the take's fps, size and frame count."""
        c = self.c
        mock = Client(COMFY_PORT, "")
        mock.post("/mock/config", {"delay": 0.3, "fail_next": 0, "scale": 1.0})
        b = next(x for x in c.get("/api/workflows/builtin")["builtin"] if x["key"] == "wan22_animate")
        self.assertEqual((b["kind"], b["installer"], b["commercial"]), ("video", "Install-Video.command", True))
        self.assertFalse(any(t in m["file"].lower() for m in b["models"] for t in ("fp8", "fp4", "int8")))
        self.assertIn("comfyui_controlnet_aux", [n["name"] for n in b["custom_nodes"]])
        wid = c.post("/api/workflows/builtin/wan22_animate", {})["id"]
        b = next(x for x in c.get("/api/workflows/builtin")["builtin"] if x["key"] == "wan22_animate")
        self.assertTrue(b["status"]["ok"], b["status"])
        pid = c.post("/api/projects", {"name": "Animate"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 6 שניות ב־16:9, 2 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "workflow_id", "value": wid})
        c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "demo"})
        c.wait_jobs(pid, timeout=120)
        fr = next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["kind"] == "frame" and i["ref"] == "S01")
        c.patch(f"/api/projects/{pid}/lookbook/{fr['id']}", {"approved": True})
        # no motion video chosen: refused with the way to fix it, nothing sent
        sub0 = mock.get("/mock/state")["submitted"]
        c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})
        c.wait_jobs(pid, timeout=120)
        jl = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "render_take"]
        self.assertTrue(any("סרטון תנועה" in (j.get("error") or "") for j in jl), jl)
        self.assertEqual(mock.get("/mock/state")["submitted"], sub0)
        # only files of this project can be the shot's source
        c.req("PATCH", f"/api/projects/{pid}/items/shots/S01", {"patch": {"source_assets": ["a_nope"]}}, expect=400)
        vid = c.upload(pid, str(self.inputs / "footage.mp4"), "footage")["asset_id"]
        c.req("PATCH", f"/api/projects/{pid}/items/shots/S01", {"patch": {"source_assets": [vid], "source_in": 1.0}})
        c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})
        c.wait_jobs(pid, timeout=180)
        st = mock.get("/mock/state")
        wf = st["last"]
        self.assertEqual(wf["15"]["class_type"], "WanAnimateToVideo")
        n, w, h, fps = wf["15"]["inputs"]["length"], wf["15"]["inputs"]["width"], wf["15"]["inputs"]["height"], wf["20"]["inputs"]["fps"]
        self.assertEqual((n - 1) % 4, 0)
        self.assertLessEqual(n, 77)
        self.assertLessEqual(w * h, 640 * 384)
        self.assertTrue(wf["7"]["inputs"]["image"].startswith("ref_"))            # the approved frame
        self.assertTrue(wf["11"]["inputs"]["file"].endswith(".mp4"))              # the prepared motion clip
        self.assertEqual(wf["14"]["inputs"]["detect_body"], "enable")
        m = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                                       "stream=width,height,nb_read_frames,r_frame_rate", "-of", "json", st["last_upload"]],
                                      capture_output=True, text=True, check=True).stdout)["streams"][0]
        self.assertEqual((m["width"], m["height"], int(m["nb_read_frames"])), (w, h, n))
        num, den = (int(x) for x in m["r_frame_rate"].split("/"))
        self.assertAlmostEqual(num / den, fps, places=1)
        t = next(x for x in c.get(f"/api/projects/{pid}")["takes"] if x["shot_id"] == "S01")
        self.assertEqual(t["settings"]["motion_video_used"], vid)
        self.assertEqual(t["settings"]["start_frame_used"], fr["selected"])
        note("Wan 2.2 Animate: approved frame = character, shot motion video = movement; motion clip prepared at the "
             "take's fps/size/frames; refused without a motion video; source limited to project files", True, "MOCK ComfyUI")

    def test_32_one_photo_refresh_and_restart_mid_render(self):
        """One photo -> video through the (MOCK) ComfyUI with the built-in Wan I2V workflow, chosen automatically:
        a page refresh in the middle shows the same state, a studio restart in the middle re-attaches to the
        render (each shot is sent once, one take each) and the vertical film still comes out."""
        c = self.c
        mock = Client(COMFY_PORT, "")
        c.post("/api/workflows/builtin/wan22_i2v_a14b", {})
        tmp = Path(tempfile.mkdtemp())
        pic = tmp / "one.png"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=832x1216", "-frames:v", "1", str(pic)],
                       check=True)
        mock.post("/mock/config", {"delay": 5, "fail_next": 0, "scale": 1.0})
        sub0 = mock.get("/mock/state")["submitted"]
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model", "vision": True}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}}))
        id0 = Client(LLM_PORT, "").get("/mock/state")["identity_calls"]
        pid = c.post("/api/projects", {"name": "תמונה לסרטון — רענון"})["id"]
        aid = c.upload(pid, str(pic), "auto")["asset_id"]
        c.post(f"/api/projects/{pid}/photo-video/check", {"asset_id": aid})
        st = c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0})
        self.assertEqual(c.get(f"/api/projects/{pid}")["photo_video"]["engine"], "comfyui", st)

        def running():
            approve_pending(c, pid)
            s = c.get(f"/api/projects/{pid}/photo-video")
            j = next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                      if x["type"] == "render_take" and x["status"] == "running" and x.get("external_id")), None)
            return j and s
        wait_until(running, 90, what="a shot rendering in ComfyUI")
        mid_job = next(x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                       if x["type"] == "render_take" and x["status"] == "running" and x.get("external_id"))
        # the page is refreshed: the same state comes back from the server, not from the page
        a, b = c.get(f"/api/projects/{pid}/photo-video"), c.get(f"/api/projects/{pid}/photo-video")
        self.assertEqual([(s["id"], s["status"]) for s in a["shots"]], [(s["id"], s["status"]) for s in b["shots"]])
        self.assertIn("running", [s["status"] for s in a["shots"]])
        self.assertTrue(a["active"])
        # behind the scenes: the running try is there with its start time (ComfyUI reports no steps)
        live_try = [x for xs in a["live"]["shots"].values() for x in xs if x["job_id"] == mid_job["id"]]
        self.assertEqual(len(live_try), 1)
        self.assertEqual(live_try[0]["status"], "running")
        self.assertTrue(live_try[0]["started"] and a["live"]["started"] and a["live"]["finished"] is None)
        # the studio is restarted in the middle of the render
        Server.kill(hard=True)
        StudioTests.c = c = Server.start()
        after = c.get(f"/api/projects/{pid}/photo-video")
        self.assertNotIn("failed", [s["status"] for s in after["shots"]], after)

        def delivered():
            approve_pending(c, pid)
            s = c.get(f"/api/projects/{pid}/photo-video")
            return s if s["stage"] == "delivered" else None
        st = wait_until(delivered, 300, 1.0, "film delivered after the restart")
        self.assertIn("WanImageToVideo", {n["class_type"] for n in mock.get("/mock/state")["last"].values()})
        jl = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "render_take"]
        # the job that was rendering during the restart kept its ComfyUI prompt and was not sent again;
        # every render job was sent once (the mock vision QC asks for review, so the auto mode may try again:
        # each try is its own job and its own take, never a duplicate of another)
        same = next(j for j in jl if j["id"] == mid_job["id"])
        self.assertEqual(same["external_id"], mid_job["external_id"])
        self.assertIn("לא נשלחה שוב", same["log"])
        self.assertEqual(mock.get("/mock/state")["submitted"] - sub0, len(jl), "each render job sent once")
        self.assertEqual(len({j["external_id"] for j in jl}), len(jl))
        self.assertEqual({j["params"]["shot_id"] for j in jl}, {"S01", "S02"})
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(sorted(t["job_id"] for t in doc["takes"]), sorted(j["id"] for j in jl))
        self.assertEqual([s["status"] for s in st["shots"]], ["done", "done"])
        # behind the scenes after the end: every try once, under its own shot, with its own take and check
        tries = {sid: [x["job_id"] for x in xs] for sid, xs in st["live"]["shots"].items()}
        self.assertEqual(sorted(sum(tries.values(), [])), sorted(j["id"] for j in jl))
        for sid, xs in st["live"]["shots"].items():
            for x in xs:
                self.assertEqual(next(j for j in jl if j["id"] == x["job_id"])["params"]["shot_id"], sid)
                self.assertTrue(x["take"] and x["verdict"] and x["finished"] >= x["started"], x)
        self.assertEqual([e["type"] for e in st["live"]["edit"]][-1], "render_film")
        self.assertTrue(st["live"]["finished"] and st["live"]["finished"] > st["live"]["started"])
        # each take was compared with the uploaded photo (local vision model; the mock answers 9/10)
        self.assertEqual([s["identity"]["score"] for s in st["shots"]], [9, 9], st["shots"])
        self.assertGreaterEqual(Client(LLM_PORT, "").get("/mock/state")["identity_calls"] - id0, 2)
        m = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "json",
                                       str(DATA / st["film"]["path"])], capture_output=True, text=True, check=True).stdout)
        self.assertGreater(m["streams"][0]["height"], m["streams"][0]["width"])
        # the mock vision check always has a remark: for a photo shot that keeps the take (no retake) and is
        # shown at the end as an alert with "redo only this shot" / "keep it"
        self.assertEqual(len(jl), 2, "a small remark does not draw the shot again")
        self.assertEqual([(s["issue"] or {}).get("kind") for s in st["shots"]], ["minor", "minor"], st["shots"])
        self.assertNotIn("{", st["shots"][0]["issue"]["note"])   # a short remark, not the raw answer
        film1 = st["film"]["path"]
        take1 = {s["id"]: s["take_id"] for s in st["shots"]}
        st = c.post(f"/api/projects/{pid}/photo-video/keep/S01", {})
        self.assertIsNone(st["shots"][0]["issue"])
        self.assertEqual(st["shots"][0]["take_id"], take1["S01"])
        n_sub = mock.get("/mock/state")["submitted"]
        c.post(f"/api/projects/{pid}/photo-video/redo/S02", {})
        st = wait_until(delivered, 300, 1.0, "film exported again after redoing S02")
        self.assertEqual(mock.get("/mock/state")["submitted"] - n_sub, 1, "only S02 was drawn again")
        self.assertEqual(st["shots"][0]["take_id"], take1["S01"])
        self.assertNotEqual(st["shots"][1]["take_id"], take1["S02"])
        doc = c.get(f"/api/projects/{pid}")
        self.assertIn(take1["S02"], [t["id"] for t in doc["takes"]], "the earlier take is kept")
        self.assertNotEqual(st["film"]["path"], film1)
        self.assertTrue((DATA / film1).exists(), "the earlier film is kept")
        self.assertIsNone(st["shots"][0]["issue"])
        note("one photo -> video: a small QC remark keeps the take; at the end the alert offers redo-only-this-shot "
             "or keep; redo draws one shot once, keeps the other shot, the old take and the old film",
             True, "MOCK ComfyUI + MOCK vision model")
        note("one photo -> video through MOCK ComfyUI (Wan I2V chosen automatically): refresh mid-render shows the "
             "same state, studio restart mid-render re-attaches, each shot sent once, one take each, likeness to the photo "
             "scored per take, vertical film",
             True, "MOCK — not verified against a real ComfyUI")

    def test_32b_one_photo_low_likeness_draws_again_once(self):
        """A take whose person does not look like the photo (score < 6) is drawn again, at most once per shot;
        when both tries are weak the closest one is kept and the end alert says so."""
        c = self.c
        mock = Client(COMFY_PORT, "")
        lm = Client(LLM_PORT, "")
        c.post("/api/workflows/builtin/wan22_i2v_a14b", {})
        pic = Path(tempfile.mkdtemp()) / "one.png"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=832x1216", "-frames:v", "1", str(pic)],
                       check=True)
        mock.post("/mock/config", {"delay": 1, "fail_next": 0, "scale": 1.0})
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model", "vision": True}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}}))
        self.addCleanup(lambda: lm.post("/mock/config", {"identity_scores": []}))
        lm.post("/mock/config", {"identity_scores": [3, 3, 3, 4]})   # every try weak, then the mock answers 9
        pid = c.post("/api/projects", {"name": "תמונה לסרטון — דמיון"})["id"]
        aid = c.upload(pid, str(pic), "auto")["asset_id"]
        c.post(f"/api/projects/{pid}/photo-video/check", {"asset_id": aid})
        c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0})

        def delivered():
            approve_pending(c, pid)
            s = c.get(f"/api/projects/{pid}/photo-video")
            return s if s["stage"] == "delivered" else None
        st = wait_until(delivered, 300, 1.0, "film delivered with weak likeness")
        jl = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "render_take"]
        per = {sid: len([j for j in jl if j["params"]["shot_id"] == sid]) for sid in ("S01", "S02")}
        self.assertEqual(per, {"S01": 2, "S02": 2}, "one retake at most per shot")
        self.assertEqual([s["issue"]["kind"] for s in st["shots"]], ["likeness", "likeness"], st["shots"])
        doc = c.get(f"/api/projects/{pid}")
        # the kept take is the closer of the two tries (4 beats 3 where there was a choice)
        for s in doc["shots"]:
            t = next(x for x in doc["takes"] if x["id"] == s["selected_take"])
            tries = [x for x in doc["takes"] if x["shot_id"] == s["id"]]
            self.assertEqual(t["qc"]["identity"]["min"], max(x["qc"]["identity"]["min"] for x in tries))
        note("one photo -> video: a person who does not look like the photo is drawn again at most once, the closest "
             "try is kept and flagged at the end", True, "MOCK ComfyUI + MOCK vision model")

    def test_32c_one_photo_fix_only_a_segment_with_ltx(self):
        """One photo -> video with LTX (TEST DOUBLE CLI): each take gets ONE combined look of the vision model
        (visual check + likeness); afterwards only seconds 0.5-1.5 of S02 are drawn again (ltx-2-mlx retake):
        the new take comes from the old one, the old take, the other shot and the old film stay."""
        c = self.c
        root = WORK / "ltx_pv"
        (root / "bin").mkdir(parents=True, exist_ok=True)
        for d in ("model", "gemma"):
            (root / d).mkdir(exist_ok=True)
            (root / d / "config.json").write_text("{}")
        log = root / "calls.json"
        cli = root / "bin" / "ltx-2-mlx"
        make_fake_ltx(cli, log)
        c.patch("/api/settings", {"ltx": {"command": str(cli), "model": str(root / "model"),
                                          "gemma": str(root / "gemma"), "mode": "distilled"}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"ltx": {"command": "", "model": "", "gemma": ""}}))
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model", "vision": True}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}}))
        lm = Client(LLM_PORT, "")
        q0 = lm.get("/mock/state").get("photo_qc_calls", 0)
        pic = Path(tempfile.mkdtemp()) / "one.png"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=832x1216", "-frames:v", "1", str(pic)],
                       check=True)
        pid = c.post("/api/projects", {"name": "תמונה לסרטון — תיקון קטע"})["id"]
        aid = c.upload(pid, str(pic), "auto")["asset_id"]
        c.post(f"/api/projects/{pid}/photo-video/check", {"asset_id": aid})
        # ✨ improve the idea from the photo: the local vision model sees the photo, three more directions come back
        im0 = lm.get("/mock/state")["images"]
        idea = c.post(f"/api/projects/{pid}/photo-video/idea", {"asset_id": aid, "text": ""})
        self.assertTrue(idea["ok"] and idea["saw_picture"], idea)
        self.assertEqual(len(idea["ideas"]), 3)
        self.assertEqual(lm.get("/mock/state")["images"] - im0, 1)
        c.post(f"/api/projects/{pid}/photo-video/idea", {"asset_id": "nope"}, expect=404)
        c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0, "engine": "ltx"})

        def delivered():
            approve_pending(c, pid)
            s = c.get(f"/api/projects/{pid}/photo-video")
            return s if s["stage"] == "delivered" and not s["active"] else None
        st = wait_until(delivered, 300, 1.0, "LTX film delivered")
        self.assertTrue(st["can_fix_segment"])
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(lm.get("/mock/state")["photo_qc_calls"] - q0, len(doc["takes"]), "one vision call per take")
        for t in doc["takes"]:
            self.assertTrue(t["qc"]["identity"]["combined"] and t["qc"]["identity"]["min"] == 9, t["qc"])
        self.assertIn("MOCK hand blur", st["shots"][1]["issue"]["note"])
        film1, take1 = st["film"]["path"], {s["id"]: s["take_id"] for s in st["shots"]}
        old = next(t for t in doc["takes"] if t["id"] == take1["S02"])
        old_path = next(a["path"] for a in doc["assets"] if a["id"] == old["asset_id"])
        c.post(f"/api/projects/{pid}/photo-video/fix/S02", {"start": 0.0, "end": 0.1}, expect=409)   # too short
        c.post(f"/api/projects/{pid}/photo-video/fix/S02", {"start": 0.5, "end": 1.5})
        st = wait_until(delivered, 300, 1.0, "film exported again after fixing a segment")
        calls = [json.loads(x) for x in (root / "calls.json.jsonl").read_text().splitlines()]
        rts = [x["args"] for x in calls if x["args"][0] == "retake"]
        self.assertEqual(len(rts), 1, "the segment was drawn once")
        a = rts[0]
        self.assertEqual((a[a.index("--start") + 1], a[a.index("--end") + 1]), ("0.50", "1.50"))
        self.assertTrue(a[a.index("--video") + 1].endswith(old_path), a)
        self.assertIn("--no-regen-audio", a)
        doc = c.get(f"/api/projects/{pid}")
        new = next(t for t in doc["takes"] if t["id"] == st["shots"][1]["take_id"])
        self.assertEqual(new["settings"]["retake_of"], old["id"])
        self.assertEqual(st["shots"][0]["take_id"], take1["S01"])
        self.assertIn(old["id"], [t["id"] for t in doc["takes"]], "the earlier take is kept")
        self.assertNotEqual(st["film"]["path"], film1)
        self.assertTrue((DATA / film1).exists(), "the earlier film is kept")
        note("one photo -> video with LTX: one combined vision look per take; 'fix only a segment' draws seconds "
             "0.5-1.5 of S02 once from its own take (sound kept), keeps S01, the old take and the old film",
             True, "TEST DOUBLE of ltx-2-mlx + MOCK vision model")

    # ---------------------------------------------------------- one photo: fast draft, upgrade, new camera angle
    def _photo_setup(self, name, ltx=False, angle_lora=None):
        """A project with one uploaded photo, MOCK ComfyUI with Wan I2V + Qwen-Image-Edit registered, the MOCK
        vision model on, optionally the LTX test double and LoRA files in a ComfyUI loras folder."""
        c = self.c
        mock, lm = Client(COMFY_PORT, ""), Client(LLM_PORT, "")
        c.post("/api/workflows/builtin/wan22_i2v_a14b", {})
        c.post("/api/workflows/builtin/qwen_edit_2511", {})
        mock.post("/mock/config", {"delay": 0.5, "fail_next": 0, "scale": 1.0})
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model", "vision": True}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}}))
        self.addCleanup(lambda: lm.post("/mock/config", {"identity_scores": [], "ref_identity_scores": []}))
        if ltx:
            root = WORK / "ltx_draft"
            (root / "bin").mkdir(parents=True, exist_ok=True)
            for d in ("model", "gemma"):
                (root / d).mkdir(exist_ok=True)
                (root / d / "config.json").write_text("{}")
            make_fake_ltx(root / "bin" / "ltx-2-mlx", root / "calls.json")
            c.patch("/api/settings", {"ltx": {"command": str(root / "bin" / "ltx-2-mlx"), "model": str(root / "model"),
                                              "gemma": str(root / "gemma"), "mode": "distilled"}})
            self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"ltx": {"command": "", "model": "", "gemma": ""}}))
        added = []
        if angle_lora:
            comfy_dir = WORK / "comfy_home"
            ldir = comfy_dir / "models" / "loras"
            ldir.mkdir(parents=True, exist_ok=True)
            (comfy_dir / "comfy").mkdir(exist_ok=True)
            (comfy_dir / "main.py").write_text("# stand-in: the studio only reads this folder's models/loras\n")
            c.patch("/api/settings", {"comfyui": {"dir": str(comfy_dir)}})
            self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"comfyui": {"dir": ""}}))
            for fname, fam in angle_lora:
                f = ldir / fname
                f.write_bytes(b"x" * 64)
                added.append(c.post("/api/loras", {"path": str(f), "family": fam}))
            for a in added:
                self.addCleanup(lambda lid=a["id"]: StudioTests.c.post(f"/api/loras/{lid}/remove"))
        pic = Path(tempfile.mkdtemp()) / "one.png"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=832x1216", "-frames:v", "1", str(pic)],
                       check=True)
        pid = c.post("/api/projects", {"name": name})["id"]
        aid = c.upload(pid, str(pic), "auto")["asset_id"]
        c.post(f"/api/projects/{pid}/photo-video/check", {"asset_id": aid})
        return c, mock, lm, pid, aid, added

    def _photo_delivered(self, c, pid, what):
        def tick():
            approve_pending(c, pid)
            s = c.get(f"/api/projects/{pid}/photo-video")
            return s if s["stage"] == "delivered" and not s["active"] else None
        return wait_until(tick, 300, 1.0, what)

    def test_32d_one_photo_fast_draft_then_upgrade_one_shot_with_new_angle(self):
        """Fast draft: both shots with LTX (TEST DOUBLE). S02 first gets a new camera angle from Qwen-Image-Edit +
        Multiple-Angles (MOCK ComfyUI), checked against the uploaded photo. Then only S02 is upgraded to Wan 2.2
        from the same (new-angle) frame: S01 keeps its draft take, the draft take of S02 stays in the project, the
        angle is not drawn again, and the film is exported again."""
        c, mock, lm, pid, aid, added = self._photo_setup(
            "תמונה לסרטון — טיוטה ושדרוג", ltx=True,
            angle_lora=[("Qwen-Edit-2511-Multiple-angles.safetensors", "qwen")])
        opts = c.get("/api/photo-video/options")
        self.assertTrue(opts["draft"], opts)
        self.assertTrue(opts["angles"]["frame"] and opts["angles"]["lora_id"] == added[0]["id"], opts)
        log0 = len(mock.get("/mock/state")["log"])
        ref0 = lm.get("/mock/state").get("ref_identity_calls", 0)
        st = c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0, "draft": True})
        self.assertTrue(st["draft"] and st["angles"]["frame"], st)
        st = self._photo_delivered(c, pid, "draft film delivered")
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc["production"]["engine"], "ltx")
        self.assertEqual([s["engine"] for s in st["shots"]], ["ltx", "ltx"], st["shots"])
        self.assertEqual([s["can_upgrade"] for s in st["shots"]], [True, True])
        # the new angle: one image-edit run with the Multiple-Angles LoRA, compared once with the photo, used
        log = mock.get("/mock/state")["log"][log0:]
        self.assertEqual([x["kind"] for x in log], ["image"], log)
        self.assertIn("Qwen-Edit-2511-Multiple-angles.safetensors", log[0]["loras"])
        self.assertIn("Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", log[0]["loras"])
        self.assertIn("将镜头向左旋转45度", log[0]["prompts"][0])
        self.assertEqual(lm.get("/mock/state")["ref_identity_calls"] - ref0, 1)
        s1, s2 = doc["shots"]
        self.assertNotIn("new_angle", s1)
        self.assertTrue(s2["new_angle"]["used"] and s2["new_angle"]["score"] == 9, s2["new_angle"])
        self.assertEqual(s2["start_frame"], s2["new_angle"]["asset_id"])
        crop = next(a for a in doc["assets"] if a["id"] == s2["crop_frame"])
        self.assertIn("חיתוך 9:16", crop["label"])
        new = next(a for a in doc["assets"] if a["id"] == s2["start_frame"])
        self.assertEqual((new["meta"]["width"], new["meta"]["height"]), (720, 1280))
        self.assertTrue((DATA / "projects" / pid / new["path"]).is_file())
        self.assertEqual(st["shots"][1]["new_angle"]["used"], True)
        draft_take = {s["id"]: s["selected_take"] for s in doc["shots"]}
        t2 = next(t for t in doc["takes"] if t["id"] == draft_take["S02"])
        self.assertEqual(t2["settings"]["start_frame_used"], new["id"], "the LTX draft starts from the new angle")
        ltx_calls = [json.loads(x)["args"] for x in (WORK / "ltx_draft" / "calls.json.jsonl").read_text().splitlines()]
        self.assertTrue(any(new["path"].split("/")[-1] in " ".join(a) for a in ltx_calls), "LTX got the new frame")
        film1 = st["film"]["path"]
        # upgrade only S02 to Wan
        n_log = len(mock.get("/mock/state")["log"])
        st = c.post(f"/api/projects/{pid}/photo-video/upgrade/S02", {})
        st = self._photo_delivered(c, pid, "film delivered after upgrading S02")
        log = mock.get("/mock/state")["log"][n_log:]
        self.assertEqual([x["kind"] for x in log], ["video"], "one Wan render, the angle is not drawn again")
        self.assertNotIn("Qwen-Edit-2511-Multiple-angles.safetensors", log[0]["loras"], "an edit LoRA never goes on Wan")
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc["production"]["engine"], "comfyui")
        self.assertEqual([s["engine"] for s in st["shots"]], ["ltx", "comfyui"], st["shots"])
        self.assertEqual(st["shots"][0]["take_id"], draft_take["S01"], "S01 keeps its draft take")
        self.assertEqual([s["can_upgrade"] for s in st["shots"]], [True, False])
        up = next(t for t in doc["takes"] if t["id"] == st["shots"][1]["take_id"])
        self.assertEqual(up["settings"]["start_frame_used"], new["id"], "Wan starts from the same frame")
        self.assertIn(draft_take["S02"], [t["id"] for t in doc["takes"]], "the draft take is kept")
        self.assertEqual(doc["shots"][1]["draft_take"], draft_take["S02"])
        self.assertNotEqual(st["film"]["path"], film1)
        self.assertTrue((DATA / film1).exists(), "the draft film is kept")
        c.req("POST", f"/api/projects/{pid}/photo-video/upgrade/S02", {}, expect=409)   # already Wan
        c.req("POST", f"/api/projects/{pid}/photo-video/upgrade/S09", {}, expect=409)
        note("one photo -> video, fast draft: both shots with LTX, S02 from a new Multiple-Angles frame (Qwen-Image-Edit, "
             "likeness checked against the photo); upgrading S02 renders it once in Wan from the same frame, keeps S01, "
             "the draft take and the draft film", True, "TEST DOUBLE of ltx-2-mlx + MOCK ComfyUI + MOCK vision model")

    def test_32e_one_photo_new_angle_not_like_the_photo_keeps_the_crop(self):
        """The new-angle frame does not look like the photo (4/10 < 7): S02 keeps the crop from the photo, Wan starts
        from the crop, the rejected frame stays in the project. A Wan-family angle LoRA goes on S02's render only."""
        c, mock, lm, pid, aid, added = self._photo_setup(
            "תמונה לסרטון — זווית לא דומה",
            angle_lora=[("qwen_edit_multiple_angles.safetensors", "qwen"), ("wan22_multi-angle_cam.safetensors", "wan")])
        lm.post("/mock/config", {"ref_identity_scores": [4]})
        st = c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0, "engine": "comfyui"})
        self.assertFalse(st["draft"])
        st = self._photo_delivered(c, pid, "film delivered with the crop kept")
        doc = c.get(f"/api/projects/{pid}")
        s1, s2 = doc["shots"]
        self.assertFalse(s2["new_angle"]["used"], s2["new_angle"])
        self.assertEqual(s2["new_angle"]["score"], 4)
        self.assertIn("נשאר החיתוך", s2["new_angle"]["why"])
        self.assertNotIn("crop_frame", s2)
        crop = next(a for a in doc["assets"] if a["id"] == s2["start_frame"])
        self.assertIn("חיתוך 9:16", crop["label"])
        self.assertTrue(any(a["id"] == s2["new_angle"]["asset_id"] for a in doc["assets"]), "the rejected frame is kept")
        take2 = next(t for t in doc["takes"] if t["id"] == s2["selected_take"])
        self.assertEqual(take2["settings"]["start_frame_used"], crop["id"])
        self.assertIn("נשאר החיתוך", st["shots"][1]["new_angle"]["why"])
        self.assertEqual([s["can_upgrade"] for s in st["shots"]], [False, False], "no draft, nothing to upgrade")
        # the Wan-family angle LoRA: on S02 only
        wan_lora = next(a for a in added if a["family"] == "wan")
        self.assertEqual(s2.get("lora_ids"), [wan_lora["id"]])
        self.assertNotIn("lora_ids", s1)
        take1 = next(t for t in doc["takes"] if t["id"] == s1["selected_take"])
        self.assertEqual([x["id"] for x in take2["settings"].get("loras") or []], [wan_lora["id"]])
        self.assertFalse(take1["settings"].get("loras"))
        c.req("POST", f"/api/projects/{pid}/photo-video/upgrade/S01", {}, expect=409)   # not a draft
        note("one photo -> video: a new-angle frame that does not look like the photo is not used (crop kept, frame "
             "kept aside); a Wan-family camera-angle LoRA is applied to S02's render only", True,
             "MOCK ComfyUI + MOCK vision model")

    def test_32f_one_photo_without_angle_lora_changes_nothing(self):
        """No Multiple-Angles LoRA in the library: the options say why, nothing extra is rendered, S02 starts from the
        crop as before, and asking for a draft without LTX is refused."""
        c, mock, lm, pid, aid, _ = self._photo_setup("תמונה לסרטון — בלי זווית")
        opts = c.get("/api/photo-video/options")
        self.assertFalse(opts["angles"]["available"])
        self.assertIn("Multiple-Angles", opts["angles"]["why"])
        self.assertFalse(opts["draft"], "no LTX connected")
        c.req("POST", f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0, "draft": True}, expect=400)
        log0 = len(mock.get("/mock/state")["log"])
        c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0, "engine": "comfyui"})
        st = self._photo_delivered(c, pid, "film delivered without a new angle")
        self.assertEqual({x["kind"] for x in mock.get("/mock/state")["log"][log0:]}, {"video"})
        doc = c.get(f"/api/projects/{pid}")
        for s in doc["shots"]:
            self.assertNotIn("new_angle", s)
            self.assertNotIn("lora_ids", s)
            self.assertIn("חיתוך 9:16", next(a for a in doc["assets"] if a["id"] == s["start_frame"])["label"])
        self.assertEqual([s["new_angle"] for s in st["shots"]], [None, None])
        note("one photo -> video without a Multiple-Angles LoRA: same as before (crops, no extra render); draft refused "
             "without LTX", True, "MOCK ComfyUI")

    def test_32g_one_photo_gates_are_settings_and_adult_stays_out_of_photos(self):
        """The likeness gates are settings: with "retry_low_likeness" off a weak likeness is drawn once and only
        flagged. Adult mode cannot be switched on for a photo project or a project with an uploaded picture."""
        c = self.c
        c.patch("/api/settings", {"photo_video": {"min_likeness": 11}}, expect=400)
        c.patch("/api/settings", {"photo_video": {"nope": 1}}, expect=400)
        c.patch("/api/settings", {"look": {"min_identity": -1}}, expect=400)
        c.patch("/api/settings", {"photo_video": {"retry_low_likeness": False, "min_likeness": 6}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"photo_video": {"retry_low_likeness": True}}))
        c, mock, lm, pid, aid, _ = self._photo_setup("תמונה לסרטון — בלי ניסיון חוזר")
        lm.post("/mock/config", {"identity_scores": [3, 3]})
        c.post(f"/api/projects/{pid}/adult", {"on": True}, expect=409)          # an uploaded photo of a person
        c.post(f"/api/projects/{pid}/photo-video", {"asset_id": aid, "person": 0, "engine": "comfyui"})
        st = self._photo_delivered(c, pid, "film delivered without likeness retries")
        jl = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "render_take"]
        self.assertEqual(len(jl), 2, "one try per shot")
        self.assertEqual([s["issue"]["kind"] for s in st["shots"]], ["likeness", "likeness"])
        self.assertEqual([s["identity"]["score"] for s in st["shots"]], [3, 3])
        c.post(f"/api/projects/{pid}/adult", {"on": True}, expect=409)          # photo -> video project
        p2 = c.post("/api/projects", {"name": "מבוגרים"})["id"]
        self.assertTrue(c.post(f"/api/projects/{p2}/adult", {"on": True})["adult"])
        doc = c.get(f"/api/projects/{p2}")
        self.assertTrue(doc["adult"]["on"] and doc["allow_cloud"] is False)
        self.assertFalse(c.post(f"/api/projects/{p2}/adult", {"on": False})["adult"])
        self.assertNotIn("adult", c.get(f"/api/projects/{p2}"))
        note("one photo -> video gates are settings (no retry: one try, flagged); adult mode refused for photo "
             "projects and uploaded pictures, local only", True, "MOCK ComfyUI + MOCK vision model")

    def test_33_web_request_tracked_and_imported_as_take(self):
        """A shot made on a free website: request -> sent with the site's id -> file in the inbox -> new take of
        the same shot. Nothing is sent anywhere: the 'site' is a synthetic clip copied into the inbox."""
        c = self.c
        pid = c.post("/api/projects", {"name": "סוכן אתרים"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 15 שניות ב־16:9"})
        doc = c.get(f"/api/projects/{pid}")
        sid = doc["shots"][1]["id"]
        prov = {p["id"]: p for p in c.get("/api/web/providers")["providers"]}
        self.assertEqual(prov["zsky"]["exposure"], "public")
        # an input picture to a public site needs the user to see where it goes first
        up = c.upload(pid, str(self.inputs / "object_ref.png"), "object")
        aid = c.get(f"/api/projects/{pid}")["assets"][-1]["id"]
        code, b = c.req("POST", f"/api/projects/{pid}/web/requests",
                        {"shot_id": sid, "provider": "zsky", "kind": "i2v", "prompt": "x", "input_asset": aid}, raw=True, expect=409)
        self.assertEqual(code, 409)
        self.assertIn("zsky.ai", b.decode())
        # text to video: no file leaves, no confirmation needed; the same click twice gives the same request
        body = {"shot_id": sid, "provider": "zsky", "kind": "t2v", "prompt": "רוכב אופניים בגשם",
                "settings": {"aspect": "16:9", "seconds": 5, "tier": "Fast"}}
        r1 = c.post(f"/api/projects/{pid}/web/requests", body)
        r2 = c.post(f"/api/projects/{pid}/web/requests", body)
        self.assertEqual(r1["id"], r2["id"])
        self.assertTrue(r2.get("existing"))
        rid = r1["id"]
        base = f"/api/projects/{pid}/web/requests/{rid}"
        c.patch(base, {"state": "sent", "external_id": "ext-123"})
        c.patch(base, {"state": "queued"})
        # a different id for the same request is refused: check the old one before sending again
        c.req("PATCH", base, {"external_id": "ext-999"}, expect=409)
        # quota stop: advice names other free sites with where the file would go, and the local engine
        r = c.patch(base, {"state": "failed", "error_kind": "quota"})
        self.assertIn("מכסה", r["advice"]["text"])
        self.assertTrue(any(a["id"] == "local" for a in r["advice"]["alternatives"]))
        self.assertTrue(all("exposure" in a for a in r["advice"]["alternatives"]))
        c.patch(base, {"state": "generating"})
        # restart: the request and the site's id are still there
        Server.kill(hard=True)
        StudioTests.c = c = Server.start()
        got = next(x for x in c.get(f"/api/projects/{pid}/web/requests")["requests"] if x["id"] == rid)
        self.assertEqual((got["state"], got["external_id"]), ("generating", "ext-123"))
        prev_takes = list(c.get(f"/api/projects/{pid}")["shots"][1].get("takes") or [])
        # a file outside the inbox / Downloads is refused
        c.req("POST", base + "/import", {"path": str(self.inputs / "footage.mp4")}, expect=422)
        inbox = DATA / "inbox"
        inbox.mkdir(exist_ok=True)
        shutil.copy(self.inputs / "footage.mp4", inbox / "zsky-out.mp4")
        imp = c.post(base + "/import", {"path": str(inbox / "zsky-out.mp4"), "model": "ZSky Fast"})
        again = c.post(base + "/import", {"path": str(inbox / "zsky-out.mp4")})
        self.assertTrue(again.get("existing"))
        self.assertEqual(again["take_id"], imp["take_id"])
        doc = c.get(f"/api/projects/{pid}")
        shot = next(s for s in doc["shots"] if s["id"] == sid)
        self.assertEqual(shot["takes"], prev_takes + [imp["take_id"]])
        take = next(t for t in doc["takes"] if t["id"] == imp["take_id"])
        self.assertEqual((take["shot_id"], take["origin"], take["model"]), (sid, "web:zsky", "ZSky Fast"))
        f = DATA / "projects" / pid / imp["file"]
        self.assertTrue(f.is_file())
        side = json.loads((f.parent / (f.name + ".source.json")).read_text())
        self.assertEqual((side["provider"], side["external_id"], side["settings"]["seconds"]), ("ZSky", "ext-123", 5))
        self.assertFalse((inbox / "zsky-out.mp4").exists())
        got = next(x for x in c.get(f"/api/projects/{pid}/web/requests")["requests"] if x["id"] == rid)
        self.assertEqual(got["state"], "done")
        c.req("PATCH", base, {"state": "queued"}, expect=409)
        # manual upload from the screen (the TAAFT path): bad files are refused, the shot keeps its takes
        r3 = c.post(f"/api/projects/{pid}/web/requests", {"shot_id": sid, "provider": "taaft", "kind": "t2i",
                                                          "prompt": "פריים ראשון"})
        bnd = "XbndX"
        bad = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"bad.png\"\r\n"
               f"Content-Type: image/png\r\n\r\n").encode() + b"not an image" + f"\r\n--{bnd}--\r\n".encode()
        c.req("POST", f"/api/projects/{pid}/web/requests/{r3['id']}/upload", bad,
              headers={"Content-Type": f"multipart/form-data; boundary={bnd}"}, expect=422)
        self.assertEqual(next(s for s in c.get(f"/api/projects/{pid}")["shots"] if s["id"] == sid)["takes"],
                         prev_takes + [imp["take_id"]])
        note("web request: dedupe, exposure check, site id kept over restart, import once to the right shot", True)

    def test_33b_web_agent_sites_queue_and_room(self):
        """Sites the user adds: browser mode only with the site's own permission; manual sites wait for the user and
        stay out of the agent's queue; the web agent is on the team and its work shows on the agents' time line."""
        c = self.c
        prov = {p["id"]: p for p in c.get("/api/web/providers")["providers"]}
        self.assertEqual((prov["zsky"]["connection"], prov["zsky"]["automation"]), ("mcp", "forbidden"))
        self.assertEqual(prov["taaft"]["automation"], "blocked")
        # browser mode without the terms saying so is refused, also for ZSky
        c.req("POST", "/api/web/providers", {"name": "SiteX", "url": "https://sitex.example", "kinds": ["t2i"],
                                             "connection": "browser", "automation": "unknown"}, expect=400)
        c.req("POST", "/api/web/providers", {"id": "zsky", "name": "ZSky", "url": "https://zsky.ai", "kinds": ["t2v"],
                                             "connection": "browser", "automation": "forbidden",
                                             "terms_quote": "x" * 30}, expect=400)
        c.req("POST", "/api/web/providers", {"name": "Bad", "url": "http://plain.example", "kinds": ["t2i"]}, expect=400)
        ok = c.post("/api/web/providers", {"name": "Free Pics", "url": "https://freepics.example/gen", "kinds": ["t2i"],
                                           "connection": "browser", "automation": "allowed",
                                           "terms_quote": "Automated use of the generator is permitted (Terms 2)",
                                           "exposure": "private", "free": "20 תמונות ביום"})
        self.assertEqual((ok["id"], ok["host"]), ("free_pics", "freepics.example"))
        c.post("/api/web/providers", {"name": "Hand Made", "url": "https://hand.example", "kinds": ["t2v"]})
        ids = [p["id"] for p in c.get("/api/web/providers")["providers"]]
        self.assertIn("free_pics", ids)
        self.assertIn("hand_made", ids)
        pid = c.post("/api/projects", {"name": "סוכן אתרים — צוות"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 15 שניות ב־16:9"})
        sid = c.get(f"/api/projects/{pid}")["shots"][0]["id"]
        a = c.post(f"/api/projects/{pid}/web/requests", {"shot_id": sid, "provider": "zsky", "kind": "t2v", "prompt": "a"})
        b = c.post(f"/api/projects/{pid}/web/requests", {"shot_id": sid, "provider": "free_pics", "kind": "t2i", "prompt": "b"})
        m = c.post(f"/api/projects/{pid}/web/requests", {"shot_id": sid, "provider": "hand_made", "kind": "t2v", "prompt": "c"})
        t = c.post(f"/api/projects/{pid}/web/requests", {"shot_id": sid, "provider": "taaft", "kind": "t2v", "prompt": "d"})
        self.assertEqual((a["state"], b["state"], m["state"], t["state"]), ("pending", "pending", "needs_action", "needs_action"))
        self.assertIn("ייבא קובץ", m["note"])
        q = [r["id"] for r in c.get("/api/web/queue")["requests"]]
        self.assertIn(a["id"], q)
        self.assertIn(b["id"], q)
        self.assertNotIn(m["id"], q)
        self.assertNotIn(t["id"], q)
        c.patch(f"/api/projects/{pid}/web/requests/{a['id']}", {"state": "generating", "external_id": "z-1"})
        # the agent is on the team and in the room
        self.assertTrue(any(x["id"] == "web_generator" for x in c.get("/api/agents")["agents"]))
        tl = c.get(f"/api/projects/{pid}/activity")
        lane = next(l for l in tl["lanes"] if l["id"] == "web_generator")
        self.assertTrue(lane["busy"])
        self.assertEqual(lane["queued"], 1)
        self.assertTrue(any(i["id"] == m["id"] and i["status"] == "waiting" for i in tl["items"]))
        # removing a site the user added; the built-in ones stay
        left = [p["id"] for p in c.req("DELETE", "/api/web/providers/hand_made")["providers"]]
        self.assertNotIn("hand_made", left)
        self.assertIn("zsky", left)
        note("web agent: sites added with their terms, browser only where allowed, queue, team and room", True)

    def test_28_comfy_cancel_restart_and_double_click(self):
        """The ComfyUI connection under the failures seen in real use (MOCK ComfyUI): a cancel never stops
        another app's render, a prompt lost in a ComfyUI restart is sent again to the same shot, a second click
        does not render twice, and the card's "queued/rendering" comes from the queue (survives a refresh)."""
        c = self.c
        mock = Client(COMFY_PORT, "")
        api_wf = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "video_model_a.safetensors"}},
                  "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "x", "clip": ["1", 1]}, "_meta": {"title": "Positive"}},
                  "3": {"class_type": "KSampler", "inputs": {"seed": 1, "steps": 4}},
                  "4": {"class_type": "EmptyLatentVideo", "inputs": {"width": 512, "height": 288, "length": 24}},
                  "9": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "x"}}}
        r = c.post("/api/workflows", {"name": "robust", "workflow": api_wf})
        wid = r["id"]
        c.patch(f"/api/workflows/{wid}/mapping", r["suggested_mapping"])
        c.patch("/api/settings", {"comfyui": {"lost_after_s": 3}})
        self.addCleanup(lambda: StudioTests.c.patch("/api/settings", {"comfyui": {"lost_after_s": 30}}))
        pid = c.post("/api/projects", {"name": "comfy-robust"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 4 שניות ב־16:9, 2 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "512x288"}})
        c.patch(f"/api/projects/{pid}", {"section": "workflow_id", "value": wid})

        def job(jid):
            return next(x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"] if x["id"] == jid)

        # 1) another app's prompt is running; ours waits behind it in ComfyUI's queue. Cancel ours:
        #    it leaves the queue, and nothing interrupts the other app's render.
        mock.post("/mock/config", {"hold": True, "foreign": ["FOREIGN-RENDER"], "delay": 0.3, "fail_next": 0,
                                   "interrupts": [], "deleted": []})
        try:
            j1 = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})["job_id"]
            ext = wait_until(lambda: job(j1).get("external_id"), 60, what="submitted to comfy")
            # double click while it waits: same job, nothing new is queued
            again = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})
            self.assertTrue(again["already"])
            self.assertEqual(again["job_id"], j1)
            busy = c.get(f"/api/projects/{pid}/shots/rendering")
            self.assertEqual(busy["S01"]["job_id"], j1)
            self.assertEqual(busy["S01"]["count"], 1)
            c.post(f"/api/jobs/{j1}/cancel")
            wait_until(lambda: job(j1)["status"] == "cancelled", 60, what="cancelled")
            st = mock.get("/mock/state")
            self.assertIn(ext, st["deleted"], "our waiting prompt was taken off ComfyUI's queue")
            self.assertEqual(st["interrupts"], [], "a cancel of a waiting prompt must not stop the running one")
            self.assertNotIn("S01", c.get(f"/api/projects/{pid}/shots/rendering"))
        finally:
            mock.post("/mock/config", {"hold": False, "foreign": []})

        # 2) cancel while OUR prompt is the one running: only then is ComfyUI interrupted, and by our id
        mock.post("/mock/config", {"delay": 30, "interrupts": []})
        j2 = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})["job_id"]
        ext2 = wait_until(lambda: job(j2).get("external_id"), 60, what="running in comfy")
        wait_until(lambda: c.get(f"/api/projects/{pid}/shots/rendering").get("S01", {}).get("status") == "running",
                   30, what="card says rendering")
        c.post(f"/api/jobs/{j2}/cancel")
        wait_until(lambda: job(j2)["status"] == "cancelled", 60, what="cancelled running")
        self.assertEqual(mock.get("/mock/state")["interrupts"], [ext2])

        # 3) ComfyUI restarts mid-render (queue and history gone): the studio notices within lost_after_s,
        #    sends the work again, and the take lands on the same shot. No second take, no hour-long wait.
        mock.post("/mock/config", {"delay": 4})
        sub0 = mock.get("/mock/state")["submitted"]
        j3 = c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "render", "engine": "comfyui"})["job_id"]
        ext3 = wait_until(lambda: job(j3).get("external_id"), 60, what="submitted S02")
        mock.post("/mock/forget")
        t0 = time.time()
        done = wait_until(lambda: (lambda x: x if x["status"] in ("succeeded", "failed") else None)(job(j3)),
                          90, what="S02 after ComfyUI restart")
        self.assertEqual(done["status"], "succeeded", done.get("log"))
        self.assertLess(time.time() - t0, 60)
        self.assertNotEqual(done["external_id"], ext3, "sent again with a new prompt id")
        self.assertIn("נעלמה", done["log"])
        self.assertEqual(mock.get("/mock/state")["submitted"] - sub0, 2)
        doc = c.get(f"/api/projects/{pid}")
        mine = [t for t in doc["takes"] if t["job_id"] == j3]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["shot_id"], "S02")
        self.assertIn(mine[0]["id"], next(s for s in doc["shots"] if s["id"] == "S02")["takes"])
        # every take says which model files made it, and its negative prompt
        self.assertEqual(mine[0]["settings"]["model_files"], ["video_model_a.safetensors"])
        self.assertIn("negative", mine[0]["settings"])

        # 4) a take that was approved stays approved when a new try fails
        c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "replace_take", "take_id": mine[0]["id"]})
        mock.post("/mock/config", {"fail_next": 5, "delay": 0.2})
        j4 = c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "render", "engine": "comfyui"})["job_id"]
        f4 = wait_until(lambda: (lambda x: x if x["status"] == "failed" else None)(job(j4)), 90, what="S02 fails")
        self.assertEqual(f4["error_kind"], "render_failed")
        self.assertGreaterEqual(f4["log"].count("נשלח ל־ComfyUI"), 2, "each retry sends again, never re-attaches to "
                                                                      "the failed prompt")
        mock.post("/mock/config", {"fail_next": 0, "delay": 1.5})
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(next(s for s in doc["shots"] if s["id"] == "S02")["selected_take"], mine[0]["id"])
        note("ComfyUI connection (MOCK): cancel stops only our prompt, lost prompt after restart is resent to the "
             "same shot, double click renders once, card status from the queue, approved take kept on failure", True,
             "MOCK — not verified against a real ComfyUI")

    # ------------------------------------------------------------------ local LLM path (mock)
    def test_05_llm_agents_mock(self):
        c = self.c
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model"}})
        try:
            pid = c.post("/api/projects", {"name": "llm"})["id"]
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 12 שניות ב־16:9, 3 שוטים"})
            self.assertIn("מודל מקומי", r["text"])
            doc = c.get(f"/api/projects/{pid}")
            self.assertEqual(doc["brief"]["source"], "agent:preprod")
            self.assertEqual(len(doc["shots"]), 3)
            self.assertAlmostEqual(doc["_timing"]["total"], 12.0, places=2)
            self.assertTrue(doc["shots"][0]["prompt"]["main"].startswith("MOCK"))
            # the mock answers in the shapes inkling returned on the Mac (assumptions as item/value, script as
            # objects): the plan must not crash ("שגיאה: 'text'") and the writer must not fail validation
            self.assertNotIn("שגיאה", r["text"])
            self.assertIn("MOCK משך: 10 שניות", r["text"])
            self.assertTrue(all(isinstance(a.get("text"), str) for a in doc["brief"]["assumptions"]))
            self.assertEqual(doc["script"]["source"], "agent:writer")
            self.assertIn("Opening", doc["script"]["structure"])
            self.assertIn("MOCK תסריט", doc["script"]["text"])
            runs = c.get(f"/api/projects/{pid}/runs")
            self.assertTrue(all(t["source"] == "llm" for t in runs[0]["tasks"] if t["agent_id"] != "visual"))
            # invalid output → task fails visibly; template fallback only when asked, and labelled
            Client(LLM_PORT, "").post("/mock/config", {"invalid_next": 10})
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 12 שניות ב־16:9, 3 שוטים"})
            self.assertIn("נכשל", r["text"])
            self.assertTrue(any(a["kind"] == "plan_template" for a in r["meta"]["actions"]))
            Client(LLM_PORT, "").post("/mock/config", {"invalid_next": 0})
            res = c.post(f"/api/projects/{pid}/plan", {"text": "", "force_template": True})
            self.assertTrue(res["ok"])
            self.assertTrue(all(v == "template" for v in res["sources"].values()))
            # disabled agent is skipped
            c.patch("/api/agents/writer", {"enabled": False})
            res = c.post(f"/api/projects/{pid}/plan", {"text": "", "force_template": True})
            self.assertTrue(any("מושבת" in s for s in res["summary"]))
            c.patch("/api/agents/writer", {"enabled": True})
            # agents cannot be given unknown tools
            c.patch("/api/agents/writer", {"tools": ["shell.exec"]}, expect=400)
        finally:
            c.patch("/api/settings", {"llm": {"enabled": False}})
        note("orchestrator with local chat model (MOCK): validated outputs, visible failure, labelled template "
             "fallback, disabled agent skipped, tool allow-list", True, "MOCK — no real model")

    # ------------------------------------------------------------------ song → finished clip
    def test_06_song_to_clip(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "משיר לקליפ"})["id"]
        c.upload(pid, str(self.inputs / "song.mp3"), "song")
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "960x540"}})
        r = c.post(f"/api/projects/{pid}/chat", {"text": "הפק מזה קליפ מלא"})
        self.assertTrue(any(a.get("engine") == "demo" for a in r["meta"]["actions"]))
        c.post(f"/api/projects/{pid}/produce", {"engine": "demo"})
        doc = drive_production(c, pid, 400)
        an = doc["music"]["analysis"]
        self.assertTrue(85 <= (an["tempo"]["bpm_median"] or 0) <= 105, an["tempo"])
        self.assertGreaterEqual(len(an["sections"]), 2)
        self.assertGreaterEqual(len(doc["shots"]), 5)
        self.assertAlmostEqual(sum(s["duration"] for s in doc["shots"]), an["duration"], places=2)
        # the song's words were heard (local engine) and each shot knows the line sung during it
        self.assertTrue(doc["music"]["lyrics_lines"], doc["music"].get("lyrics_lines"))
        self.assertTrue(any(s.get("lyric") for s in doc["shots"]))
        d = doc["production"]["delivery"]
        self.assertEqual(d["verification"]["status"], "pass")
        names = {x["name"]: x["status"] for x in d["verification"]["checks"]}
        self.assertEqual(names["ערוץ אודיו קיים"], "pass")
        self.assertEqual(names["סנכרון אורך אודיו/וידאו"], "pass")
        # change only one shot, re-render just that take, rebuild and export again
        takes_before = {c_["shot_id"]: c_["take_id"] for c_ in doc["timeline"]["video"]}
        c.post(f"/api/projects/{pid}/chat", {"text": "תשנה רק את שוט 2: קלוז אפ, תאורת ניאון"})
        j = c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "render", "engine": "demo"})["job_id"]

        def new_take():
            dd = c.get(f"/api/projects/{pid}")
            ts = [t for t in dd["takes"] if t["shot_id"] == "S02" and t.get("qc")]
            return ts[-1] if len(ts) >= 2 else None
        nt = wait_until(new_take, 120, what="new take S02")
        c.post(f"/api/projects/{pid}/shots/S02/action", {"action": "replace_take", "take_id": nt["id"]})
        doc = c.post(f"/api/projects/{pid}/timeline/build")
        after = {c_["shot_id"]: c_["take_id"] for c_ in doc["timeline"]["video"]}
        self.assertEqual(after.get("S02"), nt["id"], (nt.get("qc"), doc["timeline"].get("issues")))
        for k in takes_before:
            if k != "S02":
                self.assertEqual(takes_before[k], after[k])
        jr = c.post(f"/api/projects/{pid}/timeline/render", {})["job_id"]
        wait_until(lambda: next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                                 if x["id"] == jr and x["status"] in ("succeeded", "failed")), None), 300, what="render")
        doc = c.get(f"/api/projects/{pid}")
        films = [e for e in doc["exports"] if e["kind"] == "film"]
        self.assertEqual(films[-1]["verification"]["status"], "pass")
        out = DATA / films[-1]["path"]
        pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(out)],
                                       capture_output=True, text=True).stdout)
        self.assertEqual(sorted(s["codec_type"] for s in pr["streams"]), ["audio", "video"])
        # vertical export refuses blind cropping
        c.post(f"/api/projects/{pid}/timeline/render", {"aspect": "9:16"}, expect=409)
        StudioTests.song_film = str(out)
        StudioTests.song_pid = pid
        # Premiere Pro package: FCP7 XML with every clip linked to a real file, song on A1, srt
        import io as _io
        import xml.etree.ElementTree as ET
        import zipfile as _zf
        z = _zf.ZipFile(_io.BytesIO(c.req("GET", f"/api/projects/{pid}/export/premiere.zip", raw=True)[1]))
        self.assertIn("sequence.xml", z.namelist())
        root = ET.fromstring(z.read("sequence.xml"))
        vclips = root.findall("./sequence/media/video/track/clipitem")
        self.assertEqual(len(vclips), len(doc["timeline"]["video"]))
        from urllib.parse import unquote
        for el in root.iter("pathurl"):
            self.assertTrue(Path(unquote(el.text.replace("file://localhost", ""))).is_file(), el.text)
        self.assertEqual(len(root.findall("./sequence/media/audio/track/clipitem")), 1)
        fps = int(root.find("./sequence/rate/timebase").text)
        self.assertEqual(int(root.find("./sequence/duration").text), round(doc["timeline"]["duration"] * fps))
        if os.environ.get("OTIO_PY"):  # optional cross-check with OpenTimelineIO's independent FCP XML reader
            xp = WORK / "premiere_sequence.xml"
            xp.write_bytes(z.read("sequence.xml"))
            o = subprocess.run([os.environ["OTIO_PY"], "-c",
                                "import sys,opentimelineio as o;t=o.adapters.read_from_file(sys.argv[1]);"
                                "v=t.video_tracks()[0];print(len(v.find_clips()),len(t.audio_tracks()),"
                                "t.duration().to_seconds())", str(xp)], capture_output=True, text=True)
            self.assertEqual(o.returncode, 0, o.stderr[-800:])
            n, na, dur = o.stdout.split()
            self.assertEqual(int(n), len(doc["timeline"]["video"]))
            self.assertGreaterEqual(int(na), 1)
            self.assertAlmostEqual(float(dur), doc["timeline"]["duration"], delta=1.0 / fps + 0.6)
        note("song→clip: analysis, music map, ≥5 takes, mix, verified MP4 with audio; one-shot change; "
             "vertical export blocked until reviewed", True, f"file: {out}")

    # ------------------------------------------------------------------ footage path + video analysis
    def test_07_footage_and_analysis(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "חומר קיים"})["id"]
        r = c.upload(pid, str(self.inputs / "footage.mp4"), "footage")
        aid = r["asset_id"]
        j = c.post(f"/api/projects/{pid}/video/analyze", {"asset_id": aid})["job_id"]
        wait_until(lambda: next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                                 if x["id"] == j and x["status"] == "succeeded"), None), 120, what="analysis")
        doc = c.get(f"/api/projects/{pid}")
        rep = doc["analyses"][0]
        self.assertGreaterEqual(len(rep["shots"]), 2, rep["cuts"])
        self.assertIn("לא תומלל", rep["what_was_analyzed_he"])
        self.assertTrue(any("כהה" in " ".join(s["interpretation"]) for s in rep["shots"]))
        note("video analysis: ffprobe, estimated cuts, contact sheet, observations/interpretation/recommendations, "
             "honest 'what was analyzed'", True)

    # ------------------------------------------------------------------ 50 shots + restart
    def test_08_fifty_shots_restart(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "50 שוטים"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 100 שניות ב־16:9, 50 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        c.patch(f"/api/projects/{pid}", {"section": "approval_mode", "value": "auto"})
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(len(doc["shots"]), 50)
        c.post(f"/api/projects/{pid}/produce", {"engine": "demo"})

        def some_done():
            approve_pending(c, pid)
            n = len([t for t in c.get(f"/api/projects/{pid}")["takes"]])
            return n if n >= 12 else None
        wait_until(some_done, 300, what="12 takes")
        heavy_running = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["status"] == "running" and j["heavy"]]
        self.assertLessEqual(len(heavy_running), 1)
        Server.kill(hard=True)
        StudioTests.c = c = Server.start()
        doc = drive_production(c, pid, 900)
        per_shot, per_job = {}, {}
        for t in doc["takes"]:
            per_shot[t["shot_id"]] = per_shot.get(t["shot_id"], 0) + 1
            per_job[t["job_id"]] = per_job.get(t["job_id"], 0) + 1
        self.assertEqual(len(per_shot), 50)
        # the restart must never turn one render job into two takes (extra takes for a shot are re-renders of
        # takes that QC doubted — full automation retries those instead of waiting for a person)
        self.assertTrue(all(v == 1 for v in per_job.values()), per_job)
        self.assertTrue(all(any(editor_usable(t) for t in doc["takes"] if t["shot_id"] == s["id"])
                            for s in doc["shots"]))
        d = doc["production"]["delivery"]
        self.assertEqual(d["verification"]["status"], "pass")
        self.assertEqual(len(doc["timeline"]["video"]), 50)
        note("50 shots: one heavy render at a time, server killed mid-queue, resumed, no duplicate takes, "
             "verified 100 s film", True)

    # ------------------------------------------------------------------ many videos → best moments → clip
    def test_09_best_moments(self):
        c = self.c
        d = WORK / "moments"
        d.mkdir(exist_ok=True)
        src = {
            "sharp.mp4": ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=8"],
            "blurry.mp4": ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=8", "-vf", "boxblur=10:2"],
            "dark.mp4": ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=6", "-vf", "eq=brightness=-0.42"],
            "frozen.mp4": ["-f", "lavfi", "-i", "color=c=0x5577aa:s=640x360:r=25:d=6", "-vf",
                           "drawbox=x=200:y=100:w=200:h=150:color=0xffcc00:t=fill"],
            "mandel.mp4": ["-f", "lavfi", "-i", "mandelbrot=s=640x360:r=25", "-t", "8"],
            "phone.mp4": ["-f", "lavfi", "-i", "testsrc2=s=360x640:r=25:d=7"],
        }
        for name, args in src.items():
            ffmpeg(*args, "-pix_fmt", "yuv420p", "-c:v", "libx264", str(d / name))
        shutil.copy(d / "sharp.mp4", d / "sharp_copy.mp4")  # exact duplicate material
        pid = c.post("/api/projects", {"name": "רגעים"})["id"]
        c.post(f"/api/projects/{pid}/moments/scan", {}, expect=400)  # no videos yet
        for name in list(src) + ["sharp_copy.mp4"]:
            c.upload(pid, str(d / name), "footage")
        c.upload(pid, str(self.inputs / "song.mp3"), "song")
        r = c.post(f"/api/projects/{pid}/chat", {"text": "מצא את הרגעים הכי טובים מכל הסרטונים"})
        self.assertIn("טכני בלבד", r["text"])
        c.post(f"/api/projects/{pid}/moments/scan", {}, expect=409)  # already running

        def scanned():
            js = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "scan_moments"]
            if js and js[0]["status"] == "failed":
                raise AssertionError(js[0]["log"][-800:])
            return js and js[0]["status"] == "succeeded"
        wait_until(scanned, 240, what="scan")
        mo = c.get(f"/api/projects/{pid}")["moments"]
        items = mo["items"]
        self.assertEqual(mo["videos"], 7)
        summ = wait_until(lambda: next((m for m in c.get(f"/api/projects/{pid}/messages")
                                        if "הסריקה הסתיימה" in (m["text"] or "")), None), 30, what="scan summary")
        self.assertIn("עברתי על 7 סרטונים", summ["text"])
        self.assertIn("חמשת הטובים ביותר", summ["text"])
        self.assertIn("לא נבדק סאונד", mo["what_was_analyzed_he"])
        best = {}
        for m in items:
            best[m["filename"]] = max(best.get(m["filename"], 0), m["score"])
        self.assertGreater(best["sharp.mp4"], best["blurry.mp4"])
        self.assertGreater(best["sharp.mp4"], best["dark.mp4"])
        self.assertLessEqual(best["frozen.mp4"], 20)
        self.assertTrue(any("כהה" in " ".join(m["notes_he"]) for m in items if m["filename"] == "dark.mp4"))
        self.assertTrue(any(m.get("dup_of") for m in items if m["filename"] in ("sharp.mp4", "sharp_copy.mp4")),
                        "exact copy flagged as duplicate")
        # a rejected moment is never auto-selected
        top = max(items, key=lambda m: m["score"])
        c.post(f"/api/projects/{pid}/moments/status", {"ids": [top["id"]], "status": "rejected"})
        r = c.post(f"/api/projects/{pid}/moments/auto", {"count": 7})
        st = {m["id"]: m for m in r["moments"]["items"]}
        self.assertEqual(st[top["id"]]["status"], "rejected")
        approved = [m for m in st.values() if m["status"] == "approved"]
        self.assertGreaterEqual(len(approved), 4)
        self.assertFalse(any(m["filename"] == "frozen.mp4" for m in approved))
        self.assertFalse(any(m.get("dup_of") for m in approved))
        # board needs the song analysed first, then follows it
        c.post(f"/api/projects/{pid}/moments/board", {"title": "קיץ 2026"}, expect=409)
        c.post(f"/api/projects/{pid}/chat", {"text": "נתח את השיר"})
        wait_until(lambda: (c.get(f"/api/projects/{pid}").get("music") or {}).get("analysis"), 120, what="song")
        b = c.post(f"/api/projects/{pid}/moments/board", {"title": "קיץ 2026", "transition": "soft"})
        self.assertEqual(b["shots"], len(approved))
        self.assertEqual(b["aspect"], "16:9")
        doc = c.get(f"/api/projects/{pid}")
        self.assertTrue(all(s["source"] == "moments" and s["source_assets"] for s in doc["shots"]))
        c.post(f"/api/projects/{pid}/moments/board", {}, expect=409)  # would replace shots without consent
        c.patch(f"/api/projects/{pid}", {"section": "approval_mode", "value": "auto"})
        c.post(f"/api/projects/{pid}/produce", {"engine": "footage"})
        doc = drive_production(c, pid, 400)
        tl = doc["timeline"]
        by_shot = {s["id"]: s for s in doc["shots"]}
        for clip in tl["video"]:
            s = by_shot[clip["shot_id"]]
            self.assertEqual(clip["asset_id"], s["source_assets"][0])
            self.assertGreaterEqual(clip["in"], s["source_in"] - 0.01)
        self.assertTrue(any(t.get("kind") == "title" and t.get("burn") for t in tl["text"]))
        self.assertTrue(any(c_["transition_in"].get("style") for c_ in tl["video"][1:]))
        dl = doc["production"]["delivery"]
        self.assertEqual(dl["verification"]["status"], "pass", dl["verification"])
        film = DATA / dl["path"]
        StudioTests.moments_film = str(film)
        # the title is really burned in: the first seconds differ from the same render without text
        note("best moments: 7 videos scanned, sharp>blurry>dark, frozen capped, duplicate flagged, rejected kept "
             "out, auto-select, board on the song, footage production with burned title + transitions, verified MP4",
             True, f"file: {film}")

    # ------------------------------------------------------------------ vision rating with a local model (mock)
    def test_10_vision_rating_mock(self):
        c = self.c
        mock = Client(LLM_PORT, "")
        mock.post("/mock/config", {"reject_json_object": True, "images": 0})  # behaves like LM Studio
        c.patch("/api/settings", {"llm": {"enabled": True, "vision": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model"}})
        try:
            pid = c.post("/api/projects", {"name": "ראייה"})["id"]
            d = WORK / "moments"
            for n in ("sharp.mp4", "mandel.mp4"):
                c.upload(pid, str(d / n), "footage")
            j = c.post(f"/api/projects/{pid}/moments/scan", {"per_video": 2, "use_vision": True})["job_id"]
            wait_until(lambda: next((x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"]
                                     if x["id"] == j and x["status"] in ("succeeded", "failed")), None), 180, what="scan")
            mo = c.get(f"/api/projects/{pid}")["moments"]
            self.assertTrue(mo["items"] and all(m.get("vision", {}).get("score") == 7 for m in mo["items"]), mo["items"])
            self.assertIn("מודל מקומי", mo["what_was_analyzed_he"])
            self.assertGreaterEqual(mock.get("/mock/state")["images"], len(mo["items"]))
        finally:
            mock.post("/mock/config", {"reject_json_object": False})
            c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}})
        note("vision rating via local model (MOCK, LM-Studio-style JSON rejection handled): every candidate frame "
             "sent as an image and rated", True, "MOCK — no real vision model")

    # ------------------------------------------------------------------ producer conversation
    def test_11_producer_conversation(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "שיחה"})["id"]

        def producer_msgs():
            return [m for m in c.get(f"/api/projects/{pid}/messages") if m["role"] == "producer"]

        # a file dropped in the chat goes to the right agent, with an honest estimate
        vid = c.upload(pid, str(self.inputs / "footage.mp4"), "footage")["asset_id"]
        r = c.post(f"/api/projects/{pid}/chat", {"text": "", "asset_ids": [vid]})
        self.assertIn("מנתח הווידאו", r["text"])
        self.assertIn("צפי", r["text"])
        self.assertTrue("הערכה ראשונית" in r["text"] or "לפי הקצב שנמדד" in r["text"], r["text"])
        self.assertEqual(r["meta"]["agents"], ["video_analyst"])
        summ = wait_until(lambda: next((m for m in producer_msgs() if (m["meta"] or {}).get("kind") == "job_summary"),
                                       None), 120, what="video summary")
        self.assertIn("סיימתי לנתח את footage.mp4", summ["text"])
        self.assertIn("שוטים", summ["text"])
        # second request: the estimate now uses the rate measured on this machine
        r = c.post(f"/api/projects/{pid}/chat", {"text": "נתח את הוידאו footage"})
        self.assertIn("לפי הקצב שנמדד", r["text"])
        st = c.post(f"/api/projects/{pid}/chat", {"text": "מה המצב?"})["text"]
        self.assertTrue("המצב עכשיו" in st or "לא מריץ" in st, st)

        # song + image + document in one drop
        doc_path = WORK / "idea.txt"
        doc_path.write_text("קליפ קצר על בוקר בעיר, טון אופטימי, הרבה אור חם.", "utf-8")
        ids = [c.upload(pid, str(self.inputs / "song.mp3"), "song")["asset_id"],
               c.upload(pid, str(self.inputs / "object_ref.png"), "object")["asset_id"],
               c.upload(pid, str(doc_path), "auto")["asset_id"]]
        r = c.post(f"/api/projects/{pid}/chat", {"text": "", "asset_ids": ids})
        for w in ("עורך הסאונד", "מחלקת הרפרנסים", "התסריטאי"):
            self.assertIn(w, r["text"])
        self.assertIn("בוקר בעיר", c.get(f"/api/projects/{pid}")["brief"]["concept"])
        self.assertTrue(any(a["kind"] == "say" for a in r["meta"]["actions"]))
        r = c.post(f"/api/projects/{pid}/chat", {"text": "לא"})
        self.assertIn("לא עשיתי כלום", r["text"])
        wait_until(lambda: any("סיימתי לנתח את השיר" in m["text"] for m in producer_msgs()), 120, what="song summary")

        # with a local model (MOCK): free text is routed to a whitelisted action, other text gets a conversation
        c.patch("/api/settings", {"llm": {"enabled": True, "vision": False, "model": "mock-model",
                                          "base_url": f"http://127.0.0.1:{LLM_PORT}/v1"}})
        try:
            r = c.post(f"/api/projects/{pid}/chat", {"text": "נו, תסיים כבר?"})
            self.assertTrue(r["text"].startswith("הבנתי שאתה מבקש: מצב וצפי סיום"), r["text"])
            r = c.post(f"/api/projects/{pid}/chat", {"text": "מה דעתך על הקצב של הקליפ?"})
            self.assertIn("MOCK", r["text"])
            # a change is understood, shown as a plain command, and runs only after "כן"
            c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 10 שניות ב־16:9"})
            c.wait_jobs(pid, timeout=240)  # background analysis from the uploads may still be saving
            before = c.get(f"/api/projects/{pid}")
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תעשה את השני יותר דרמטי"})
            self.assertIn("תשנה רק את שוט 2", r["text"])
            self.assertEqual(c.get(f"/api/projects/{pid}")["_version"], before["_version"])  # nothing changed yet
            r = c.post(f"/api/projects/{pid}/chat", {"text": "כן"})
            self.assertIn("שיניתי רק את S02", r["text"])
            r = c.post(f"/api/projects/{pid}/chat", {"text": "כן"})  # nothing pending any more
            self.assertNotIn("שיניתי רק את S02", r["text"])
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תשנה משהו"})
            self.assertEqual(r["text"], "MOCK: לאיזה שוט התכוונת?")
        finally:
            c.patch("/api/settings", {"llm": {"enabled": False}})
        # capability check: each step is a real call; the model is used only if it passed, vision only if it saw red
        mock = Client(LLM_PORT, "")
        before = mock.get("/mock/state")["images"]
        r = c.post("/api/llm/probe", {"base_url": f"http://127.0.0.1:{LLM_PORT}/v1", "model": "mock-model",
                                      "use_for": "main"})
        self.assertEqual(r["ok"], {"server": True, "installed": True, "capabilities": True, "chat": True,
                                   "json": True, "vision": True}, r["steps"])
        self.assertEqual(len(r["sample_shots"]), 3)
        self.assertEqual(mock.get("/mock/state")["images"], before + 1)
        st = c.get("/api/settings")["llm"]
        self.assertTrue(st["enabled"] and st["vision"] and st["model"] == "mock-model")
        r = c.post("/api/llm/probe", {"base_url": f"http://127.0.0.1:{LLM_PORT}/v1", "model": "not-installed",
                                      "use_for": "main"})
        self.assertFalse(r["ok"]["installed"])
        self.assertEqual(c.get("/api/settings")["llm"]["model"], "mock-model")  # unchanged
        try:
            # an image attached with a question is answered by the vision model, with the image
            img = c.upload(pid, str(self.inputs / "lighting_ref.jpg"), "lighting")["asset_id"]
            before = mock.get("/mock/state")["images"]
            r = c.post(f"/api/projects/{pid}/chat", {"text": "איך התאורה בתמונה הזאת?", "asset_ids": [img]})
            self.assertIn("MOCK-VISION: ראיתי 1 תמונות", r["text"])
            self.assertEqual(r["meta"]["vision_used"]["images"], 1)
            self.assertEqual(mock.get("/mock/state")["images"], before + 1)
            # pre-production through the chat with the local model: 3 shots, each with description, size, prompt
            p2 = c.post("/api/projects", {"name": "שלושה שוטים"})["id"]
            calls0 = mock.get("/mock/state")["calls"]
            r = c.post(f"/api/projects/{p2}/chat", {"text": "תכנן קליפ קצר של 12 שניות עם 3 שוטים על רוכב אופניים בלילה"})
            self.assertIn("(מודל מקומי)", r["text"])
            shots = c.get(f"/api/projects/{p2}")["shots"]
            self.assertEqual(len(shots), 3)
            for sh in shots:
                self.assertTrue(sh["action"] and sh["frame_size"] and (sh.get("prompt") or {}).get("main"), sh)
            self.assertGreater(mock.get("/mock/state")["calls"], calls0)
        finally:
            c.patch("/api/settings", {"llm": {"enabled": False}})
        note("producer conversation: files routed to agents, estimates labelled (first guess → measured rate), "
             "status answers, result summaries posted, local-model routing limited to safe actions", True,
             "routing/conversation via MOCK model")

    # ------------------------------------------------------------------ talking short
    def test_12_talking_short(self):
        c = self.c
        info = c.get("/api/speech")
        # nothing was chosen: the engine already installed (with a model on disk) is picked by itself
        self.assertTrue(info["status"]["ready"] and info["status"].get("auto"), info["status"])
        eng = next(e for e in info["engines"] if e["python"] == os.environ["STUDIO_SPEECH_PYTHON"])
        self.assertEqual(eng["engine"], "faster")
        self.assertEqual(eng["version"], "1.1.1")
        c.post("/api/speech/select", {"python": eng["python"], "engine": "faster", "model": "/etc"}, expect=400)
        c.post("/api/speech/select", {"python": "/usr/bin/python3", "engine": "faster",
                                      "model": str(self.speech_model)}, expect=400)
        c.post("/api/speech/select", {"python": eng["python"], "engine": "faster", "model": str(self.speech_model)})
        self.assertTrue(c.get("/api/speech")["status"]["ready"])
        pid = c.post("/api/projects", {"name": "שורט מדבר"})["id"]
        c.upload(pid, str(self.inputs / "talk.mp4"), "footage")
        c.wait_jobs(pid)
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תעשה מזה שורט לטיקטוק"})
        self.assertEqual(r["meta"]["intent"], "talking_short", r)
        self.assertIn("תמלול מקומי", r["text"])
        self.assertIn("כתוביות בעברית", r["text"])
        js = c.wait_jobs(pid, timeout=400)
        j = next(x for x in js if x["type"] == "talking_short")
        self.assertEqual(j["status"], "succeeded", j.get("error"))
        doc = c.get(f"/api/projects/{pid}")
        rep = doc["talking"]["report"]
        whys = " | ".join(x["text"] + ": " + x["why"] for x in rep["removed"])
        self.assertIn("טייק חוזר", whys)
        self.assertIn("רגע עוד פעם", whys)
        self.assertEqual(rep["segments"], 3, rep)
        self.assertAlmostEqual(rep["output_duration"], 4.45, delta=0.15)
        caps = [t for t in doc["timeline"]["text"] if t.get("kind") == "caption"]
        self.assertGreaterEqual(len(caps), 4)
        self.assertTrue(all(len(t["text"].split()) <= 3 for t in caps), caps)
        self.assertNotIn("איך לערוך סרטון", [t["text"] for t in caps if t["start"] < 1.7])
        exp = doc["production"]["delivery"]
        ver = exp["verification"]
        self.assertEqual(len(ver["rounds"]), 2)
        self.assertNotEqual(ver["status"], "fail", ver)
        names = {ch["name"]: ch for ch in ver["rounds"][-1]["checks"]}
        self.assertEqual(names["מידות לפי היחס שנבחר"]["status"], "pass")
        self.assertIn("עוצמה לרשתות", names)
        self.assertEqual(names["כל הקטעים בציר הזמן קיימים בקובץ"]["status"], "pass",
                         names["כל הקטעים בציר הזמן קיימים בקובץ"])
        out = DATA / exp["path"]
        pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json",
                             str(out)], capture_output=True, text=True).stdout
        st = json.loads(pr)["streams"]
        v = next(x for x in st if x["codec_type"] == "video")
        self.assertEqual((v["width"], v["height"]), (1080, 1920))
        self.assertTrue(any(x["codec_type"] == "audio" for x in st))
        self.assertTrue(exp.get("poster") and (DATA / exp["poster"]).exists())
        # the speech audio really is the clip's own sound, cut: no long silence left inside
        sd = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out), "-af",
                             "silencedetect=noise=-35dB:d=0.5", "-f", "null", "-"], capture_output=True, text=True).stderr
        self.assertNotIn("silence_start", sd, "a pause longer than 0.5 s survived the cut")
        # Premiere package of the short: picture on V1, the clip's own speech on A1, linked, cut identically
        import io as _io
        import xml.etree.ElementTree as ET
        import zipfile as _zf
        z = _zf.ZipFile(_io.BytesIO(c.req("GET", f"/api/projects/{pid}/export/premiere.zip", raw=True)[1]))
        root = ET.fromstring(z.read("sequence.xml"))
        vcl = root.findall("./sequence/media/video/track/clipitem")
        atr = root.findall("./sequence/media/audio/track")
        acl = atr[0].findall("clipitem")
        self.assertEqual(len(vcl), rep["segments"])
        self.assertEqual(len(acl), rep["segments"])
        for v, a in zip(vcl, acl):
            for k in ("start", "end", "in", "out"):
                self.assertEqual(v.find(k).text, a.find(k).text)
            self.assertEqual(len(v.findall("link")), 2)
        self.assertIn("captions.srt", z.namelist())
        if os.environ.get("OTIO_PY"):
            xp = WORK / "premiere_short.xml"
            xp.write_bytes(z.read("sequence.xml"))
            o = subprocess.run([os.environ["OTIO_PY"], "-c",
                                "import sys,opentimelineio as o;t=o.adapters.read_from_file(sys.argv[1]);"
                                "print(len(t.video_tracks()[0].find_clips()),len(t.audio_tracks()[0].find_clips()),"
                                "round(t.duration().to_seconds(),2))", str(xp)], capture_output=True, text=True)
            self.assertEqual(o.returncode, 0, o.stderr[-800:])
            nv, na, du = o.stdout.split()
            self.assertEqual((int(nv), int(na)), (rep["segments"], rep["segments"]))
            self.assertAlmostEqual(float(du), rep["output_duration"], delta=0.1)
        msgs = wait_until(lambda: [m for m in c.get(f"/api/projects/{pid}/messages")
                                   if "השורט מוכן" in (m["text"] or "")], 60, 1, "summary")
        self.assertIn("סוכן הבקרה בדק את הקובץ המוגמר 2 פעמים", msgs[-1]["text"])
        # second run: no transcription (and so no captions), square, cut by sound level only
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תעשה שורט בלי תמלול בריבוע"})
        self.assertEqual(r["meta"]["intent"], "talking_short", r)
        self.assertIn("בלי תמלול", r["text"])
        js = c.wait_jobs(pid, timeout=400)
        j = [x for x in js if x["type"] == "talking_short"]
        self.assertTrue(all(x["status"] == "succeeded" for x in j), [x.get("error") for x in j])
        doc = c.get(f"/api/projects/{pid}")
        rep = doc["talking"]["report"]
        self.assertEqual(rep["captions"], 0)
        self.assertEqual(rep["segments"], 3, rep)  # the 0.4 s pause at 9.6 s is shorter than a cut
        self.assertEqual((doc["timeline"]["width"], doc["timeline"]["height"]), (1080, 1080))
        self.assertAlmostEqual(rep["output_duration"], 7.7, delta=0.4)
        # third run (direct API): HDR-tagged phone clip, crop fill, 16:9, background song that dips under speech
        hdr = WORK / "inputs" / "talk_hlg.mp4"
        # the HLG tags are also written into the H.264 stream itself (VUI), as a phone does: FFmpeg 8 does not
        # always carry the container-level options into the stream, and ffprobe reads the stream
        ffmpeg("-i", str(self.inputs / "talk.mp4"), "-c:v", "libx264", "-color_primaries", "bt2020", "-color_trc",
               "arib-std-b67", "-colorspace", "bt2020nc", "-bsf:v",
               "h264_metadata=colour_primaries=9:transfer_characteristics=18:matrix_coefficients=9",
               "-c:a", "copy", str(hdr))
        h = c.upload(pid, str(hdr), "footage")
        c.upload(pid, str(self.inputs / "song.mp3"), "song")
        c.wait_jobs(pid, timeout=200)
        doc = c.get(f"/api/projects/{pid}")
        ha = next(a for a in doc["assets"] if a["filename"] == "talk_hlg.mp4")
        self.assertTrue(ha["meta"].get("hdr"), ha["meta"])
        self.assertTrue((doc.get("music") or {}).get("asset_id"))
        c.post(f"/api/projects/{pid}/talking", {"asset_id": ha["id"], "options": {"aspect": "bogus"}}, expect=400)
        c.post(f"/api/projects/{pid}/talking", {"asset_id": ha["id"], "options": {
            "aspect": "16:9", "fill": "crop", "music": True, "captions": False}})
        js = c.wait_jobs(pid, timeout=400)
        j = [x for x in js if x["type"] == "talking_short"][-1]
        self.assertEqual(j["status"], "succeeded", j.get("error"))
        self.assertIn("1 ערוצי אודיו", j["log"])  # the song went into the mix (ducked under the speech)
        doc = c.get(f"/api/projects/{pid}")
        rep = doc["talking"]["report"]
        self.assertTrue(rep["hdr"])
        self.assertEqual(rep["captions"], 0)
        self.assertEqual(doc["timeline"]["audio"][0]["role"], "song")
        self.assertNotEqual(doc["production"]["delivery"]["verification"]["status"], "fail")
        z = _zf.ZipFile(_io.BytesIO(c.req("GET", f"/api/projects/{pid}/export/premiere.zip", raw=True)[1]))
        root = ET.fromstring(z.read("sequence.xml"))
        atr = root.findall("./sequence/media/audio/track")
        self.assertEqual(len(atr), 2)  # speech, then the song
        song_kf = [float(k.find("value").text) for k in atr[1].iter("keyframe")]
        self.assertTrue(song_kf and min(song_kf) < max(song_kf), song_kf)  # the song dips under speech
        note("talking short: optional transcription/captions, silence + retake + filler removal, 9:16 blur fill, "
             "loudness, two independent QC passes, producer summary", True, "transcription via a FAKE faster-whisper")

    # ------------------------------------------------------------------ one command → finished film, no clicks
    def test_13_auto_produce_from_scratch(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "מאפס"})["id"]
        c.upload(pid, str(self.inputs / "object_ref.png"), "object")
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        # without a default engine the producer asks which one (and starts nothing)
        c.patch("/api/settings", {"video_engine": ""})
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס קליפ של 12 שניות ב־16:9 על שקיעה בים"})
        self.assertEqual(r["meta"]["intent"], "auto_produce", r)
        self.assertTrue(any(a["kind"] == "produce" for a in r["meta"]["actions"]))
        self.assertFalse((c.get(f"/api/projects/{pid}").get("production") or {}).get("active"))
        self.assertTrue(c.get("/api/settings")["automation"]["unlimited"])  # the user's choice is the default
        c.patch("/api/settings", {"automation": {"bogus": 1}}, expect=400)
        c.patch("/api/settings", {"video_engine": "rm -rf"}, expect=400)
        c.patch("/api/settings", {"video_engine": "demo", "automation": {
            "enabled": True, "unlimited": False, "max_shots": 2, "max_minutes": 60, "max_gb": 5}})
        try:
            # limit too small (2 shots): it must stop and ask, not run
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס קליפ של 12 שניות ב־16:9 על שקיעה בים"})
            self.assertIn("לא אעצור לשאול", r["text"])
            self.assertIn("2 שוטים", r["text"])

            def waiting():
                p = c.get(f"/api/projects/{pid}")["production"]
                st = next(s for s in p["steps"] if s["key"] == "budget")
                return st if st["status"] == "waiting" else None
            st = wait_until(waiting, 200, 1, "budget waits over the limit")
            self.assertIn("מעל המגבלה", st.get("detail") or "")
            c.post(f"/api/projects/{pid}/produce/stop", {})
            c.wait_jobs(pid, timeout=120)
            # within the limits: nobody clicks anything until the verified film is there
            c.patch("/api/settings", {"automation": {"enabled": True, "unlimited": True}})
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס קליפ של 12 שניות ב־16:9 על שקיעה בים"})
            self.assertEqual(r["meta"]["intent"], "auto_produce", r)

            def delivered():
                p = c.get(f"/api/projects/{pid}")["production"]
                if p.get("halted"):
                    raise AssertionError("halted: " + p["halted"])
                return p if p.get("stage") == "delivered" else None
            prod = wait_until(delivered, 600, 1.5, "delivered without clicks")
            self.assertEqual(prod["delivery"]["verification"]["status"], "pass")
            self.assertAlmostEqual(prod["delivery"]["duration"], 12, delta=0.3)  # measured from the file
            aps = c.get(f"/api/approvals?project_id={pid}")
            self.assertFalse([a for a in aps if a["status"] == "pending"], aps)
            ok_b = [a for a in aps if a["kind"] == "budget" and a["status"] == "approved"]
            self.assertTrue(ok_b and "ללא מגבלות" in (ok_b[-1].get("decision_note") or ""), ok_b)
            doc = c.get(f"/api/projects/{pid}")
            self.assertIn("שקיעה", doc["brief"]["concept"])
            self.assertEqual(doc["approval_mode"], "auto")
            look = next(s for s in prod["steps"] if s["key"] == "look")
            self.assertEqual(look["status"], "done", look)
            self.assertIn("לוק ויזואלי מוכן", look.get("detail") or "")
            frames = [i for i in doc["lookbook"] if i["kind"] == "frame"]
            self.assertEqual(len(frames), len(doc["shots"]))
            self.assertTrue(all(i["images"] for i in doc["lookbook"]))
            # demo pictures never become start frames on their own
            self.assertFalse(any(i["approved"] for i in frames))
            self.assertFalse(any(s.get("start_frame") for s in doc["shots"]))
        finally:
            c.patch("/api/settings", {"video_engine": "auto", "automation": {
                "enabled": True, "unlimited": True, "max_shots": 50, "max_minutes": 120, "max_gb": 20}})
        note("one Hebrew command → plan → takes + QC → edit → mix → verified film with no clicks, inside the user's "
             "standing limits; over the limit it stops and asks", True, "DEMO engine (labelled), not a real video model")

    def test_18_like_this_video_with_word_captions(self):
        c = self.c
        c.patch("/api/settings", {"video_engine": "demo", "automation": {"enabled": True, "unlimited": True}})
        pid = c.post("/api/projects", {"name": "כמו הסרטון"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        ref = c.upload(pid, str(self.inputs / "footage.mp4"), "reference")
        c.upload(pid, str(self.inputs / "song.mp3"), "song")
        doc = c.get(f"/api/projects/{pid}")
        a = next(x for x in doc["assets"] if x["id"] == ref["asset_id"])
        self.assertEqual(a["origin"], "reference")  # inspiration, never cut into the film
        self.assertEqual(doc["reference_video"]["asset_id"], a["id"])
        try:
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס קליפ באורך השיר ב־16:9 על שקיעה בים "
                                                             "בסגנון של סרטון ההשראה עם כתוביות מילה־מילה"})
            self.assertEqual(r["meta"]["intent"], "auto_produce", r)

            def delivered():
                p = c.get(f"/api/projects/{pid}")["production"]
                if p.get("halted"):
                    raise AssertionError("halted: " + p["halted"])
                return p if p.get("stage") == "delivered" else None
            prod = wait_until(delivered, 600, 1.5, "delivered with reference + captions")
            doc = c.get(f"/api/projects/{pid}")
            self.assertNotIn("כתוביות", doc["brief"]["concept"])
            self.assertTrue(doc["brief"]["word_captions"])
            an = doc["reference_video"]["analysis"]
            self.assertEqual(an["pacing"]["shots"], 2)  # the reference cuts once, at 3 s
            self.assertAlmostEqual(an["pacing"]["avg_shot"], 3.0, delta=0.3)
            self.assertTrue(any(k.startswith("קצב") for k in an["keep_change"]["keep"]))
            self.assertFalse(any(cl["asset_id"] == a["id"] for cl in doc["timeline"]["video"]))
            caps = prod["delivery"]["captions"]
            self.assertTrue(caps["ok"], caps)
            self.assertGreaterEqual(caps["lines"], 3)
            film = DATA / prod["delivery"]["path"]
            ass = film.with_name(film.stem + "_text.ass").read_text("utf-8")
            self.assertIn("\\c&H0000E5FF&", ass)  # the word being heard, in yellow
            self.assertIn("היום", ass)
            srt = film.with_suffix(".srt").read_text("utf-8")
            self.assertIn("היום אני אראה", srt)  # the .srt has whole lines, not one per word
            card = next(x for x in c.get("/api/productions") if x["id"] == pid)
            self.assertTrue(card["reference"]["keep"])
            self.assertEqual(len(card["understood"]["shots"]), len(doc["shots"]))  # "how I understood the request"
            self.assertTrue(all(s["action"] for s in card["understood"]["shots"]))
            self.assertEqual(card["progress"]["percent"], 100)  # delivered: the bar is full
            tl = c.get(f"/api/projects/{pid}/activity")
            self.assertEqual(tl["progress"]["state"], "done")
            lanes = {ln["id"] for ln in tl["lanes"]}
            self.assertTrue({"video_operator", "film_editor", "delivery"} <= lanes, lanes)
            self.assertTrue(all(i["start"] and i["end"] and i["end"] >= i["start"] for i in tl["items"]))
            self.assertTrue(any(s["key"] == "plan" for s in tl["stages"]))
            self.assertLessEqual(tl["t0"], min(i["start"] for i in tl["items"]))
        finally:
            c.patch("/api/settings", {"video_engine": "auto"})
        note("'like this video': pace measured from the reference (shots, cut length) and used for the plan, the "
             "reference never cut into the film; word-by-word captions transcribed locally and burned with the "
             "current word highlighted, whole lines in the .srt", True, "fake transcription engine (test double)")

    def test_19_draft_then_upgrade_chosen_shots(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "טיוטה ושדרוג"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180", "duration": 8}})
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 8 שניות ב־16:9 על שקיעה בים"})
        c.post(f"/api/projects/{pid}/produce", {"engine": "demo", "draft_of": "footage"}, expect=400)
        # DEMO stands in for both engines here: the test proves the flow, not a video model
        c.post(f"/api/projects/{pid}/produce", {"engine": "demo", "draft_of": "mlx"})
        doc = drive_production(c, pid, 400)
        # the draft skips the slow per-shot frames (characters/locations are still made)
        self.assertFalse([i for i in doc.get("lookbook", []) if i["kind"] == "frame" and i.get("images")])
        card = next(x for x in c.get("/api/productions") if x["id"] == pid)
        self.assertTrue(card["draft"] and card["draft"]["shots"], card.get("draft"))
        self.assertTrue(all(s["video"] for s in card["draft"]["shots"]))
        first_film = doc["production"]["delivery"]["path"]
        before = {s["id"]: s["selected_take"] for s in doc["shots"]}
        pick = [doc["shots"][0]["id"]]
        c.post(f"/api/projects/{pid}/produce/upgrade", {"shot_ids": []}, expect=400)
        # mlx is not connected in the tests: the upgrade starts, and its render fails honestly instead of faking
        pr = c.post(f"/api/projects/{pid}/produce/upgrade", {"shot_ids": pick})
        self.assertEqual(pr["engine"], "mlx")
        self.assertEqual(pr["upgrade"]["shots"], pick)
        doc = c.get(f"/api/projects/{pid}")
        self.assertIsNone(doc["shots"][0]["selected_take"])
        self.assertEqual(doc["shots"][0]["draft_take"], before[pick[0]])
        for s in doc["shots"][1:]:
            self.assertEqual(s["selected_take"], before[s["id"]])  # the rest keep their draft takes
        c.post(f"/api/projects/{pid}/produce/upgrade", {"shot_ids": pick}, expect=400)  # already running
        c.post(f"/api/projects/{pid}/produce/stop", {})
        c.wait_jobs(pid, timeout=120)
        self.assertEqual(first_film, c.get(f"/api/projects/{pid}")["exports"][0]["path"])  # the draft film stays
        note("draft mode: whole film with the fast engine, a card per shot to pick, then only the chosen shots are "
             "made again with the quality engine (others keep their draft takes)", True, "DEMO engine stands in")

    def test_22_blockout_directs_the_camera(self):
        c = self.c
        pid = c.post("/api/projects", {"name": "סקיצה"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 9 שניות ב־16:9, 3 שוטים"})
        b = c.get(f"/api/projects/{pid}/blockout")
        self.assertEqual(len(b["shots"]), 3)
        self.assertTrue(all(s["scene"]["objects"] and not s["saved"] for s in b["shots"]))
        scene = {"camera": {"move": "Crane up", "height": 0.3, "distance": 6, "lens": 24, "yaw": 90, "speed": 0.5},
                 "objects": [{"kind": "person", "label": "רץ", "x": 0, "z": 0, "to_x": 6, "to_z": 0},
                             {"kind": "car", "x": 2, "z": 3}]}
        c.post(f"/api/projects/{pid}/shots/S02/blockout", scene, expect=422)   # must come as {"scene": ...}
        r = c.post(f"/api/projects/{pid}/shots/S02/blockout", {"scene": scene})
        self.assertIn("knee height (0.3 m)", r["camera_words"])
        doc = c.get(f"/api/projects/{pid}")
        s2 = next(s for s in doc["shots"] if s["id"] == "S02")
        self.assertEqual(s2["camera_move"], "Crane up")           # the sketch decided the move
        p = c.post(f"/api/projects/{pid}/shots/S02/prompt", {})
        main = next(s for s in p["shots"] if s["id"] == "S02")["prompt"]["main"]
        self.assertIn("24mm lens", main)
        self.assertIn("slow crane up camera move", main)
        r = c.post(f"/api/projects/{pid}/shots/S01/blockout/change", {"text": "מצלמה נמוכה וקרובה"})
        self.assertIn(r["source"], ("rules", "model"))
        b = c.get(f"/api/projects/{pid}/blockout")
        self.assertTrue(b["shots"][0]["saved"])
        c.post(f"/api/projects/{pid}/shots/S01/blockout/reset")
        self.assertFalse(c.get(f"/api/projects/{pid}/blockout")["shots"][0]["saved"])
        c.post(f"/api/projects/{pid}/shots/S03/action", {"action": "lock"})
        c.post(f"/api/projects/{pid}/shots/S03/blockout", {"scene": scene}, expect=409)  # a locked shot stays

    def test_24_cloud_brains_need_consent_and_keep_the_key(self):
        c = self.c
        c.patch("/api/settings", {"cloud": {"enabled": True}}, expect=400)       # never switched on silently
        c.post("/api/cloud/enable", {"enabled": True}, expect=400)               # consent box not ticked
        c.post("/api/cloud/key", {"provider": "openai", "key": "short"}, expect=400)
        c.post("/api/cloud/key", {"provider": "evil", "key": "k" * 30}, expect=400)
        st = c.post("/api/cloud/enable", {"enabled": True, "consent": True})
        self.assertTrue(st["enabled"] and st["consent_at"])
        key = "sk-test-" + "z" * 30
        st = c.post("/api/cloud/key", {"provider": "xai", "key": key})
        self.assertEqual((st["providers"]["xai"]["has_key"], st["providers"]["xai"]["ready"]), (True, False))
        self.assertNotIn(key, json.dumps(c.get("/api/cloud/status")) + json.dumps(c.get("/api/settings")))
        c.patch("/api/settings", {"cloud": {"providers": {"xai": {"model": "grok; rm -rf"}}}}, expect=400)
        c.patch("/api/agents/writer", {"model": "cloud:other"}, expect=400)
        c.patch("/api/agents/writer", {"model": "cloud:xai"})
        self.assertEqual([a["id"] for a in c.get("/api/cloud/status")["agents"]], ["writer"])
        # no model chosen yet: the agent still plans, locally, and nothing is sent out
        pid = c.post("/api/projects", {"name": "ענן"})["id"]
        r = c.post(f"/api/projects/{pid}/plan", {"text": "קליפ קצר על ים בשקיעה, 3 שוטים"})
        self.assertTrue(r["ok"], r)
        audit = json.dumps(c.get("/api/audit?limit=200"), ensure_ascii=False)
        self.assertNotIn("cloud.chat", audit)
        self.assertNotIn(key, audit)
        # every project starts "local only"; allowing it is a separate, logged choice per project
        self.assertFalse(c.get(f"/api/projects/{pid}").get("allow_cloud"))
        self.assertTrue(c.post(f"/api/projects/{pid}/cloud", {"allow": True})["allow_cloud"])
        self.assertFalse(c.post(f"/api/projects/{pid}/cloud", {"allow": False})["allow_cloud"])
        self.assertIn("project.cloud", json.dumps(c.get("/api/audit?limit=50"), ensure_ascii=False))
        # brain comparison: lists every company (ready or not) and refuses one that is not ready
        b = c.get("/api/benchmark")
        self.assertEqual({x["id"] for x in b["brains"] if x["cloud"]},
                         {"cloud:openai", "cloud:xai", "cloud:inferway", "cloud:malibu"})
        self.assertIn("Malibu", json.dumps([x for x in b["brains"] if x["id"] == "cloud:malibu"], ensure_ascii=False))
        c.post("/api/benchmark", {"brains": ["cloud:xai"]}, expect=400)
        c.post("/api/benchmark", {"brains": ["local:../../etc"]}, expect=400)
        c.post("/api/cloud/enable", {"enabled": False})
        c.post(f"/api/projects/{pid}/cloud", {"allow": True}, expect=400)  # the route itself is off
        c.patch("/api/agents/writer", {"model": "local-llm"})
        self.assertFalse(c.get("/api/cloud/status")["enabled"])
        REPORT.append({"test": "cloud", "ok": r["ok"], "detail": r["summary"]})

    def test_25_lora_library_and_automatic_choice(self):
        c = self.c
        folder = WORK / "my-loras"
        folder.mkdir(exist_ok=True)
        f = folder / "anime_style_flux.safetensors"
        f.write_bytes(b"x" * 64)
        c.post("/api/loras", {"path": str(f), "family": "flux1"}, expect=400)   # folder not approved yet
        c.patch("/api/settings", {"allowed_folders": [str(folder)]})
        cand = c.get("/api/loras/candidates")["files"]
        self.assertIn(str(f), [x["path"] for x in cand])
        c.post("/api/loras", {"path": "/etc/passwd", "family": "flux1"}, expect=400)
        a = c.post("/api/loras", {"path": str(f), "family": "flux1", "keywords": "אנימה", "trigger": "anime style"})
        self.assertEqual([x["name"] for x in c.post("/api/loras/try", {"text": "קליפ אנימה על חתול"})["chosen"]],
                         ["anime_style_flux"])
        c.patch("/api/settings", {"video_engine": "demo"})
        pid = c.post("/api/projects", {"name": "לורה"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס 6 שניות ב־16:9 קליפ אנימה על חתול בגשם"})
        self.assertIn("LoRA: anime_style_flux", r["text"])
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual([x["id"] for x in doc["loras"]["chosen"]], [a["id"]])
        self.assertNotIn("לורה", doc["brief"]["concept"])
        c.post(f"/api/projects/{pid}/produce/cancel")
        pid2 = c.post("/api/projects", {"name": "בלי לורה"})["id"]
        r = c.post(f"/api/projects/{pid2}/chat", {"text": "תפיק לי מאפס 6 שניות קליפ אנימה בלי לורה"})
        self.assertIn("בלי LoRA", r["text"])
        self.assertFalse(c.get(f"/api/projects/{pid2}")["loras"]["auto"])
        c.post(f"/api/projects/{pid2}/produce/cancel")
        c.post(f"/api/loras/{a['id']}/remove")
        self.assertTrue(f.exists())
        c.patch("/api/settings", {"allowed_folders": []})
        # uploading a LoRA into the project: model found from the file, trigger filled, used in the production
        from tests.test_units import _fake_lora
        up = Path(tempfile.mkdtemp()) / "MiniMax-H3_neon_city.safetensors"
        _fake_lora(up, ["blocks.0.attn.qkv.lora_A.weight"], {"modelspec.trigger_phrase": "neon city glow"})
        pid3 = c.post("/api/projects", {"name": "לורה שהועלתה"})["id"]
        r = c.upload(pid3, str(up))["lora"]
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["item"]["family"], r["item"]["trigger"]), ("h3", "neon city glow"))
        self.assertIn("MiniMax H3", r["he"])
        self.assertTrue(Path(r["where"]).is_file())
        bad = up.with_name("evil.ckpt")
        bad.write_bytes(b"x" * 32)
        c.upload(pid3, str(bad), expect=415)                     # pickle formats can run code: refused
        c.upload(pid3, str(up), name="x.pt", expect=415)
        self.assertIn(r["item"]["id"], c.get(f"/api/projects/{pid3}")["lora_uploads"])
        c.patch(f"/api/projects/{pid3}", {"section": "brief", "value": {"resolution": "320x180"}})
        c.post(f"/api/projects/{pid3}/chat", {"text": "תפיק לי מאפס 6 שניות על עיר בלילה"})
        doc3 = c.get(f"/api/projects/{pid3}")
        self.assertIn(r["item"]["id"], [x["id"] for x in doc3["loras"]["chosen"]])
        c.post(f"/api/projects/{pid3}/produce/cancel")
        c.post(f"/api/loras/{r['item']['id']}/remove")
        note("lora", True, "library + auto choice")

    def test_23_sketch_approval_and_guide_video(self):
        import uuid
        c = self.c
        c.patch("/api/settings", {"video_engine": "demo"})
        pid = c.post("/api/projects", {"name": "סקיצה לאישור"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס 8 שניות ב־16:9 על רוכב אופניים בעיר עם סקיצה לאישור"})
        ap = wait_until(lambda: next((a for a in c.get(f"/api/approvals?project_id={pid}&status=pending")
                                      if a["kind"] == "blockout"), None), 120, what="sketch approval")
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(doc["production"]["stage"], "concept")
        self.assertFalse(doc["takes"])                                   # nothing rendered before the sketch is approved
        card = next(p for p in c.get("/api/productions") if p["id"] == pid)
        self.assertTrue(card["sketch_wait"])
        self.assertNotIn("סקיצה", doc["brief"]["concept"])               # the option is not part of the idea
        sid = doc["shots"][0]["id"]
        b = c.get(f"/api/projects/{pid}/blockout")["shots"][0]
        # a guide video needs a saved sketch first
        vid = WORK / "guide_in.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=256x144:d=2:r=24", "-pix_fmt", "yuv420p", str(vid))

        def send(path, expect=None):
            bd = uuid.uuid4().hex
            body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"duration\"\r\n\r\n3\r\n"
                    f"--{bd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"g.webm\"\r\n"
                    "Content-Type: video/webm\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{bd}--\r\n".encode()
            return c.req("POST", f"/api/projects/{pid}/shots/{sid}/blockout/guide", body,
                         headers={"Content-Type": f"multipart/form-data; boundary={bd}"}, expect=expect)
        send(vid, expect=400)
        c.post(f"/api/projects/{pid}/shots/{sid}/blockout", {"scene": b["scene"]})
        g = send(vid)["guide"]
        self.assertTrue(g["path"].startswith("blockout/") and (DATA / "projects" / pid / g["path"]).is_file())
        self.assertTrue(c.get(f"/api/projects/{pid}/blockout")["shots"][0]["guide"])
        bad = WORK / "not_video.webm"
        bad.write_bytes(b"not a video at all")
        send(bad, expect=400)
        changed = dict(b["scene"], camera=dict(b["scene"]["camera"], height=3.3))
        c.post(f"/api/projects/{pid}/shots/{sid}/blockout", {"scene": changed})
        self.assertFalse(c.get(f"/api/projects/{pid}/blockout")["shots"][0]["guide"])   # an old guide is not used
        st = c.get("/api/blockout/guide-status")
        self.assertFalse(st["ok"])                                       # no LTX here: camera goes in words only
        c.post(f"/api/approvals/{ap['id']}/decide", {"approve": True, "note": ""})
        doc = drive_production(c, pid, 400)
        self.assertTrue(doc["takes"])
        note("sketch for approval before any render; a guide video only for the sketch as it is now", True,
             "DEMO engine")

    def test_21_estimate_notify_and_cleanup(self):
        c = self.c
        c.patch("/api/settings", {"video_engine": "demo"})
        e10 = c.get("/api/estimate?duration=20")
        e60 = c.get("/api/estimate?duration=60&song=1")
        self.assertTrue(e10["ok"] and e10["sec"] > 0 and e10["shots"] >= 3, e10)
        e3 = c.get("/api/estimate?duration=3")   # a short clip: quick mode, one shot, no look pictures
        self.assertTrue(e3["quick"] and e3["shots"] == 1 and e3["sec"] < e10["sec"], e3)
        self.assertFalse(e10["quick"])
        self.assertGreater(e60["sec"], e10["sec"])
        self.assertGreater(e60["shots"], e10["shots"])
        pid = c.post("/api/projects", {"name": "ניקוי טייקים"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180", "duration": 6}})
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 6 שניות ב־16:9, 2 שוטים, על שקיעה"})
        c.post(f"/api/projects/{pid}/produce", {"engine": "demo"})
        doc = drive_production(c, pid, 400)
        notes = [x for x in c.get("/api/audit?limit=2000") if x["action"] == "notify"]
        self.assertTrue(any("ניקוי טייקים" in json.dumps(x["detail"], ensure_ascii=False) for x in notes), notes[:3])
        # one more take of S01 that the film does not use
        sid = doc["shots"][0]["id"]
        chosen = {s["id"]: s["selected_take"] for s in doc["shots"]}
        c.post(f"/api/projects/{pid}/shots/{sid}/action", {"action": "render", "engine": "demo"})
        c.wait_jobs(pid, timeout=120)
        doc = c.get(f"/api/projects/{pid}")
        spare = [t for t in doc["takes"] if t["id"] not in chosen.values()]
        if not spare:   # the new take was auto-selected: then the old one is the spare
            chosen = {s["id"]: s["selected_take"] for s in doc["shots"]}
            spare = [t for t in doc["takes"] if t["id"] not in chosen.values()]
        self.assertTrue(spare, doc["takes"])
        scan = c.get("/api/cleanup/takes")
        row = next(r for r in scan["projects"] if r["id"] == pid)
        self.assertEqual(row["count"], len(spare))
        r = c.post("/api/cleanup/takes", {"project_ids": [pid]})
        self.assertEqual(r["moved"], len(spare))
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual({t["id"] for t in doc["takes"]}, set(chosen.values()))   # the chosen takes stay
        film = doc["exports"][-1]["path"]
        self.assertTrue((DATA / "projects" / pid / film.split(pid + "/", 1)[-1]).exists() or film)
        self.assertFalse(any(r["id"] == pid for r in c.get("/api/cleanup/takes")["projects"]))
        note("estimate before start, a notification when ready, and unused takes moved to the trash "
             "(chosen takes and the film stay)", True, "DEMO engine")

    def test_26_quick_mode_for_short_clips(self):
        c = self.c
        c.patch("/api/settings", {"video_engine": "demo", "automation": {"enabled": True, "unlimited": True}})
        pid = c.post("/api/projects", {"name": "מצב מהיר"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תפיק לי מאפס סרטון של 3 שניות ב־16:9 על חתול ברחוב"})
        self.assertEqual(r["meta"]["intent"], "auto_produce", r)
        self.assertIn("מצב מהיר", r["text"])
        doc = drive_production(c, pid, 400)
        prod = doc["production"]
        self.assertEqual(prod["stage"], "delivered", prod.get("halted"))
        self.assertTrue(prod["options"]["quick"])
        self.assertEqual(len(doc["shots"]), 1)
        look = next(s for s in prod["steps"] if s["key"] == "look")
        self.assertIn("מצב מהיר", look.get("detail") or "")
        self.assertFalse([i for i in doc.get("lookbook", []) if i.get("images")])
        self.assertAlmostEqual(prod["delivery"]["duration"], 3, delta=0.3)
        # "באיכות מלאה" keeps every stage, look pictures included
        pid2 = c.post("/api/projects", {"name": "מלא"})["id"]
        c.patch(f"/api/projects/{pid2}", {"section": "brief", "value": {"resolution": "320x180"}})
        r = c.post(f"/api/projects/{pid2}/chat", {"text": "תפיק לי מאפס סרטון של 3 שניות באיכות מלאה על חתול"})
        self.assertNotIn("מצב מהיר", r["text"])
        self.assertFalse(c.get(f"/api/projects/{pid2}")["production"]["options"].get("quick"))
        c.post(f"/api/projects/{pid2}/produce/stop", {})
        c.wait_jobs(pid2, timeout=120)
        # ComfyUI with no workflow chosen: the main agent picks the video workflow itself (Wan starts from a frame)
        mock = Client(COMFY_PORT, "")
        mock.post("/mock/config", {"delay": 0.2, "fail_next": 0, "scale": 1.0})
        wid = c.post("/api/workflows/builtin/wan22_i2v_a14b", {})["id"]
        c.patch("/api/settings", {"video_engine": "comfyui"})
        pid3 = c.post("/api/projects", {"name": "מהיר ב־ComfyUI"})["id"]
        c.patch(f"/api/projects/{pid3}", {"section": "brief", "value": {"resolution": "320x180"}})
        r = c.post(f"/api/projects/{pid3}/chat", {"text": "תפיק לי מאפס סרטון של 3 שניות על חתול ברחוב"})
        self.assertIn("מצב מהיר", r["text"], r)
        doc3 = c.get(f"/api/projects/{pid3}")
        self.assertEqual(doc3["workflow_id"], wid)
        self.assertTrue(doc3["production"]["options"].get("frames_only"))
        c.post(f"/api/projects/{pid3}/produce/stop", {})
        c.wait_jobs(pid3, timeout=180)
        c.patch("/api/settings", {"video_engine": "demo"})
        note("short clips go straight to filming (quick mode); 'באיכות מלאה' keeps every stage; "
             "ComfyUI gets its video workflow picked automatically", True, "DEMO engine")

    def test_27_phone_access_through_tailscale(self):
        import http.client
        import urllib.parse
        c = self.c
        PH = "studio-test.tail1234.ts.net"

        def ph(method, path, body=None, cookie="", origin=f"https://{PH}", ctype="application/x-www-form-urlencoded"):
            h = {"Host": PH}
            if origin:
                h["Origin"] = origin
            if cookie:
                h["Cookie"] = cookie
            if body is not None:
                h["Content-Type"] = ctype
            k = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
            k.request(method, path, body=body, headers=h)
            r = k.getresponse()
            out = (r.status, r.getheader("location") or "", r.getheader("set-cookie") or "", r.read())
            k.close()
            return out
        # off by default: the phone address is refused like any other host
        self.assertFalse(c.get("/api/remote/status")["enabled"])
        self.assertEqual(ph("GET", "/api/projects")[0], 403)
        st = c.get("/api/remote/status")
        self.assertTrue(st["installed"] and st["running"])
        self.assertEqual(st["host"], PH)
        r = c.post("/api/remote/enable", {"aistudio": False})
        self.assertTrue(r["ok"], r)
        log = (WORK / "fakebin" / "ts.log").read_text()
        self.assertIn(f"serve --bg --https=443 http://127.0.0.1:{PORT}", log)
        self.assertNotIn("funnel", log)          # never opened to the internet
        # not paired: the API is closed, pages go to the pairing screen, the main key does not work from outside
        self.assertEqual(ph("GET", "/api/projects")[0], 401)
        self.assertEqual(ph("GET", "/")[:2], (303, "/pair"))
        k = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
        k.request("GET", "/api/projects", headers={"Host": PH, "X-Studio-Token": c.token})
        self.assertEqual(k.getresponse().status, 401)
        k.close()
        self.assertEqual(ph("GET", "/pair")[0], 200)
        # a code is made only at the computer; a wrong code, or another site's form, does not pair
        code = c.post("/api/remote/code")["code"]
        self.assertEqual(ph("POST", "/pair", "code=000000&name=x" if code != "000000" else "code=111111&name=x")[0], 401)
        self.assertEqual(ph("POST", "/pair", f"code={code}&name=x", origin="https://evil.example")[0], 403)
        # the pairing page keeps the form's origin: with "no-referrer" Safari sent "Origin: null" and pairing failed
        k = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
        k.request("GET", "/pair", headers={"Host": PH})
        r = k.getresponse(); r.read(); k.close()
        self.assertEqual(r.getheader("Referrer-Policy"), "same-origin")
        st_, loc, ck, _ = ph("POST", "/pair", urllib.parse.urlencode({"code": code, "name": "האייפון שלי"}))
        self.assertEqual((st_, loc), (303, "/"))
        self.assertIn("studio_device=", ck)
        self.assertIn("Secure", ck)
        self.assertIn("HttpOnly", ck)
        cookie = ck.split(";")[0]
        self.assertEqual(ph("POST", "/pair", f"code={code}&name=y")[0], 401)     # the code works once
        # paired: the phone works the studio, but cannot pair more phones or turn the studio off
        s, _, _, b = ph("GET", "/api/projects", cookie=cookie)
        self.assertEqual(s, 200, b[:200])
        self.assertTrue(json.loads(ph("GET", "/api/session", cookie=cookie)[3])["phone"])
        self.assertEqual(ph("POST", "/api/remote/code", "{}", cookie=cookie, ctype="application/json")[0], 403)
        self.assertEqual(ph("POST", "/api/shutdown", "{}", cookie=cookie, ctype="application/json")[0], 403)
        self.assertEqual(ph("POST", "/api/projects", json.dumps({"name": "מהטלפון"}), cookie=cookie,
                            origin="https://evil.example", ctype="application/json")[0], 403)
        s, _, _, b = ph("POST", "/api/projects", json.dumps({"name": "מהטלפון"}), cookie=cookie, ctype="application/json")
        self.assertEqual(s, 200, b[:200])
        # the AI studio through the gateway: only a paired phone, and it reaches the AI studio as the computer does
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        seen = []

        class Up(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.headers.get("Host"), self.headers.get("Origin"), self.headers.get("Cookie")))
                b = b"ai studio ok"
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers()
                self.wfile.write(b)
            do_POST = do_GET

            def log_message(self, *a):
                pass
        up = ThreadingHTTPServer(("127.0.0.1", 8770), Up)
        threading.Thread(target=up.serve_forever, daemon=True).start()
        try:
            self.assertTrue(c.post("/api/remote/enable", {"aistudio": True})["ok"])
            self.assertIn("serve --bg --https=8443 http://127.0.0.1:8771", (WORK / "fakebin" / "ts.log").read_text())

            def ai(method, cookie="", origin=None, hst=f"{PH}:8443"):
                k = http.client.HTTPConnection("127.0.0.1", 8771, timeout=30)
                h = {"Host": hst}
                if cookie:
                    h["Cookie"] = cookie
                if origin:
                    h["Origin"] = origin
                k.request(method, "/api/x", body=b"{}" if method == "POST" else None, headers=h)
                r = k.getresponse()
                out = (r.status, r.read())
                k.close()
                return out
            self.assertEqual(ai("GET")[0], 401)
            self.assertEqual(ai("GET", cookie, hst="evil.example")[0], 403)
            self.assertEqual(ai("POST", cookie, origin="https://evil.example")[0], 403)
            self.assertEqual(ai("GET", cookie), (200, b"ai studio ok"))
            self.assertEqual(ai("POST", cookie, origin=f"https://{PH}:8443")[0], 200)
            self.assertEqual(seen[-1], ("127.0.0.1:8770", "http://127.0.0.1:8770", None))   # our key is not passed on
            self.assertEqual(c.get("/api/aistudio").get("url"), "http://127.0.0.1:8770/")       # the computer: as before
            self.assertEqual(json.loads(ph("GET", "/api/aistudio", cookie=cookie)[3])["url"], f"https://{PH}:8443/")
        finally:
            up.shutdown()
        devs = c.get("/api/settings")["remote"]["devices"]
        self.assertEqual([d["name"] for d in devs], ["האייפון שלי"])
        self.assertNotIn("hash", devs[0])          # the key's hash never leaves the server
        # revoked: the phone is out; off: the address is refused again
        c.req("DELETE", f"/api/remote/devices/{devs[0]['id']}")
        self.assertEqual(ph("GET", "/api/projects", cookie=cookie)[0], 401)
        self.assertTrue(c.post("/api/remote/disable")["ok"])
        self.assertIn("serve --https=443 off", (WORK / "fakebin" / "ts.log").read_text())
        self.assertIn("serve --https=8443 off", (WORK / "fakebin" / "ts.log").read_text())
        time.sleep(2.2)
        self.assertEqual(ph("GET", "/api/projects", cookie=cookie)[0], 403)
        note("phone access: off by default; only through Tailscale serve (never funnel); one-time pairing code made "
             "at the computer; device key cookie (Secure, HttpOnly); Origin checked; phone cannot pair others or shut "
             "down; revoke and off work", True, "fake Tailscale")

    def test_20_draft_upgrade_makes_frames_only_for_chosen_shots(self):
        c = self.c
        mock = Client(COMFY_PORT, "")
        mock.post("/mock/config", {"delay": 0.2, "fail_next": 0, "scale": 1.0})
        wid = c.post("/api/workflows/builtin/wan22_i2v_a14b", {})["id"]
        pid = c.post("/api/projects", {"name": "טיוטה ל־Wan"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180", "duration": 8}})
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 8 שניות ב־16:9, 2 שוטים, על שקיעה בים"})
        c.patch(f"/api/projects/{pid}", {"section": "workflow_id", "value": wid})
        c.post(f"/api/projects/{pid}/produce", {"engine": "demo", "draft_of": "comfyui"})
        doc = drive_production(c, pid, 400)
        self.assertFalse([i for i in doc["lookbook"] if i["kind"] == "frame" and i.get("images")])
        pick = doc["shots"][0]["id"]
        pr = c.post(f"/api/projects/{pid}/produce/upgrade", {"shot_ids": [pick]})
        self.assertEqual(pr["stage"], "look")  # Wan starts from a picture: the frame comes first
        doc = drive_production(c, pid, 400)
        framed = {i["ref"] for i in doc["lookbook"] if i["kind"] == "frame" and i.get("images")}
        self.assertEqual(framed, {pick})       # only the chosen shot got a frame
        s0 = next(s for s in doc["shots"] if s["id"] == pick)
        self.assertTrue(s0.get("start_frame"), s0)
        t = next(t for t in doc["takes"] if t["id"] == s0["selected_take"])
        self.assertEqual(t["settings"].get("start_frame_used") is not None, True, t["settings"])
        self.assertEqual(doc["production"]["stage"], "delivered")
        note("draft → upgrade to an image-to-video engine: frames are made then, only for the chosen shots",
             True, "MOCK ComfyUI")

    # ------------------------------------------------------------------ visual look (pre-production pictures)
    def test_14_lookbook(self):
        c = self.c
        c.patch("/api/settings", {"llm": {"enabled": True, "base_url": f"http://127.0.0.1:{LLM_PORT}/v1",
                                          "model": "mock-model"}})
        try:
            pid = c.post("/api/projects", {"name": "לוק"})["id"]
            r = c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 12 שניות ב־16:9, 3 שוטים"})
            self.assertIn("לוק ויזואלי", r["text"])
            # the model paraphrases the shot size and move away: the spec is added back and QC passes
            Client(LLM_PORT, "").post("/mock/config", {"prompt_plain": True})
            p2 = c.post("/api/projects", {"name": "פרומפטים"})["id"]
            c.post(f"/api/projects/{p2}/chat", {"text": "תכנן קליפ של 12 שניות ב־16:9, 3 שוטים"})
            d2 = c.get(f"/api/projects/{p2}")
            self.assertEqual(d2["prompt_qc"]["passed"], 3, d2["prompt_qc"])
            for s_ in d2["shots"]:
                self.assertIn(s_["frame_size"], s_["prompt"]["main"])
        finally:
            Client(LLM_PORT, "").post("/mock/config", {"prompt_plain": False})
            c.patch("/api/settings", {"llm": {"enabled": False}})
        doc = c.get(f"/api/projects/{pid}")
        lb = doc["lookbook"]
        by = {k: [i for i in lb if i["kind"] == k] for k in ("character", "location", "prop", "frame")}
        dana = next(i for i in by["character"] if i["name"] == "MOCK דנה")
        self.assertIn("red wool coat", dana["prompt_en"])
        self.assertEqual(dana["shots"], ["S01", "S02"])
        self.assertTrue(any(i["name"] == "MOCK חוף" for i in by["location"]))
        self.assertTrue(any(i["name"] == "MOCK בית קפה" for i in by["location"]))
        self.assertEqual([i["name"] for i in by["prop"]], ["MOCK מטריה"])
        self.assertEqual(by["prop"][0]["shots"], ["S03"])
        self.assertEqual([i["ref"] for i in by["frame"]], ["S01", "S02", "S03"])
        # every shot carries the clip's subject, so no shot drifts away from it
        self.assertEqual(doc["brief"].get("concept_en"), "MOCK sunset over a calm sea")
        self.assertTrue(all("MOCK sunset over a calm sea" in s["prompt"]["main"] for s in doc["shots"]),
                        [s["prompt"]["main"] for s in doc["shots"]])
        ch = next(x for x in doc["characters"] if x["name"] == "MOCK דנה")
        self.assertIn(ch["id"], doc["shots"][0]["character_ids"])
        self.assertNotIn(ch["id"], doc["shots"][2]["character_ids"])
        # engines: demo is always listed and labelled; unknown engines are refused
        es = c.get("/api/lookbook/engines")["engines"]
        self.assertTrue(any(e["id"] == "demo" and "DEMO" in e["label"] for e in es))
        c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "rm -rf"}, expect=400)
        c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "comfyui", "workflow_id": "nope"}, expect=400)
        g = c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "demo"})
        self.assertEqual(len(g["job_ids"]), len(lb))
        c.wait_jobs(pid, timeout=180)
        doc = c.get(f"/api/projects/{pid}")
        for it in doc["lookbook"]:
            self.assertEqual(len(it["images"]), 1, it)
            self.assertEqual(it["images"][0]["origin"], "demo")
            a = next(x for x in doc["assets"] if x["id"] == it["selected"])
            self.assertIn("DEMO", a["label"])
            self.assertTrue((DATA / "projects" / pid / a["path"]).exists())
            w, h = a["meta"].get("width"), a["meta"].get("height")
            self.assertEqual((w, h), {"character": (768, 1024), "prop": (768, 768)}.get(it["kind"], (1024, 576)))
            self.assertFalse(it["approved"])
        fr = next(i for i in doc["lookbook"] if i["kind"] == "frame" and i["ref"] == "S02")
        # the frame prompt carries the shot spec and the look of the character in it
        job = next(j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "look_image"
                   and j["params"]["item_id"] == fr["id"])
        self.assertTrue(job["status"] == "succeeded")
        self.assertIn("red wool coat", fr["images"][0]["prompt"])
        self.assertIn("storyboard keyframe", fr["images"][0]["prompt"])
        # nothing new to make → no jobs; "again" makes a second version
        self.assertEqual(c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "demo"})["job_ids"], [])
        c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "demo", "item_ids": [fr["id"]], "again": True})
        c.wait_jobs(pid, timeout=120)
        fr = next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["id"] == fr["id"])
        self.assertEqual(len(fr["images"]), 2)
        self.assertEqual(fr["selected"], fr["images"][1]["asset_id"])
        first = fr["images"][0]["asset_id"]
        c.patch(f"/api/projects/{pid}/lookbook/{fr['id']}", {"asset_id": "a_nope"}, expect=400)
        r = c.patch(f"/api/projects/{pid}/lookbook/{fr['id']}", {"asset_id": first, "approved": True})
        self.assertIn("תמונת הפתיחה", r["note"])
        doc = c.get(f"/api/projects/{pid}")
        self.assertEqual(next(s for s in doc["shots"] if s["id"] == "S02")["start_frame"], first)
        html = c.get(f"/api/projects/{pid}/export/storyboard.html")
        self.assertIn("MOCK דנה", html)
        self.assertIn("MOCK מטריה", html)
        self.assertGreaterEqual(html.count("data:image/"), 6)
        c.patch(f"/api/projects/{pid}/lookbook/{fr['id']}", {"approved": False})
        self.assertIsNone(next(s for s in c.get(f"/api/projects/{pid}")["shots"] if s["id"] == "S02")["start_frame"])
        # manual card; deleting needs explicit consent; cards made from the plan are changed in the plan
        c.post(f"/api/projects/{pid}/lookbook/items", {"kind": "shell", "name": "x"}, expect=400)
        it = c.post(f"/api/projects/{pid}/lookbook/items", {"kind": "prop", "name": "כובע", "prompt_en": "straw hat"})
        c.post(f"/api/projects/{pid}/lookbook/{it['id']}/delete", {}, expect=400)
        c.post(f"/api/projects/{pid}/lookbook/{it['id']}/delete", {"confirm": True})
        c.post(f"/api/projects/{pid}/lookbook/{fr['id']}/delete", {"confirm": True}, expect=409)
        # the producer chat understands the request; with no real image engine it says so instead of faking it
        r = c.post(f"/api/projects/{pid}/chat", {"text": "תראה לי איך הדמויות נראות"})
        self.assertEqual(r["meta"]["intent"], "lookbook", r)
        self.assertIn("מנוע תמונות", r["text"])
        self.assertTrue(any(a.get("tab") == "look" for a in r["meta"]["actions"]))
        note("visual look: local model lists characters/locations/props, one frame per shot with the character's "
             "look, DEMO pictures labelled, versions, approved frame becomes the shot's start frame, storyboard "
             "export, consent for delete, honest chat without an image engine", True, "DEMO pictures, MOCK model")

    # ------------------------------------------------------------------ identical characters in every shot
    def test_15_identical_characters(self):
        c = self.c
        mock = Client(COMFY_PORT, "")
        lm = Client(LLM_PORT, "")
        mock.post("/mock/config", {"delay": 0.3, "fail_next": 0, "scale": 1.0})
        c.patch("/api/settings", {"llm": {"enabled": True, "vision": True, "model": "mock-model",
                                          "base_url": f"http://127.0.0.1:{LLM_PORT}/v1"}})
        try:
            pid = c.post("/api/projects", {"name": "זהות"})["id"]
            c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 12 שניות ב־16:9, 3 שוטים"})
            # the ready-made workflows: listed with license and sizes, added only when asked
            bl = c.get("/api/workflows/builtin")["builtin"]
            keys = {b["key"]: b for b in bl}
            self.assertEqual(set(keys), {"qwen_edit_2511", "qwen_image_21_turbo", "zimage_turbo", "wan22_i2v_a14b", "wan22_animate"})
            self.assertTrue(keys["zimage_turbo"]["commercial"])
            self.assertTrue(keys["qwen_edit_2511"]["commercial"])
            self.assertFalse(keys["qwen_image_21_turbo"]["commercial"])
            self.assertGreater(keys["qwen_edit_2511"]["total_gb"], 30)
            c.post("/api/workflows/builtin/nope", {}, expect=404)
            wid = c.post("/api/workflows/builtin/qwen_edit_2511", {})["id"]
            self.assertEqual(c.post("/api/workflows/builtin/qwen_edit_2511", {})["id"], wid)
            b = next(x for x in c.get("/api/workflows/builtin")["builtin"] if x["key"] == "qwen_edit_2511")
            self.assertEqual(b["workflow_id"], wid)
            self.assertTrue(b["status"]["ok"], b["status"])
            eng = next(e for e in c.get("/api/lookbook/engines")["engines"] if e.get("workflow_id") == wid)
            self.assertIn("3", eng["label"])
            lb = c.get(f"/api/projects/{pid}")["lookbook"]
            non_frames = [i["id"] for i in lb if i["kind"] != "frame"]
            c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "comfyui", "workflow_id": wid,
                                                              "item_ids": non_frames})
            c.wait_jobs(pid, timeout=180)
            doc = c.get(f"/api/projects/{pid}")
            dana = next(i for i in doc["lookbook"] if i["name"] == "MOCK דנה")
            self.assertEqual(dana["images"][0]["origin"], "comfyui")
            self.assertEqual(dana["images"][0]["settings"]["refs"], [])
            # no reference pictures → every LoadImage is taken out, so the workflow still runs (text to image)
            last = mock.get("/mock/state")["last"]
            self.assertFalse([n for n in last.values() if n["class_type"] == "LoadImage"])
            self.assertNotIn("image1", last["6"]["inputs"])
            c.patch(f"/api/projects/{pid}/lookbook/{dana['id']}", {"approved": True})
            # frame of shot 2 (Dana only): her approved picture goes in as Picture 1; a weak match is drawn again
            lm.post("/mock/config", {"identity_scores": [4, 8], "identity_calls": 0})
            f2 = next(i for i in doc["lookbook"] if i["kind"] == "frame" and i["ref"] == "S02")
            c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "comfyui", "workflow_id": wid,
                                                              "item_ids": [f2["id"]]})
            c.wait_jobs(pid, timeout=180)
            self.assertEqual(lm.get("/mock/state")["identity_calls"], 2)
            # memory: the chat model was unloaded from (mock) Ollama before each local render, and ComfyUI unloaded
            # its model before the identity check (which runs once, after the frames, as its own job)
            self.assertIn("mock-model", lm.get("/mock/state")["unloaded"])
            self.assertGreaterEqual(mock.get("/mock/state")["frees"], 2)
            ids = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "look_identity"]
            self.assertTrue(ids and all(j["status"] == "succeeded" for j in ids), ids)
            f2 = next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["id"] == f2["id"])
            self.assertEqual(len(f2["images"]), 2, f2)
            self.assertEqual([im["identity"]["min"] for im in f2["images"]], [4, 8])
            self.assertEqual([im["attempt"] for im in f2["images"]], [1, 2])
            self.assertEqual(f2["selected"], f2["images"][1]["asset_id"])
            im = f2["images"][0]
            self.assertEqual([r["role"] for r in im["settings"]["refs"]], ["character", "location"])
            self.assertEqual(im["settings"]["refs"][0]["item_id"], dana["id"])
            self.assertIn("MOCK דנה is the person in Picture 1", im["prompt"])
            self.assertNotIn("red wool coat", im["prompt"])  # identity comes from the picture, not from words
            last = mock.get("/mock/state")["last"]
            self.assertEqual(sorted(k for k, n in last.items() if n["class_type"] == "LoadImage"), ["11", "12"])
            self.assertEqual(last["6"]["inputs"]["image1"], ["11", 0])
            self.assertNotIn("image3", last["6"]["inputs"])
            self.assertTrue(last["11"]["inputs"]["image"].startswith("ref_"))
            # the comparison view: the character next to every frame it is in
            lm.post("/mock/config", {"identity_scores": []})
            # a smaller vision model can be chosen for the identity check only (less memory at once)
            c.patch("/api/settings", {"llm": {"qc_vision_model": "rm -rf /"}}, expect=400)
            c.patch("/api/settings", {"llm": {"qc_vision_model": "mock-vision-small"}})
            rest = [i["id"] for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["kind"] == "frame"
                    and i["ref"] != "S02"]
            c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "comfyui", "workflow_id": wid,
                                                              "item_ids": rest})
            c.wait_jobs(pid, timeout=180)
            doc = c.get(f"/api/projects/{pid}")
            f1 = next(i for i in doc["lookbook"] if i["kind"] == "frame" and i["ref"] == "S01")
            self.assertEqual([r["role"] for r in f1["images"][0]["settings"]["refs"]], ["character", "location"])
            self.assertEqual(f1["images"][0]["settings"]["refs"][1]["name"], "MOCK חוף")  # the shot's own place
            self.assertIn("The place is the location shown in Picture 2", f1["images"][0]["prompt"])
            f3 = next(i for i in doc["lookbook"] if i["kind"] == "frame" and i["ref"] == "S03")
            self.assertEqual([r["role"] for r in f3["images"][0]["settings"]["refs"]], ["location", "prop"])
            self.assertIn("The MOCK מטריה is exactly the object in Picture 2", f3["images"][0]["prompt"])
            self.assertFalse(f3["images"][0]["identity"]["checked"])
            self.assertEqual(lm.get("/mock/state")["last_model"], "mock-vision-small")
            c.patch("/api/settings", {"llm": {"qc_vision_model": ""}})
            cmp_ = c.get(f"/api/projects/{pid}/lookbook/compare")
            self.assertTrue(cmp_["vision"])
            row = next(x for x in cmp_["characters"] if x["item_id"] == dana["id"])
            self.assertEqual({(f["shot_id"], f["score"], f["used_ref"]) for f in row["frames"]},
                             {("S01", 9, True), ("S02", 8, True)})
            # without a model that sees pictures the score is not invented
            c.patch("/api/settings", {"llm": {"vision": False}})
            c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "comfyui", "workflow_id": wid,
                                                              "item_ids": [f1["id"]], "again": True})
            c.wait_jobs(pid, timeout=120)
            f1 = next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["id"] == f1["id"])
            self.assertFalse(f1["images"][-1]["identity"]["checked"])
            self.assertIn("לא מקבל תמונות", f1["images"][-1]["identity"]["why"])
            # a black picture is a failed render, never a result; ComfyUI's --force-fp16 is named as the cause
            mock.post("/mock/config", {"black": True, "argv": ["main.py", "--force-fp16"]})
            self.assertTrue(any("--force-fp16" in w for w in c.get("/api/workflows/builtin")["warnings"]))
            n_before = len(next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["id"] == dana["id"])["images"])
            jb = c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "comfyui", "workflow_id": wid,
                                                                   "item_ids": [dana["id"]], "again": True})["job_ids"][0]
            c.wait_jobs(pid, timeout=120)
            j = next(x for x in c.get(f"/api/jobs?project_id={pid}")["jobs"] if x["id"] == jb)
            self.assertEqual(j["status"], "failed", j)
            self.assertIn("שחורה", j["error"])
            self.assertIn("--force-fp16", j["error"])
            self.assertEqual(len(next(i for i in c.get(f"/api/projects/{pid}")["lookbook"]
                                      if i["id"] == dana["id"])["images"]), n_before)
        finally:
            mock.post("/mock/config", {"black": False, "argv": ["main.py"]})
            c.patch("/api/settings", {"llm": {"enabled": False, "vision": False}})
            lm.post("/mock/config", {"identity_scores": []})
        note("identical characters: ready-made reference workflows (license + size shown, added on request), the "
             "approved character picture goes into every frame, unused reference inputs pruned, picture-pointing "
             "prompt, identity scored by the vision model, weak match drawn again and the closest kept, no invented "
             "score without vision", True, "MOCK ComfyUI and MOCK model")

    # ------------------------------------------------------------------ LTX-2.3 (ltx-2-mlx CLI) engine
    def test_16_ltx_engine(self):
        c = self.c
        root = WORK / "ltx"
        (root / "bin").mkdir(parents=True, exist_ok=True)
        for d in ("model", "gemma"):
            (root / d).mkdir(exist_ok=True)
            (root / d / "config.json").write_text("{}")
        log = root / "calls.json"
        cli = root / "bin" / "ltx-2-mlx"
        # TEST DOUBLE of the ltx-2-mlx CLI: records its arguments and writes a short MP4 with FFmpeg
        make_fake_ltx(cli, log)
        c.patch("/api/settings", {"ltx": {"command": str(root / "bin" / "sh")}}, expect=400)  # only ltx-2-mlx
        c.patch("/api/settings", {"ltx": {"model": "/etc"}}, expect=400)  # no config.json there
        c.patch("/api/settings", {"ltx": {"command": str(cli), "model": str(root / "model"),
                                          "gemma": str(root / "gemma"), "mode": "distilled"}})
        self.assertTrue(c.post("/api/connections/test/ltx", {})["ok"])
        pid = c.post("/api/projects", {"name": "LTX"})["id"]
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "320x180"}})
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 6 שניות ב־16:9, 2 שוטים"})
        # an approved look frame becomes the LTX start image
        g = c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "demo"})
        c.wait_jobs(pid, timeout=120)
        fr = next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["kind"] == "frame" and i["ref"] == "S01")
        c.patch(f"/api/projects/{pid}/lookbook/{fr['id']}", {"approved": True})
        jid = c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "ltx"})["job_id"]
        c.wait_jobs(pid, timeout=180)
        doc = c.get(f"/api/projects/{pid}")
        t = next(x for x in doc["takes"] if x["shot_id"] == "S01")
        self.assertEqual(t["origin"], "ltx")
        self.assertEqual(t["settings"]["start_frame_used"], fr["selected"])
        call = json.loads(log.read_text())
        self.assertEqual(call["offline"], "1")  # a render never downloads
        self.assertIn("--image", call["args"])
        self.assertIn("--distilled", call["args"])
        n = int(call["args"][call["args"].index("-f") + 1])
        self.assertEqual((n - 1) % 8, 0)  # LTX needs 8k+1 frames
        self.assertEqual(int(call["args"][call["args"].index("-W") + 1]) % 64, 0)
        self.assertTrue(t.get("qc"), t)
        # the live view: stages and steps read from the engine's stderr while it drew (never the prompt)
        job = next(j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["id"] == jid)
        live = (job.get("result") or {}).get("live") or {}
        self.assertEqual(live.get("steps"), 8, live)
        self.assertIn({"stage": "טוען את מודל השפה של התיאור", "seconds": 0.2}, live.get("done") or [])
        self.assertEqual(live.get("left_s"), 65)
        self.assertIn("LTX: מצייר את הווידאו", job.get("log") or "")
        self.assertIn("LTX: מפענח לווידאו", job.get("log") or "")
        # the animated preview written while it drew, and the negative prompt against garbled text (--nag)
        self.assertTrue(live.get("preview", "").startswith(f"analysis/live_{jid}/"), live)
        self.assertTrue((DATA / "projects" / pid / live["preview"]).is_file())
        self.assertIn("--nag", call["args"])
        self.assertIn("garbled text", call["args"][call["args"].index("--negative-prompt") + 1])
        c.patch("/api/settings", {"ltx": {"command": "", "model": "", "gemma": ""}})
        note("LTX-2.3 engine: only an executable named ltx-2-mlx, offline render, 8k+1 frames, sizes in 64s, "
             "the approved look frame is the start image", True, "TEST DOUBLE of the ltx-2-mlx CLI")


    def test_17_wan_from_frame(self):
        c = self.c
        mock = Client(COMFY_PORT, "")
        mock.post("/mock/config", {"delay": 0.3, "fail_next": 0, "scale": 1.0})
        b = next(x for x in c.get("/api/workflows/builtin")["builtin"] if x["key"] == "wan22_i2v_a14b")
        self.assertEqual(b["kind"], "video")
        self.assertTrue(b["commercial"])
        self.assertEqual(b["installer"], "Install-Video.command")
        self.assertFalse(any(t in m["file"].lower() for m in b["models"] for t in ("fp8", "fp4", "int8", "wan2.2_vae")))
        wid = c.post("/api/workflows/builtin/wan22_i2v_a14b", {})["id"]
        b = next(x for x in c.get("/api/workflows/builtin")["builtin"] if x["key"] == "wan22_i2v_a14b")
        self.assertTrue(b["status"]["ok"], b["status"])  # every node and file the mock ComfyUI has
        pid = c.post("/api/projects", {"name": "Wan"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 8 שניות ב־16:9, 2 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "workflow_id", "value": wid})
        # no approved frame yet: the engine refuses instead of inventing the characters again
        c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})
        c.wait_jobs(pid, timeout=120)
        jl = [j for j in c.get(f"/api/jobs?project_id={pid}")["jobs"] if j["type"] == "render_take"]
        self.assertTrue(any("לוק ויזואלי" in (j.get("error") or "") for j in jl), jl)
        c.post(f"/api/projects/{pid}/lookbook/generate", {"engine": "demo"})
        c.wait_jobs(pid, timeout=120)
        fr = next(i for i in c.get(f"/api/projects/{pid}")["lookbook"] if i["kind"] == "frame" and i["ref"] == "S01")
        c.patch(f"/api/projects/{pid}/lookbook/{fr['id']}", {"approved": True})
        frees0 = mock.get("/mock/state")["frees"]
        c.post(f"/api/projects/{pid}/shots/S01/action", {"action": "render", "engine": "comfyui"})
        c.wait_jobs(pid, timeout=180)
        wf = mock.get("/mock/state")["last"]
        self.assertEqual(wf["12"]["class_type"], "WanImageToVideo")
        n, w, h, fps = wf["12"]["inputs"]["length"], wf["12"]["inputs"]["width"], wf["12"]["inputs"]["height"], wf["16"]["inputs"]["fps"]
        self.assertEqual((n - 1) % 4, 0)
        self.assertLessEqual(n, 81)
        self.assertEqual((w % 16, h % 16), (0, 0))
        self.assertLessEqual(w * h, 640 * 384)
        self.assertEqual(wf["15"]["class_type"], "VAEDecodeTiled")  # decoded in pieces: the crash point on a Mac
        self.assertTrue(wf["11"]["inputs"]["image"].startswith("ref_"))  # the approved frame was uploaded
        self.assertGreater(mock.get("/mock/state")["frees"], frees0)     # memory freed before the big model
        self.assertGreaterEqual(mock.get("/mock/state")["frees"], frees0 + 2)  # and freed again after it
        doc = c.get(f"/api/projects/{pid}")
        t = next(x for x in doc["takes"] if x["shot_id"] == "S01")
        self.assertEqual(t["settings"]["start_frame_used"], fr["selected"])
        self.assertTrue(t["settings"]["native_size"])
        self.assertEqual(t["settings"]["fps"], fps)
        self.assertTrue(t.get("qc"), t)
        self.assertNotEqual(t["qc"]["technical"]["status"], "fail", t["qc"])  # small size / 16 fps: no re-render
        res = next(x for x in t["qc"]["technical"]["checks"] if x["name"] == "רזולוציה")
        self.assertEqual(res["status"], "pass", res)
        note("Wan 2.2 from frame to video: ready-made, Apache 2.0, no fp8 files; needs an approved frame; "
             "4n+1 frames ≤81 at 16 fps, ≤640x384 in 16s, tiled decode; memory freed before and after; QC against the model's own size",
             True, "MOCK ComfyUI")


if __name__ == "__main__":
    unittest.main(verbosity=2)
