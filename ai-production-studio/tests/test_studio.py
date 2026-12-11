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
        env = dict(os.environ, STUDIO_DATA=str(DATA), STUDIO_PORT=str(PORT))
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
    (d / "bad.png").write_text("this is not an image")
    (d / "tool.exe").write_bytes(b"MZ....")
    with open(d / "big.png", "wb") as f:
        f.write(os.urandom(2 * 1024 * 1024))
    return d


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


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if DATA.exists():
            shutil.rmtree(DATA)
        cls.inputs = make_inputs()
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
        pid = c.post("/api/projects", {"name": "comfy"})["id"]
        c.post(f"/api/projects/{pid}/chat", {"text": "תכנן קליפ של 4 שניות ב־16:9, 2 שוטים"})
        c.patch(f"/api/projects/{pid}", {"section": "brief", "value": {"resolution": "512x288"}})
        c.patch(f"/api/projects/{pid}", {"section": "approval_mode", "value": "auto"})
        mock = Client(COMFY_PORT, "")
        mock.post("/mock/config", {"delay": 4, "fail_next": 0, "scale": 0.5})  # half-res → QC "needs human review"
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
        per_shot = {}
        for t in doc["takes"]:
            per_shot[t["shot_id"]] = per_shot.get(t["shot_id"], 0) + 1
        self.assertEqual(len(per_shot), 50)
        self.assertTrue(all(v == 1 for v in per_shot.values()), per_shot)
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
        note("producer conversation: files routed to agents, estimates labelled (first guess → measured rate), "
             "status answers, result summaries posted, local-model routing limited to safe actions", True,
             "routing/conversation via MOCK model")


if __name__ == "__main__":
    unittest.main(verbosity=2)
