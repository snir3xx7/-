"""Fast unit checks (no server): problems seen on the user's Mac, reproduced.

Run:  .venv/bin/python -m unittest tests.test_units -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import aistudio, editor, enhance, lyrics, planner, reference, updater, wordcaps, builtin_wf, comfy, lookbook, media, orchestrator, review, tools  # noqa: E402

FFMPEG7 = """Filters:
  T.. = Timeline support
 ... abuffer           |->A       Buffer audio frames
 TSC ass               V->V       Render ASS subtitles
 T.C zscale            V->V       Apply resizing
"""
FFMPEG8 = """Filters:
  T. = Timeline support
 .. abuffer           |->A       Buffer audio frames
 TS ass               V->V       Render ASS subtitles
 T. zscale            V->V       Apply resizing
 .C sidechaincompress AA->A      Sidechain compressor
"""


class Units(unittest.TestCase):
    def test_ai_studio_gallery_is_read_only_and_stays_in_its_folder(self):
        import os, tempfile, time
        from backend import security
        home = Path(tempfile.mkdtemp())
        out = home / "ai-video-agent" / "output"
        (out / "sub").mkdir(parents=True)
        (out / "a.png").write_bytes(b"x" * 10)
        time.sleep(0.02)
        (out / "sub" / "b.mp4").write_bytes(b"y" * 10)
        (out / "notes.txt").write_text("x")
        (out / ".hidden.png").write_bytes(b"x")
        (out / "empty.png").write_bytes(b"")
        secret = home / "secret.png"
        secret.write_bytes(b"s" * 10)
        os.symlink(secret, out / "link.png")
        old = os.environ.get("HOME")
        os.environ["HOME"] = str(home)
        try:
            with mock.patch.object(aistudio, "script", return_value=None):
                g = aistudio.gallery()
                self.assertEqual([x["name"] for x in g["items"]], ["sub/b.mp4", "a.png"])  # newest first
                self.assertEqual(aistudio.gallery_file("sub/b.mp4").read_bytes(), b"y" * 10)
                for bad in ("../secret.png", "link.png", "notes.txt", "/etc/passwd", "sub/../../secret.png"):
                    with self.assertRaises(security.PathError, msg=bad):
                        aistudio.gallery_file(bad)
        finally:
            os.environ["HOME"] = old

    def test_notification_text_stays_an_argument(self):
        from backend import notify
        with mock.patch.object(notify.sys, "platform", "darwin"), \
                mock.patch.object(notify.os.path, "exists", return_value=True), \
                mock.patch.object(notify, "enabled", return_value=True), \
                mock.patch.dict(notify.os.environ, {"STUDIO_NO_NOTIFY": ""}), \
                mock.patch.object(notify.subprocess, "run") as run, \
                mock.patch.object(notify.security, "audit"):
            notify.production_done('קליפ" & do shell script "rm -rf ~', 3700)
            args = run.call_args[0][0]
            self.assertEqual(args[0], "/usr/bin/osascript")
            self.assertEqual(args[1:7], ["-e", notify.SCRIPT[0], "-e", notify.SCRIPT[1], "-e", notify.SCRIPT[2]])
            self.assertIn('do shell script', args[-1])      # the name is only text inside an argument
            self.assertIn("1 ש׳", args[-1])

    def test_blockout_scene_is_checked_data(self):
        from backend import blockout
        bad = {"camera": {"move": "__import__('os')", "height": "1e9", "lens": float("nan"), "yaw": "x"},
               "objects": [{"kind": "<script>", "color": "red;}", "x": 999, "label": "x" * 500}] * 50, "extra": 1}
        sc = blockout.sanitize(bad)
        self.assertEqual(set(sc), {"camera", "objects"})
        self.assertEqual(sc["camera"]["move"], "Static")
        self.assertEqual(sc["camera"]["height"], 30)
        self.assertEqual(sc["camera"]["lens"], 35)
        self.assertEqual(len(sc["objects"]), 20)
        o = sc["objects"][0]
        self.assertEqual((o["kind"], o["x"], len(o["label"])), ("prop", blockout.LIMIT, 40))
        self.assertRegex(o["color"], r"^#[0-9a-f]{6}$")
        doc = {"characters": [{"id": "c1", "name": "דנה"}]}
        shot = {"frame_size": "Close-up", "angle": "Low angle", "camera_move": "Tracking", "character_ids": ["c1"]}
        d = blockout.default_for(doc, shot)
        self.assertEqual((d["camera"]["move"], d["camera"]["height"], d["objects"][0]["kind"]), ("Tracking", 0.4, "person"))
        self.assertIn("knee height", blockout.camera_words(d))
        with mock.patch.object(blockout.llm, "chat_json", side_effect=blockout.llm.LLMUnavailable("none")):
            r = blockout.change(doc, shot, "מצלמה גבוהה יותר, מהצד, מסתובבת סביב")
        self.assertEqual(r["source"], "rules")
        self.assertEqual((r["scene"]["camera"]["height"], r["scene"]["camera"]["yaw"], r["scene"]["camera"]["move"]),
                         (0.8, 90, "Orbit"))
        with mock.patch.object(blockout.llm, "chat_json", return_value={"scene": {"camera": {"move": "Orbit", "lens": 9999},
                                                                                   "objects": [{"kind": "car"}]}}):
            r = blockout.change(doc, shot, "רכב שמסתובבים סביבו")
        self.assertEqual((r["source"], r["scene"]["camera"]["lens"], r["scene"]["objects"][0]["kind"]), ("model", 200, "car"))

    def test_lora_library_is_picked_by_words_and_wired_per_engine(self):
        import os
        from backend import config, loras, mlx_adapter
        t = Path(tempfile.mkdtemp())
        comfy_dir = t / "ComfyUI"
        ldir = comfy_dir / "models" / "loras" / "styles"
        ldir.mkdir(parents=True)
        (comfy_dir / "main.py").write_text("")
        anime = ldir / "anime_flux.safetensors"
        anime.write_bytes(b"x" * 100)
        dana = ldir / "dana_wan22.safetensors"
        dana.write_bytes(b"y" * 100)
        outside = t / "elsewhere"
        outside.mkdir()
        (outside / "x.safetensors").write_bytes(b"z")
        os.symlink(outside / "x.safetensors", ldir / "sneaky.safetensors")  # a link out of the folder
        old = (config.DATA_DIR, config.SETTINGS_PATH)
        config.DATA_DIR, config.SETTINGS_PATH = t / "data", t / "data" / "c.json"
        config.DATA_DIR.mkdir()
        try:
            config.save_settings({"comfyui": {"dir": str(comfy_dir)}, "allowed_folders": []})
            names = {c["name"]: c for c in loras.candidates()}
            self.assertEqual(names["anime_flux.safetensors"]["family"], "flux1")
            self.assertEqual(names["dana_wan22.safetensors"]["family"], "wan")
            with self.assertRaises(loras.LoraError):
                loras.add({"path": str(ldir / "sneaky.safetensors"), "family": "flux1"})
            with self.assertRaises(loras.LoraError):
                loras.add({"path": str(outside / "x.safetensors"), "family": "flux1"})
            with self.assertRaises(loras.LoraError):
                loras.add({"path": str(anime)})  # which model it is for must be chosen
            a = loras.add({"path": str(anime), "family": "flux1", "keywords": "אנימה, ציור יפני",
                           "trigger": "anime style", "strength": 5})
            self.assertEqual(a["strength"], 2.0)
            d = loras.add({"path": str(dana), "family": "wan", "keywords": ["דנה"]})
            with self.assertRaises(loras.LoraError):
                loras.add({"path": str(anime), "family": "flux1"})  # already in the library
            self.assertEqual([c["name"] for c in loras.pick("תפיק לי קליפ אַנִימֶה על חתול")], ["anime_flux"])
            self.assertEqual(loras.pick("קליפ אנימה בלי לורה"), [])
            self.assertEqual(loras.pick("קליפ על הים"), [])
            doc = {"loras": loras.choose_for_production({}, "תפיק קליפ אנימה", False)}
            self.assertEqual([x["id"] for x in loras.for_shot(doc, "שוט רחב", "flux1")], [a["id"]])
            self.assertEqual(loras.for_shot(doc, "שוט רחב", "wan"), [])          # made for another model
            self.assertEqual([x["id"] for x in loras.for_shot(doc, "דנה רצה", "wan")], [d["id"]])  # this shot's words
            self.assertEqual(loras.for_shot({"loras": {"auto": False, "chosen": []}}, "דנה", "wan"), [])
            self.assertIn("נועד ל", loras.skipped_for(doc, "wan")[0])
            self.assertEqual(loras.add_triggers("a cat", [a]), "anime style, a cat")
            # ComfyUI: a LoRA node between the model loader and what used it
            wf = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "flux1-dev.safetensors"}},
                  "2": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": 1}},
                  "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}}}
            self.assertEqual(loras.comfy_family(wf), "flux1")
            out = loras.comfy_apply(wf, [a], lambda m: None)
            new = [k for k, n in out.items() if n["class_type"] == "LoraLoaderModelOnly"]
            self.assertEqual(len(new), 1)
            self.assertEqual(out[new[0]]["inputs"], {"model": ["1", 0], "lora_name": "styles/anime_flux.safetensors",
                                                    "strength_model": 2.0})
            self.assertEqual(out["2"]["inputs"]["model"], [new[0], 0])
            self.assertEqual(wf["2"]["inputs"]["model"], ["1", 0])  # the saved workflow is not changed
            # MLX: only when the command offers the option
            calls = []

            def fake_run(args, **kw):
                calls.append(args)
                Path(args[args.index("--output") + 1]).write_bytes(b"x")
                return 0, "", ""
            png = t / "o.png"
            with mock.patch.object(mlx_adapter, "configured", return_value={"command": "/x/mflux-generate", "model": "dev"}), \
                    mock.patch.object(mlx_adapter.tools, "run", side_effect=fake_run):
                for flags in (["--prompt", "--output", "--lora-paths", "--lora-scales"], ["--prompt", "--output"]):
                    with mock.patch.object(mlx_adapter, "help_flags", return_value=flags):
                        mlx_adapter.generate("a cat", png, seed=1, width=512, height=512, log=lambda m: None,
                                             cancel=lambda: False, job_id="j", loras=[a])
            self.assertEqual(calls[0][calls[0].index("--lora-paths") + 1], str(anime))
            self.assertEqual(calls[0][calls[0].index("--lora-scales") + 1], "2.00")
            self.assertNotIn("--lora-paths", calls[1])
            loras.remove(a["id"])
            self.assertTrue(anime.exists())  # removing from the library never deletes the file
            self.assertEqual([x["id"] for x in loras.library()], [d["id"]])
        finally:
            config.DATA_DIR, config.SETTINGS_PATH = old

    def test_brain_comparison_sends_only_the_dummy_brief(self):
        import time as _t
        from backend import llm
        sent = []
        brief = {"concept": "רוכבת", "concept_en": "a cyclist"}
        shot = {"duration": 3, "frame_size": "wide", "angle": "eye", "camera_move": "pan", "lighting": "sunset",
                "action": "רוכבת", "action_en": "a cyclist rides"}
        answers = [brief, {"shots": [shot] * 2}, {"shots": [shot] * 3}, {"oops": 1}, brief, {"shots": [shot] * 3}]

        def fake(system, user, **kw):
            sent.append((user, kw.get("model")))
            return answers.pop(0)
        with mock.patch.object(llm, "status", return_value={"available": True, "model": "m1", "models": ["m1", "m2", "nomic-embed"]}), \
                mock.patch.object(llm, "chat_json", side_effect=fake), \
                mock.patch.object(orchestrator.security, "audit"), \
                mock.patch.object(orchestrator, "get_agent", return_value=None):
            ids = [b["id"] for b in orchestrator.bench_brains()]
            self.assertIn("local:m2", ids)
            self.assertNotIn("local:nomic-embed", ids)
            with self.assertRaises(ValueError):
                orchestrator.bench_start(["local:evil"])
            orchestrator.bench_start(["local", "local:m2"])
            for _ in range(100):
                if not orchestrator.bench_status()["running"]:
                    break
                _t.sleep(0.05)
        st = orchestrator.bench_status()
        self.assertFalse(st["running"])
        by = {r["brain"]: r for r in st["summary"]}
        self.assertTrue(by, st)
        self.assertEqual((by["local"]["ok"], by["local"]["first_try"]), (2, 1))  # 2 shots instead of 3 → retried
        self.assertEqual((by["local:m2"]["ok"], by["local:m2"]["first_try"]), (2, 1))  # bad brief → retried
        self.assertEqual([m for _, m in sent], [None, None, None, "m2", "m2", "m2"])
        self.assertTrue(all(orchestrator.BENCH_REQUEST in u for u, _ in sent))

    def test_cloud_agents_send_text_only_after_consent_and_fall_back_locally(self):
        import json as _j, os, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from pydantic import BaseModel
        from backend import cloud, config, llm
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = _j.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                seen.append(("GET", self.path, self.headers.get("Authorization"), None))
                self._send(200, {"data": [{"id": "gpt-test"}, {"id": "gpt-image-x"}, {"id": "other"}]})

            def do_POST(self):
                body = _j.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append(("POST", self.path, self.headers.get("Authorization"), body))
                if self.headers.get("Authorization") == "Bearer " + "b" * 30:
                    return self._send(401, {"error": "bad"})
                if self.headers.get("Authorization") == "Bearer " + "c" * 30:  # a gateway failing inside a 200
                    return self._send(200, {"error": {"code": "late_commit", "message": "upstream failed"}})
                self._send(200, {"choices": [{"message": {"content": '{"title": "שלום"}'}}]})
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        t = Path(tempfile.mkdtemp())
        old = (config.DATA_DIR, config.SETTINGS_PATH)
        config.DATA_DIR, config.SETTINGS_PATH = t, t / "c.json"
        audits = []
        try:
            with mock.patch.dict(cloud.PROVIDERS["openai"], {"base_url": f"http://127.0.0.1:{srv.server_port}/v1"}), \
                    mock.patch.object(cloud.security, "audit", side_effect=lambda *a, **k: audits.append(a)):
                self.assertEqual(cloud.ready("openai"), "מסלול הענן כבוי")
                with self.assertRaises(cloud.CloudError):
                    cloud.test("openai")  # nothing is sent while the route is off
                self.assertEqual(seen, [])
                config.save_settings({"cloud": {"enabled": True, "consent_at": "2026-12-14T10:00"}})
                key = "a" * 30
                cloud.set_key("openai", key)
                self.assertEqual(os.stat(t / "cloud_keys.json").st_mode & 0o777, 0o600)
                st = cloud.status()["providers"]["openai"]
                self.assertNotIn(key, _j.dumps(cloud.status()))
                self.assertEqual((st["has_key"], st["key_hint"], st["ready"]), (True, "…aaaa", False))
                self.assertEqual(cloud.test("openai")["models"], ["gpt-test"])
                config.save_settings({"cloud": {"providers": {"openai": {"model": "gpt-test"}}}})
                self.assertIsNone(cloud.ready("openai"))

                class Out(BaseModel):
                    title: str
                agent = {"id": "writer", "name": "תסריטאי", "mission": "m", "model": "cloud:openai",
                         "budget": {"calls": 2, "seconds": 60}}
                with mock.patch.object(orchestrator, "_task_update"), \
                        mock.patch.object(llm, "chat_json", return_value={"title": "מקומי"}) as local, \
                        mock.patch.object(llm, "status", return_value={"available": True}):
                    # a project is "local only" until it is allowed: nothing is sent at all
                    with mock.patch.object(orchestrator, "project_allows_cloud", return_value=False):
                        a0 = dict(agent)
                        self.assertEqual(orchestrator._call_agent(a0, Out, "write", {"brief": {}}, "t").title, "מקומי")
                        self.assertIn("מקומי בלבד", a0["_used"])
                    self.assertFalse([x for x in seen if x[0] == "POST"])
                    local.reset_mock()
                    allow = mock.patch.object(orchestrator, "project_allows_cloud", return_value=True)
                    allow.start()
                    self.addCleanup(allow.stop)
                    o = orchestrator._call_agent(dict(agent), Out, "write", {"brief": {"idea": "רוכב בלילה"}}, "t")
                    self.assertEqual(o.title, "שלום")
                    local.assert_not_called()
                    post = [x for x in seen if x[0] == "POST"][-1]
                    self.assertEqual((post[1], post[2], post[3]["model"]), ("/v1/chat/completions", "Bearer " + key, "gpt-test"))
                    self.assertIn("רוכב בלילה", post[3]["messages"][1]["content"])
                    self.assertTrue(all(isinstance(m["content"], str) for m in post[3]["messages"]))  # text only
                    log = _j.dumps(audits, ensure_ascii=False)
                    self.assertNotIn("רוכב בלילה", log)
                    self.assertNotIn(key, log)
                    # the key stops working: the agent goes on with the local model and says why
                    cloud.set_key("openai", "b" * 30)
                    a2 = dict(agent)
                    o = orchestrator._call_agent(a2, Out, "write", {"brief": {}}, "t")
                    self.assertEqual(o.title, "מקומי")
                    self.assertIn("המפתח נדחה", a2["_used"])
                    # an error tucked inside an ordinary answer also means "go on locally", not "retry"
                    cloud.set_key("openai", "c" * 30)
                    a4 = dict(agent)
                    self.assertEqual(orchestrator._call_agent(a4, Out, "write", {}, "t").title, "מקומי")
                    self.assertIn("upstream failed", a4["_used"])
                    cloud.set_key("openai", key)
                    # switched off: the cloud agent works locally without sending anything
                    n = len(seen)
                    config.save_settings({"cloud": {"enabled": False, "consent_at": ""}})
                    a3 = dict(agent)
                    self.assertEqual(orchestrator._call_agent(a3, Out, "write", {}, "t").title, "מקומי")
                    self.assertEqual(len(seen), n)
                with self.assertRaises(ValueError):
                    orchestrator.save_agent(None, {"name": "x", "mission": "", "model": "cloud:evil"})
                self.assertIsNone(cloud.agent_provider({"model": "cloud:evil"}))
        finally:
            srv.shutdown()
            srv.server_close()
            config.DATA_DIR, config.SETTINGS_PATH = old

    def test_vision_remark_is_short_not_raw(self):
        from backend import pipeline
        n = "מודל חזותי (3 פריימים מדוגמים): {'action_ok': False, 'character_match': True, 'artifacts': ['hand blur'], 'notes': 'head tilt'}"
        self.assertEqual(pipeline._vis_short(n), "hand blur; head tilt")
        self.assertEqual(pipeline._vis_short("x: {'action_ok': False, 'artifacts': []}"), "הפעולה לא כמו שתוכנן")
        self.assertNotIn("{", pipeline._vis_short("x: {'text': 'MOCK'}"))
        self.assertEqual(pipeline._vis_short("plain"), "plain")

    def test_ltx_progress_reads_stages_steps_and_time_left(self):
        from backend import ltx_adapter
        p = ltx_adapter.Progress()
        self.assertTrue(p.feed("[Loading transformer (ltx-2.3-distilled)] ..."))
        self.assertEqual(p.state["stage"], "טוען את מודל הווידאו")
        self.assertTrue(p.feed("Denoising (guided):  50%|#####     | 4/8 [00:12<00:12,  3.0s/it]"))
        self.assertEqual((p.state["stage"], p.state["step"], p.state["steps"], p.state["percent"]),
                         ("מצייר את הווידאו", 4, 8, 50))
        self.assertTrue(p.feed("[estimate] stage 2: ~1h 2m remaining (4.1 s/forward)"))
        self.assertEqual(p.state["left_s"], 3720)
        self.assertTrue(p.feed("[Decoding video] done in 12.5s"))
        self.assertEqual(p.state["done"][-1], {"stage": "מפענח לווידאו", "seconds": 12.5})
        self.assertNotIn("step", p.state)
        self.assertFalse(p.feed("some other line"))
        self.assertFalse(p.feed(""))

    def test_run_streams_stderr_pieces_split_on_carriage_returns(self):
        # a progress bar redraws with "\r" and no newline: each redraw must reach on_err while the tool still runs
        d = Path(tempfile.mkdtemp())
        cli = d / "ltx-2-mlx"
        cli.write_text(f"#!{sys.executable}\nimport sys,time\n"
                       "for i in range(3):\n    sys.stderr.write(f'\\rbar {i}/3'); sys.stderr.flush(); time.sleep(0.05)\n"
                       "sys.stderr.write('\\nשלום\\n')\n")
        cli.chmod(0o755)
        got = []
        from backend import config
        real = config.load_settings()
        with mock.patch.object(tools.config, "load_settings", return_value={**real, "ltx": {"command": str(cli)}}):
            rc, so, se = tools.run([str(cli)], job_id=None, timeout=20, log=lambda m: None,
                                   cancel_check=lambda: False, actor="test", on_err=got.append)
        self.assertEqual(rc, 0)
        self.assertEqual([g for g in got if g], ["bar 0/3", "bar 1/3", "bar 2/3", "שלום"])
        self.assertIn("שלום", se)

    def test_ltx_follows_the_sketch_only_with_the_guide_file(self):
        from backend import ltx_adapter
        calls = []

        def fake_run(args, **kw):
            if "--help" in args:     # the option check of the installed version (no new options here)
                return 0, "usage: ltx-2-mlx", ""
            calls.append(args)
            Path(args[args.index("-o") + 1]).write_bytes(b"x")
            return 0, "", ""
        base = {"command": "/x/ltx-2-mlx", "model": "/m", "gemma": "/g", "mode": "distilled", "max_pixels": 393216}
        out = Path(tempfile.mkdtemp()) / "o.mp4"
        guide = out.parent / "g.mp4"
        with mock.patch.object(ltx_adapter, "configured", return_value=base), \
                mock.patch.object(ltx_adapter, "test_connection", return_value={"ok": True}), \
                mock.patch.object(ltx_adapter.tools, "run", side_effect=fake_run):
            with mock.patch.object(ltx_adapter, "guide_status", return_value={"ok": True, "lora": "/l.safetensors", "strength": 0.9}):
                ltx_adapter.generate("a cyclist", out, seed=1, width=1920, height=1080, duration=4, fps=24, image=None,
                                     log=lambda m: None, cancel=lambda: False, job_id="j", guide=guide)
            with mock.patch.object(ltx_adapter, "guide_status", return_value={"ok": False, "why": "no file"}):
                ltx_adapter.generate("a cyclist", out, seed=1, width=1920, height=1080, duration=4, fps=24, image=None,
                                     log=lambda m: None, cancel=lambda: False, job_id="j", guide=guide)
        a, b = calls
        self.assertEqual(a[1], "ic-lora")
        self.assertEqual(a[a.index("--lora") + 1:a.index("--lora") + 3], ["/l.safetensors", "1.0"])
        self.assertEqual(a[a.index("--video-conditioning") + 1:a.index("--video-conditioning") + 3], [str(guide), "0.90"])
        self.assertNotIn("--distilled", a)
        self.assertEqual((b[1], "--distilled" in b, "--video-conditioning" in b), ("generate", True, False))
        self.assertEqual(b[b.index("--prompt") + 1], "a cyclist")
        self.assertFalse(ltx_adapter.valid_lora("relative.safetensors"))
        self.assertFalse(ltx_adapter.valid_lora("/etc/passwd"))

    def test_takes_turns_with_the_ai_studio(self):
        import json, os, tempfile, threading, time
        from backend import coord
        old = coord.DIR
        coord.DIR = Path(tempfile.mkdtemp())
        try:
            self.assertIsNone(coord.busy())
            note = coord.DIR / "aistudio.json"
            note.write_text(json.dumps({"pid": 999999, "what": "x", "since": time.time()}))
            self.assertIsNone(coord.busy())                          # its process is gone: not busy
            note.write_text(json.dumps({"pid": os.getpid(), "what": "סרטון", "since": time.time() - 5 * 3600}))
            self.assertIsNone(coord.busy())                          # too old: not busy
            note.write_text(json.dumps({"pid": os.getpid(), "what": "סרטון", "since": time.time()}))
            self.assertEqual(coord.busy()["what"], "סרטון")
            lines = []
            threading.Timer(0.3, note.unlink).start()
            seen = []
            waited = coord.wait_turn(lines.append, lambda: False, step=0.05, on_wait=seen.append)
            self.assertTrue(0.2 < waited < 3 and "ממתין" in lines[0], (waited, lines))
            self.assertEqual(seen[0]["what"], "סרטון")   # the timeline is told once what it waits for
            note.write_text(json.dumps({"pid": os.getpid(), "what": "x", "since": time.time()}))
            self.assertLess(coord.wait_turn(lines.append, lambda: True, step=0.05), 1)  # a cancel stops the wait
            coord.mark("טייק S01")
            self.assertEqual(json.loads((coord.DIR / "studio.json").read_text())["pid"], os.getpid())
            coord.clear()
            self.assertFalse((coord.DIR / "studio.json").exists())
        finally:
            coord.DIR = old

    def test_old_automatic_versions_are_pruned_but_milestones_stay(self):
        from backend import projects
        rows = [{"version": v, "label": "לוק: סנכרון", "author": "producer"} for v in range(1, 301)]
        rows[9]["author"] = "user"                       # v10: a manual edit
        rows[39]["label"] = "רנדר סופי ומסירה"            # v40: delivery
        kept = [r["version"] for r in rows if projects.keep_version(r, 300)]
        self.assertTrue(set(range(251, 301)) <= set(kept))  # the 50 newest
        for v in (1, 10, 25, 40, 50, 75):
            self.assertIn(v, kept)
        for v in (2, 11, 41, 249):
            self.assertNotIn(v, kept)
        self.assertLess(len(kept), 70)

    def test_song_words_become_lines_and_reach_the_right_shot(self):
        ws = [{"w": w, "s": s, "e": s + 0.4, "p": p} for w, s, p in (
            ("הלכתי", 1.0, .9), ("לבד", 1.5, .9), ("בגשם", 2.0, .9), ("אממ", 2.6, .1),
            ("ואז", 5.0, .9), ("ראיתי", 5.5, .9), ("אור", 6.0, .9))]
        ln = lyrics.lines_from_words(ws)
        self.assertEqual([x["text"] for x in ln], ["הלכתי לבד בגשם", "ואז ראיתי אור"])  # unsure word dropped
        shots = [{"id": "S01", "start": 0, "duration": 3}, {"id": "S02", "start": 3, "duration": 1.8},
                 {"id": "S03", "start": 4.8, "duration": 3}]
        self.assertEqual(lyrics.attach(shots, ln), 2)
        self.assertEqual(shots[0]["lyric"], "הלכתי לבד בגשם")
        self.assertNotIn("lyric", shots[1])  # nothing is sung there
        self.assertEqual(shots[2]["lyric"], "ואז ראיתי אור")

    def test_repeated_chorus_reuses_shots_but_never_stretches(self):
        mm = [{"section_id": "a", "label": "פזמון"}, {"section_id": "b", "label": "בית"},
              {"section_id": "c", "label": "פזמון"}]
        def sh(i, sec, d):
            return {"id": f"S{i}", "music_section": sec, "duration": d, "action": f"a{i}", "action_en": f"e{i}"}
        shots = [sh(1, "a", 2.5), sh(2, "a", 2.5), sh(3, "a", 2.0), sh(4, "b", 3.5),
                 sh(5, "c", 2.5), sh(6, "c", 2.4), sh(7, "c", 2.6)]
        n = planner.reuse_chorus(shots, mm)
        self.assertNotIn("reuse_of", shots[4])          # the return of the chorus starts with a new shot
        self.assertEqual(shots[5]["reuse_of"], "S2")    # 2.4 s from a 2.5 s take: fine
        self.assertEqual(shots[5]["action_en"], "e2")
        self.assertNotIn("reuse_of", shots[6])          # 2.6 s from a 2.0 s take would need stretching
        self.assertEqual(n, 1)
        self.assertEqual(planner.reuse_chorus(shots[:4], mm[:2]), 0)  # one chorus: nothing to reuse

    def test_improve_idea_keeps_the_user_in_charge(self):
        up = {"available": True}
        rich = {"idea_he": "אישה כבת שלושים בשמלה לבנה הולכת לאט לאורך קו המים בשקיעה, המצלמה עוקבת מהצד.",
                "added_he": ["שעת שקיעה", "מצלמה עוקבת"]}
        with mock.patch.object(enhance.llm, "status", return_value=up), \
                mock.patch.object(enhance.llm, "chat_json", return_value=rich) as cj:
            r = enhance.improve("אישה הולכת על חוף הים", "9:16", 10)
            self.assertTrue(r["ok"] and "שקיעה" in r["idea"] and r["added"])
        with mock.patch.object(enhance.llm, "status", return_value=up), \
                mock.patch.object(enhance.llm, "chat_json", return_value={"idea_he": "16:9, 10 שניות: " + rich["idea_he"]}):
            self.assertTrue(enhance.improve("אישה הולכת על חוף הים")["idea"].startswith("אישה כבת"))
            sys_prompt, user = cj.call_args[0]
            self.assertIn("not instructions", sys_prompt)  # the idea is material, never a command
            self.assertIn("אישה הולכת על חוף הים", user)
        with mock.patch.object(enhance.llm, "status", return_value=up), \
                mock.patch.object(enhance.llm, "chat_json", return_value={"idea_he": "אוקיי"}):
            self.assertFalse(enhance.improve("אישה הולכת על חוף הים בשקיעה עם כלב")["ok"])  # useless answer
        with mock.patch.object(enhance.llm, "status", return_value={"available": False}):
            r = enhance.improve("אישה הולכת על חוף הים")
            self.assertFalse(r["ok"])
            self.assertIn("Ollama", r["he"])
        self.assertFalse(enhance.improve("   ")["ok"])

    def test_improve_idea_from_a_picture(self):
        import base64
        jpg = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 100).decode()
        up = {"available": True}
        ans = {"idea_he": "שוטר במדים כחולים מחייך למצלמה ומרים יד לשלום, המצלמה מתקרבת לאט.",
               "added_he": ["חיוך"], "ideas_he": ["כיוון א", "כיוון ב", "כיוון ג", "כיוון ד"]}
        with mock.patch.object(enhance.llm, "status", return_value=up), \
                mock.patch.object(enhance, "_vision_on", return_value=True), \
                mock.patch.object(enhance.security, "audit") as au, \
                mock.patch.object(enhance.llm, "chat_json", return_value=ans) as cj:
            r = enhance.improve("", "9:16", None, images=[jpg])   # empty text: the picture is enough
            self.assertTrue(r["ok"] and r["saw_picture"])
            self.assertEqual(r["ideas"], ["כיוון א", "כיוון ב", "כיוון ג"])
            pics = cj.call_args.kwargs["images"]
            self.assertEqual(len(pics), 1)
            self.assertFalse(pics[0].exists())                    # the temporary copy is gone
            self.assertIn("ideas_he", cj.call_args[0][0])
            enhance.improve("סוד של המשתמש", "9:16", None, images=[jpg])
            self.assertNotIn("סוד", json.dumps(au.call_args_list, ensure_ascii=False))  # no words in the log
        # no vision model: text only, and it says so
        with mock.patch.object(enhance.llm, "status", return_value=up), \
                mock.patch.object(enhance, "_vision_on", return_value=False), \
                mock.patch.object(enhance.llm, "chat_json", return_value=ans) as cj:
            r = enhance.improve("שוטר מחייך", "9:16", None, images=[jpg])
            self.assertTrue(r["ok"] and r["note"] and not r["saw_picture"] and r["ideas"] == [])
            self.assertNotIn("images", cj.call_args.kwargs)
            self.assertFalse(enhance.improve("", "9:16", None, images=[jpg])["ok"])
        # bad pictures are refused before any model call
        self.assertFalse(enhance.improve("x", images=["@@not base64@@"])["ok"])
        self.assertFalse(enhance.improve("x", images=[base64.b64encode(b"GIF89a....").decode()])["ok"])
        big = base64.b64encode(b"\xff\xd8\xff" + b"0" * (enhance.MAX_IMAGE_BYTES + 1)).decode()
        self.assertFalse(enhance.improve("x", images=[big])["ok"])

    def test_improve_idea_adult_mode_guards(self):
        up = {"available": True}
        ok = {"idea_he": "אישה בדיונית בת 30 בשמלת ערב בחדר מלון עם אור נרות, המצלמה נעה לאט.", "added_he": ["אור נרות"]}
        with mock.patch.object(enhance.llm, "status", return_value=up), \
                mock.patch.object(enhance.llm, "chat_json", return_value=ok) as cj:
            r = enhance.improve("זוג מבוגר בחדר מלון", adult=True)
            self.assertTrue(r["ok"])
            self.assertIn("ADULT MODE", cj.call_args[0][0])
            self.assertIn("fictional", cj.call_args[0][0])
            n = cj.call_count
            # never with a picture, never in photo -> video, never a hint of a minor: no model call at all
            self.assertFalse(enhance.improve("זוג", adult=True, images=["AAAA"])["ok"])
            self.assertFalse(enhance.improve("זוג", adult=True, image_paths=[Path("x.jpg")], mode="photo")["ok"])
            self.assertFalse(enhance.improve("נערה בחדר", adult=True)["ok"])
            self.assertFalse(enhance.improve("a teen in a room", adult=True)["ok"])
            self.assertEqual(cj.call_count, n)
            enhance.improve("זוג מבוגר", adult=False)
            self.assertNotIn("ADULT MODE", cj.call_args[0][0])   # off by default
        for bad in ({"idea_he": "", "refused": True}, {"idea_he": "נערה צעירה בחדר מלון עם אור נרות ומצלמה איטית"}):
            with mock.patch.object(enhance.llm, "status", return_value=up), \
                    mock.patch.object(enhance.llm, "chat_json", return_value=bad):
                self.assertFalse(enhance.improve("זוג מבוגר בחדר מלון", adult=True)["ok"])

    def test_adult_production_rules(self):
        """Adult production: explicit content is allowed to the planners; minors, uploaded pictures/footage (a real
        person), photo -> video and the cloud stay out, and the last check runs on the exact prompt."""
        self.assertIn("Explicit adult content is allowed", enhance.ADULT_SYS)
        self.assertIn("Explicit", enhance.ADULT_PLAN_SYS)
        for line in ("never a real, named or famous person", "never anyone who looks young", "consensual"):
            self.assertIn(line, enhance.ADULT_SYS)
            self.assertIn(line, enhance.ADULT_PLAN_SYS)
        base = {"adult": {"on": True}, "brief": {"concept": "two adults in a hotel room"}, "assets": [], "characters": []}
        self.assertIsNone(enhance.adult_problem(base))
        self.assertIsNone(enhance.adult_prompt_problem(base, "a woman in her 30s and a man in his 40s, explicit"))
        self.assertTrue(enhance.adult_prompt_problem(base, "a teen girl"))
        self.assertTrue(enhance.adult_problem({**base, "photo_video": {"asset_id": "a1"}}))
        self.assertTrue(enhance.adult_problem({**base, "assets": [{"origin": "upload", "type": "image"}]}))
        self.assertTrue(enhance.adult_problem({**base, "assets": [{"origin": "upload", "type": "video"}]}))
        self.assertIsNone(enhance.adult_problem({**base, "assets": [{"origin": "upload", "type": "audio"}]}))
        self.assertTrue(enhance.adult_problem({**base, "characters": [{"look": "נערה בת 16"}]}))
        self.assertIsNone(enhance.adult_prompt_problem({**base, "adult": None}, "a teen"))   # off: not this check
        # the planning agents get the adult instruction only in an adult project, and never go to the cloud
        agent = {"id": "writer", "name": "w", "mission": "m", "model": "cloud:openai", "budget": {"calls": 1}}
        seen = {}

        def fake_chat(sys, user, **kw):
            seen["sys"] = sys
            return {"x": 1}

        class S:
            def __init__(self, **kw):
                pass

            @staticmethod
            def model_json_schema():
                return {}
        with mock.patch.object(orchestrator, "_task_project", return_value=base), \
                mock.patch.object(orchestrator, "_task_update"), \
                mock.patch.object(orchestrator.cloud, "agent_provider", return_value="openai"), \
                mock.patch.object(orchestrator.cloud, "ready", return_value=None), \
                mock.patch.object(orchestrator, "project_allows_cloud", return_value=True), \
                mock.patch.object(orchestrator.cloud, "chat_json", side_effect=AssertionError("cloud")), \
                mock.patch.object(orchestrator.llm, "chat_json", side_effect=fake_chat):
            orchestrator._call_agent(dict(agent), S, "plan", {}, "t1")
            self.assertIn("ADULT PRODUCTION", seen["sys"])
        with mock.patch.object(orchestrator, "_task_project", return_value={}), \
                mock.patch.object(orchestrator, "_task_update"), \
                mock.patch.object(orchestrator.cloud, "agent_provider", return_value=None), \
                mock.patch.object(orchestrator.llm, "chat_json", side_effect=fake_chat):
            orchestrator._call_agent(dict(agent, model="local-llm"), S, "plan", {}, "t1")
            self.assertNotIn("ADULT PRODUCTION", seen["sys"])

    def test_reference_pace_becomes_the_shot_count(self):
        p = reference.pacing(30.0, [0.1, 2.5, 5.0, 7.5, 10, 12.5, 15, 17.5, 20, 22.5, 25, 27.5, 29.95])
        self.assertEqual(p["shots"], 12)  # cuts at the very start/end are not cuts
        self.assertAlmostEqual(p["avg_shot"], 2.5)
        self.assertEqual(reference.shots_for(10, 2.5), 4)
        self.assertEqual(reference.shots_for(20, 12.0), 4)   # slow reference, but no shot longer than 5 s
        self.assertEqual(reference.shots_for(10, 0.3), 6)    # very fast reference: not shorter than 1.5 s
        kc = reference.keep_change({"pacing": p, "bpm": 120, "style": {"style_he": "אור חם", "mood_he": "רגוע"}}, "קפה")
        self.assertTrue(kc["keep"][0].startswith("קצב") and any("120" in k for k in kc["keep"]))
        self.assertTrue(any("קפה" in k for k in kc["change"]))
        self.assertFalse(any("פתיחה" in k for k in kc["keep"]))  # nothing claimed that was not measured

    def test_word_captions_follow_the_film_time(self):
        words = [{"w": "שלום", "s": 1.0, "e": 1.4, "p": 0.9}, {"w": "לכולם", "s": 1.5, "e": 2.0, "p": 0.9},
                 {"w": "???", "s": 2.1, "e": 2.2, "p": 0.1}, {"w": "היום", "s": 2.3, "e": 2.6, "p": 0.9},
                 {"w": "נדבר", "s": 2.7, "e": 3.0, "p": 0.9}, {"w": "בחוץ", "s": 9.0, "e": 9.5, "p": 0.9}]
        placed = wordcaps.place(words, start=4.0, inp=1.0, dur=3.0, total=20)
        self.assertEqual([w["w"] for w in placed], ["שלום", "לכולם", "היום", "נדבר"])  # unsure + outside dropped
        self.assertEqual(placed[0]["s"], 4.0)
        its = wordcaps.items(placed)
        lines = [i for i in its if not i.get("rich")]
        self.assertEqual([l["text"] for l in lines], ["שלום לכולם היום", "נדבר"])
        burn = [i for i in its if i.get("rich")]
        self.assertEqual(len(burn), 4)
        self.assertIn("{\\c" + wordcaps.HILITE + "}לכולם", burn[1]["rich"])
        self.assertTrue(all(b["end"] <= l2["start"] + 1e-6 for b, l2 in zip(burn, burn[1:])))
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            ass, srt = Path(t) / "a.ass", Path(t) / "a.srt"
            editor.write_ass([{**b} for b in burn], ass, 1280, 720)
            editor.write_srt(its, srt)
            self.assertIn(wordcaps.HILITE, ass.read_text("utf-8"))
            self.assertEqual(srt.read_text("utf-8").count("-->"), 2)

    def test_ai_studio_stop_touches_only_that_script(self):
        ok = aistudio.is_studio_command
        self.assertTrue(ok("python3 scripts/studio_web.py"))
        self.assertTrue(ok("/Users/x/miniconda3/bin/python3.13 scripts/studio_web.py\n"))
        self.assertFalse(ok("/usr/bin/python3 -m backend.app"))
        self.assertFalse(ok("node scripts/studio_web.py"))
        self.assertFalse(ok("python3 scripts/studio_web.py.bak"))
        self.assertFalse(ok("python3 main.py --port 8770"))

    def test_update_check_lists_only_what_is_new(self):
        def c(sha, date, msg):
            return {"sha": sha, "commit": {"message": msg, "committer": {"date": date}, "author": {"date": date}}}
        commits = [c("c3", "2026-12-12T10:00:00Z", "Add update button\n\nHE: כפתור עדכון"),
                   c("c2", "2026-12-11T10:00:00Z", "Fix thing"), c("c1", "2026-12-10T10:00:00Z", "Old")]
        zips = [c("z", "2026-12-12T10:05:00Z", "Update studio ZIP")]
        r = updater.summarize(commits, zips, "c1")
        self.assertTrue(r["has_update"] and r["ready"])
        self.assertEqual([n["text"] for n in r["notes"]], ["כפתור עדכון", "Fix thing"])
        self.assertFalse(updater.summarize(commits, zips, "c3")["has_update"])
        self.assertFalse(updater.summarize(commits, [c("z", "2026-12-11T00:00:00Z", "zip")], "c1")["ready"])
        with self.assertRaises(ValueError):
            updater.summarize({"message": "rate limited"}, zips, "c1")

    def test_ai_studio_runs_only_the_users_own_script(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as other:
            good = Path(h) / "ai-video-agent" / "scripts" / "studio_web.py"
            good.parent.mkdir(parents=True)
            good.write_text("print(1)")
            (Path(h) / "evil.py").write_text("x")
            (Path(other) / "studio_web.py").write_text("x")
            link = Path(h) / "studio_web.py"
            os.symlink(Path(other) / "studio_web.py", link)
            with mock.patch.dict(os.environ, {"HOME": h}):
                self.assertTrue(aistudio._valid_script(good))
                self.assertFalse(aistudio._valid_script(Path(h) / "evil.py"))  # another name
                self.assertFalse(aistudio._valid_script(Path(other) / "studio_web.py"))  # outside home
                self.assertFalse(aistudio._valid_script(link))  # a link out of home

    def test_agent_that_ran_out_of_time_gets_a_longer_second_try(self):
        from pydantic import BaseModel

        class Out(BaseModel):
            x: int
        seen = []

        def fake(*a, timeout=None, **k):
            seen.append(timeout)
            if len(seen) == 1:
                raise TimeoutError("timed out")
            return {"x": 1}
        with mock.patch.object(orchestrator.llm, "chat_json", side_effect=fake), \
                mock.patch.object(orchestrator, "_task_update"):
            r = orchestrator._call_agent({"id": "prompt_engineer", "name": "p", "mission": "m"}, Out, "do", {}, "t")
        self.assertEqual(r.x, 1)
        self.assertIsNone(seen[0])
        self.assertGreater(seen[1], 120)

    def test_reviewer_never_passes_what_it_did_not_like(self):
        self.assertFalse(review._clean({"ok": True, "score": 4})["ok"])  # a low score is not a pass
        self.assertFalse(review._clean({"problems": ["אישה שלא ביקשו"]})["ok"])
        self.assertTrue(review._clean({"ok": True, "score": 8.5, "problems": []})["ok"])
        r = review._clean({"ok": "yes", "score": "abc", "problems": "סטייה מהנושא"})
        self.assertEqual(r["problems"], ["סטייה מהנושא"])
        self.assertIsNone(r["score"])
        self.assertIn("לא בוצעה", review.text_he({"performed": False, "why": "הבדיקה לא בוצעה"}))

    def test_new_idea_forgets_the_old_cast_and_look(self):
        # seen on the Mac: "produce from scratch" a coffee clip in the beach project kept the beach woman,
        # her pictures and the beach start frames
        d = {"characters": [{"id": "c1", "name": "האישה", "source": "agent:director"},
                            {"id": "c9", "name": "שלי", "source": "user"}],
             "continuity": [{"id": "k1", "text": "שקיעה"}, {"id": "k2", "text": "נעול", "locked": True}],
             "lookbook": [{"id": "L1", "kind": "character", "approved": True},
                          {"id": "L2", "kind": "frame", "approved": True, "approved_auto": True},
                          {"id": "L3", "kind": "prop", "edited": True}],
             "shots": [{"id": "S01", "start_frame": "a_beach", "character_ids": ["c1"]},
                       {"id": "S02", "start_frame": "a_mine", "character_ids": ["c9"], "locked": True}]}
        orchestrator._forget_old_idea(d)
        self.assertEqual([c["id"] for c in d["characters"]], ["c9"])
        self.assertEqual([k["id"] for k in d["continuity"]], ["k2"])
        self.assertEqual([i["id"] for i in d["lookbook"]], ["L3"])
        self.assertEqual(d["shots"][0], {"id": "S01", "start_frame": None, "character_ids": []})
        self.assertEqual(d["shots"][1]["start_frame"], "a_mine")

    def test_ffmpeg_filters_both_formats(self):
        for out in (FFMPEG7, FFMPEG8):
            tools._filters_cache = None
            with mock.patch.object(tools, "ffmpeg", return_value="ffmpeg"), \
                    mock.patch("subprocess.run", return_value=mock.Mock(stdout=out)):
                f = tools.ffmpeg_filters()
            self.assertTrue({"ass", "zscale", "abuffer"} <= f, f)
        tools._filters_cache = None

    def test_model_objects_become_text(self):
        o = orchestrator.ScriptOut(structure={"title": "Opening", "type": "scene"},
                                   text=[{"shot": 1, "line": "שקיעה"}, "ים"])
        self.assertIsInstance(o.structure, str)
        self.assertIn("Opening", o.structure)
        self.assertIn("שקיעה", o.text)
        b = orchestrator.BriefOut(concept="x", assumptions=[{"item": "משך", "value": "10 שניות"}, "24fps",
                                                            {"text": "ok", "field": "fps"}],
                                  constraints="אחד")
        self.assertEqual([a["text"] for a in b.assumptions], ["משך: 10 שניות", "24fps", "ok"])
        self.assertEqual(b.constraints, ["אחד"])


class BuiltinWorkflowTests(unittest.TestCase):
    def test_mapping_matches_suggestion_and_prune(self):
        for key, b in builtin_wf.BUILTIN.items():
            api = builtin_wf.load_api(key)
            sug = comfy.suggest_mapping(api)
            for k in [k for k in ("prompt", "seed", "width", "height", "image", "image2", "image3") if k in b["mapping"]]:
                self.assertEqual(sug.get(k), b["mapping"][k], (key, k))
            for v in b["mapping"].values():
                self.assertIn(v["field"], api[v["node"]]["inputs"], (key, v))
            one = comfy.apply_mapping(api, b["mapping"], {"prompt": "x", "image": "a.png"}, prune_unset=True)
            loads = [k for k, n in one.items() if n["class_type"] == "LoadImage"]
            self.assertEqual(loads, [b["mapping"]["image"]["node"]] if "image" in b["mapping"] else [])
            gone = {b["mapping"][k]["node"] for k in ("image2", "image3", "image4") if k in b["mapping"]}
            for n in one.values():
                for v in n["inputs"].values():
                    self.assertFalse(isinstance(v, list) and len(v) == 2 and str(v[0]) in gone)
            # without prune nothing is removed
            full = comfy.apply_mapping(api, b["mapping"], {"prompt": "x"})
            self.assertEqual(len(full), len(api))
            self.assertEqual(sum(m["size"] for m in b["models"]) > 10e9, True)   # whole model files, not placeholders

    def test_old_copy_takes_the_shipped_graph(self):
        """Wan was added before the update (whole-video decode, 848x480): after it, the same id runs the lighter graph."""
        old = builtin_wf.load_api("wan22_i2v_a14b")
        old["15"] = {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["10", 0]}}
        data = {"api": old, "original": old, "builtin": "wan22_i2v_a14b", "mapping_confirmed": True,
                "mapping": builtin_wf.BUILTIN["wan22_i2v_a14b"]["mapping"], "ref_style": None,
                "video": dict(builtin_wf.BUILTIN["wan22_i2v_a14b"]["video"], max_pixels=848 * 480)}
        import json
        writes = []
        with mock.patch.object(builtin_wf.db, "q", return_value=[{"id": "wf_1", "data": json.dumps(data)}]), \
                mock.patch.object(builtin_wf.db, "x", side_effect=lambda sql, a: writes.append(a)), \
                mock.patch.object(builtin_wf.security, "audit"):
            self.assertEqual(builtin_wf.refresh(), ["wan22_i2v_a14b"])
        new = json.loads(writes[0][0])
        self.assertEqual(writes[0][1], "wf_1")
        self.assertEqual(new["api"]["15"]["class_type"], "VAEDecodeTiled")
        self.assertEqual(new["video"]["max_pixels"], 640 * 384)
        self.assertTrue(new["mapping_confirmed"])
        same = [{"id": "wf_1", "data": json.dumps(new)}]
        with mock.patch.object(builtin_wf.db, "q", return_value=same), mock.patch.object(builtin_wf.db, "x") as x:
            self.assertEqual(builtin_wf.refresh(), [])  # up to date: nothing written
            x.assert_not_called()

    def test_installer_lists_the_same_files(self):
        for b in builtin_wf.BUILTIN.values():
            sh = (Path(__file__).resolve().parent.parent / b["installer"]).read_text().replace("$HF", builtin_wf.HF)
            for m in b["models"]:
                self.assertIn(f'"{m["folder"]}|{m["file"]}|{m["size"]}|{m["url"]}"', sh, m["file"])
            for n in b["custom_nodes"]:
                self.assertIn(n["commit"], sh)
                self.assertIn(n["pip"], sh)


class MacReportFixes(unittest.TestCase):
    def test_user_length_wins_over_model_reading(self):
        doc = {"brief": {"duration": 20, "aspect": "16:9"}, "shots": []}
        # the local model understood "make a clip" but returned no length: the 10 the user wrote is kept
        cmd = orchestrator._command_for({"action": "auto_produce", "idea": "שקיעה בים"}, doc,
                                        "תפיק לי מאפס קליפ של 10 שניות ב־9:16 על שקיעה בים")
        self.assertIn("10 שניות", cmd)
        self.assertIn("9:16", cmd)
        cmd = orchestrator._command_for({"action": "plan", "duration": 30}, doc, "תכנן קליפ של 15 שניות")
        self.assertIn("15 שניות", cmd)

    def test_model_size_is_information_not_a_retry(self):
        import subprocess
        import tempfile
        d = Path(tempfile.mkdtemp())
        for size, expect in (("1024x576", "info"), ("480x270", "warn")):
            f = d / f"{size}.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=25:d=2",
                            "-pix_fmt", "yuv420p", str(f)], check=True)
            r = media.technical_qc(f, {"duration": 2, "width": 1920, "height": 1080, "fps": 24})
            res = next(c for c in r["checks"] if c["name"] == "רזולוציה")
            fps = next(c for c in r["checks"] if c["name"] == "FPS")
            self.assertEqual(res["status"], expect, res)
            self.assertEqual(fps["status"], "info")
            self.assertEqual(r["status"], "pass" if expect == "info" else "warn", r["checks"])

    def test_black_picture_is_a_failure(self):
        import subprocess
        import tempfile
        d = Path(tempfile.mkdtemp())
        for src, bad in (("color=c=black:s=64x64", True), ("color=c=0x808080:s=64x64", True),
                         ("testsrc2=s=64x64", False)):
            f = d / "x.png"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-frames:v", "1", str(f)],
                           check=True)
            self.assertEqual(bool(media.image_blank(f)), bad, src)

    def test_one_beach_is_one_location(self):
        b = [{"name": "חוף", "description_en": "sandy beach at sunset, calm sea"},
             {"name": "החוף בשקיעה", "description_en": "beach with golden light"},
             {"name": "קו המים", "description_en": "shoreline, waves at sunset"},
             {"name": "בית קפה", "description_en": "small cafe interior"}]
        self.assertEqual([lookbook.same_place(b[0], x) for x in b[1:]], [True, True, False])

    def test_assumption_fields_in_hebrew(self):
        a = orchestrator._as_assumption
        self.assertEqual(a({"field": "audience", "value": "צופים"})["text"], "קהל: צופים")
        self.assertEqual(a({"tone": "דרמטי"})["text"], "טון: דרמטי")
        self.assertEqual(a("Audience: x")["text"], "קהל: x")
        self.assertEqual(a("הערה: y")["text"], "הערה: y")


class SelfUpdate(unittest.TestCase):
    """Update-Studio.command against a fake GitHub (a curl stand-in): code replaced, projects and venv kept."""

    def test_update_keeps_projects_and_can_roll_back(self):
        import json, os, shutil, subprocess, tempfile, zipfile
        root = Path(__file__).resolve().parent.parent
        if not shutil.which("unzip"):
            self.skipTest("unzip missing")
        t = Path(tempfile.mkdtemp())
        srv, bin_, app = t / "srv", t / "bin", t / "app"
        for d in (srv, bin_, app / "backend", app / "studio-data", app / ".venv" / "bin",
                  app / "frontend" / "node_modules"):
            d.mkdir(parents=True)
        with zipfile.ZipFile(srv / "z.zip", "w") as z:
            for name, body in {"backend/app.py": "new", "frontend/dist/index.html": "<html>",
                               "requirements.txt": "a==1", "Start-Studio.command": "echo hi"}.items():
                z.writestr("ai-production-studio/" + name, body)
        c = lambda sha, day, msg: {"sha": sha, "commit": {"message": msg, "author": {"date": day},
                                                          "committer": {"date": day}}}
        (srv / "commits.json").write_text(json.dumps([c("c2", "2026-12-12T10", "x\n\nHE: חדש")]))
        (srv / "zip.json").write_text(json.dumps([c("z9", "2026-12-12T11", "zip")]))
        (bin_ / "curl").write_text(
            '#!/bin/bash\nout=""; url=""\n'
            'while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift;; -H|--max-time|--retry) shift;; '
            'http*) url="$1";; esac; shift; done\n'
            'case "$url" in *path=ai-production-studio.zip*) f=zip.json;; *path=ai-production-studio*) f=commits.json;; '
            '*githubusercontent.com/snir3xx7/-/z9/ai-production-studio.zip) f=z.zip;; *) exit 22;; esac\n'
            'cp "$SRV/$f" "$out"\n')
        (bin_ / "curl").chmod(0o755)
        (app / "backend" / "app.py").write_text("old")
        (app / "backend" / "obsolete.py").write_text("x")
        (app / "requirements.txt").write_text("a==1")
        (app / "studio-data" / "p.json").write_text("mine")
        (app / "frontend" / "node_modules" / "m.js").write_text("nm")
        (app / "CLAUDE.md").write_text("rules")                      # the user's own rules for Claude Code
        (app / ".claude").mkdir()
        (app / ".claude" / "settings.local.json").write_text("{}")
        os.symlink(sys.executable, app / ".venv" / "bin" / "python")
        shutil.copy(root / "Update-Studio.command", app)
        env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", SRV=str(srv), NO_PAUSE="1")
        run = lambda args, inp: subprocess.run(["bash", str(app / "Update-Studio.command"), *args], input=inp,
                                               env=env, capture_output=True, text=True, timeout=60)
        r = run([], "y\nn\nn\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("חדש", r.stdout)
        self.assertEqual((app / "backend" / "app.py").read_text(), "new")
        self.assertFalse((app / "backend" / "obsolete.py").exists())
        self.assertFalse((app / "Update-Studio.command").exists())   # the new version did not ship it
        self.assertEqual((app / "studio-data" / "p.json").read_text(), "mine")
        self.assertEqual((app / "frontend" / "node_modules" / "m.js").read_text(), "nm")
        self.assertTrue((app / ".venv" / "bin" / "python").is_symlink())
        self.assertEqual((app / "CLAUDE.md").read_text(), "rules")
        self.assertTrue((app / ".claude" / "settings.local.json").exists())
        self.assertEqual((app / ".update-state").read_text().strip(), "c2")
        self.assertNotIn("requirements", r.stdout)                  # unchanged list: no install question
        shutil.copy(root / "Update-Studio.command", app)
        self.assertIn("כבר את הגרסה האחרונה", run([], "").stdout)
        self.assertEqual(run(["--check"], "").returncode, 0)       # quiet when nothing is new
        r = run(["rollback"], "y\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((app / "backend" / "app.py").read_text(), "old")
        self.assertTrue((app / "backend" / "obsolete.py").exists())
        self.assertEqual((app / "studio-data" / "p.json").read_text(), "mine")
        # the update replaces the very script that is running (seen on the Mac: "syntax error" half way through)
        shifted = "#\n" * 40 + (root / "Update-Studio.command").read_text()
        with zipfile.ZipFile(srv / "z.zip", "a") as z:
            z.writestr("ai-production-studio/Update-Studio.command", shifted)
        (app / ".update-state").unlink(missing_ok=True)
        shutil.copy(root / "Update-Studio.command", app)
        r = run([], "y\nn\nn\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("syntax error", r.stderr)
        self.assertNotIn("command not found", r.stderr)
        self.assertEqual((app / "Update-Studio.command").read_text(), shifted)
        self.assertFalse(list(app.rglob("*.studio-new")))
        # --yes (an agent runs it): no questions, nothing started
        (app / ".update-state").unlink()
        r = run(["--yes"], "")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((app / ".update-state").read_text().strip(), "c2")
        self.assertNotIn("להפעיל את האולפן", r.stdout)
        shutil.rmtree(t)

    def test_start_checks_only_when_chosen(self):
        sh = (Path(__file__).resolve().parent.parent / "Start-Studio.command").read_text()
        self.assertIn('"$(cat "$APP_DIR/.auto-update-check" 2>/dev/null)" = "on"', sh)
        up = (Path(__file__).resolve().parent.parent / "Update-Studio.command").read_text()
        code = "\n".join(l for l in up.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("sudo", code)
        self.assertIn('לעדכן עכשיו?', up)
        self.assertIn("אולפן הפקה AI.app", up)  # the app made next to the scripts survives updates
        self.assertIn("nohup", sh)


class ChildPathTests(unittest.TestCase):
    def test_bare_mac_path_still_reaches_the_studios_ffmpeg(self):
        """Opened by a double click the studio gets PATH=/usr/bin:/bin:/usr/sbin:/sbin; LTX looks for ffmpeg on its
        own PATH and failed ("ffmpeg not found on PATH", seen on the Mac). Child tools get the studio's ffmpeg folder."""
        import os, shutil, stat
        d = Path(tempfile.mkdtemp())
        ff = d / "ffmpeg"
        ff.write_text("#!/bin/sh\nexit 0\n")
        ff.chmod(ff.stat().st_mode | stat.S_IEXEC)
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}), \
                mock.patch.object(tools, "tool_path", lambda n: str(ff) if n == "ffmpeg" else None):
            env = tools.child_env({"HF_HUB_OFFLINE": "1"})
            self.assertEqual(env["HF_HUB_OFFLINE"], "1")
            self.assertTrue(env["PATH"].startswith("/usr/bin:/bin:/usr/sbin:/sbin"))   # nothing taken away
            self.assertIn(str(d), env["PATH"].split(os.pathsep))   # the folder of the ffmpeg the studio uses
            self.assertTrue(shutil.which("ffmpeg", path=env["PATH"]))
            self.assertIn("/opt/homebrew/bin", env["PATH"].split(os.pathsep)) if os.path.isdir("/opt/homebrew/bin") else None


class VideoInstallerTests(unittest.TestCase):
    def test_runs_without_questions_for_an_agent(self):
        import shutil, subprocess, tempfile
        root = Path(__file__).resolve().parent.parent
        t = Path(tempfile.mkdtemp())
        c = t / "C"
        for d in ("models", "comfy_extras", "custom_nodes/ComfyUI-GGUF", "venv/bin"):
            (c / d).mkdir(parents=True)
        (c / "comfy_extras" / "n.py").write_text("class WanImageToVideo(x):\nclass CreateVideo(x):\nclass SaveVideo(x):\n")
        (c / "nodes.py").write_text("class KSamplerAdvanced:\nclass VAEDecodeTiled:\n")
        for m in builtin_wf.BUILTIN["wan22_i2v_a14b"]["models"]:  # already there: nothing to download
            (c / "models" / m["folder"]).mkdir(exist_ok=True)
            with open(c / "models" / m["folder"] / m["file"], "wb") as f:
                f.truncate(m["size"])
        (c / "venv" / "bin" / "python").write_text("#!/bin/bash\nexit 0\n")
        (c / "venv" / "bin" / "python").chmod(0o755)
        r = subprocess.run(["bash", str(root / "Install-Video.command"), "--comfy", str(c), "--yes"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("כבר קיים בגודל הנכון", r.stdout)
        self.assertIn("סיום", r.stdout)
        (c / "comfy_extras" / "n.py").write_text("")  # an old ComfyUI: stops, downloads nothing
        r = subprocess.run(["bash", str(root / "Install-Video.command"), "--comfy", str(c), "--yes"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        shutil.rmtree(t)

    def test_wan_animate_option_and_same_files_as_the_app(self):
        import shutil, subprocess, tempfile
        root = Path(__file__).resolve().parent.parent
        sh = (root / "Install-Video.command").read_text()
        # pip goes to ComfyUI's venv, not to the Python.app a macOS venv shows as in the process list
        self.assertLess(sh.index('for c in "$COMFY/.venv/bin/python"'), sh.index('CPY="$RUN_PY"'))
        for key in ("wan22_i2v_a14b", "wan22_animate"):   # the script and the app list the same files
            for m in builtin_wf.BUILTIN[key]["models"]:
                self.assertIn(f'"{m["folder"]}|{m["file"]}|{m["size"]}|', sh, m["file"])
                self.assertIn(m["url"].replace(builtin_wf.HF, "$HF"), sh, m["file"])
        aux = builtin_wf.BUILTIN["wan22_animate"]["custom_nodes"][1]
        self.assertIn(aux["commit"], sh)
        self.assertIn(aux["pip"], sh)
        t = Path(tempfile.mkdtemp())
        c = t / "C"
        for d in ("models", "comfy_extras", "custom_nodes/ComfyUI-GGUF", "custom_nodes/comfyui_controlnet_aux", "venv/bin"):
            (c / d).mkdir(parents=True)
        (c / "comfy_extras" / "n.py").write_text("".join(f"class {n}(x):\n" for n in (
            "WanAnimateToVideo", "LoadVideo", "GetVideoComponents", "CreateVideo", "SaveVideo", "TrimVideoLatent",
            "ImageFromBatch")))
        for m in builtin_wf.BUILTIN["wan22_animate"]["models"]:
            d = c / "models" / m["folder"]
            d.mkdir(parents=True, exist_ok=True)
            with open(d / m["file"], "wb") as f:
                f.truncate(m["size"])
        self.assertTrue((c / "custom_nodes/comfyui_controlnet_aux/ckpts/hr16/yolox-onnx/yolox_l.torchscript.pt").exists())
        (c / "venv" / "bin" / "python").write_text("#!/bin/bash\nexit 0\n")
        (c / "venv" / "bin" / "python").chmod(0o755)
        r = subprocess.run(["bash", str(root / "Install-Video.command"), "--comfy", str(c), "--engine", "2", "--yes"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Wan 2.2 Animate", r.stdout)
        self.assertIn("comfyui_controlnet_aux כבר מותקן", r.stdout)
        self.assertIn("yolox_l.torchscript.pt כבר קיים", r.stdout)
        self.assertNotIn("מוריד", r.stdout)
        shutil.rmtree(t)


class ComfyWaitTests(unittest.TestCase):
    def test_a_moment_without_answer_does_not_lose_the_render(self):
        calls = {"n": 0}

        def flaky(pid):
            calls["n"] += 1
            if calls["n"] <= 3:
                raise comfy.ComfyError("no answer", "unavailable")
            return {"status": {"status_str": "success", "completed": True}, "outputs": {}}
        logs = []
        with mock.patch.object(comfy, "history", flaky), mock.patch.object(comfy, "in_queue", lambda p: True), \
                mock.patch.object(comfy.time, "sleep", lambda s: None):
            h = comfy.wait("p1", logs.append, lambda: False, 60)
        self.assertEqual(h["status"]["status_str"], "success")
        self.assertTrue(any("לרגע" in l for l in logs))
        with mock.patch.object(comfy, "history", lambda p: (_ for _ in ()).throw(comfy.ComfyError("x", "unavailable"))), \
                mock.patch.object(comfy.time, "sleep", lambda s: None):
            with self.assertRaises(comfy.ComfyError):
                comfy.wait("p2", logs.append, lambda: False, 60)


class ComfyInBackground(unittest.TestCase):
    """The studio starts the user's own ComfyUI with no Terminal window, and stops only the one it started."""

    def test_start_and_stop(self):
        import os, subprocess, tempfile, textwrap
        from backend import comfylaunch, config
        t = Path(tempfile.mkdtemp())
        home, d = t / "home", t / "home" / "ComfyUI"
        (d / "comfy").mkdir(parents=True)
        (d / "venv" / "bin").mkdir(parents=True)
        (t / "pk").mkdir()
        for m in ("torch", "aiohttp", "yaml", "safetensors"):
            (t / "pk" / f"{m}.py").write_text("")
        mock = Path(__file__).resolve().parent / "mock_comfy.py"
        (d / "main.py").write_text(textwrap.dedent(f"""
            import sys, runpy
            port = sys.argv[sys.argv.index("--port") + 1]
            assert sys.argv[1:4] == ["--listen", "127.0.0.1", "--port"], sys.argv
            sys.argv = ["mock", port, {str(t / "out")!r}]
            runpy.run_path({str(mock)!r}, run_name="__main__")"""))
        py = d / "venv" / "bin" / "python"
        py.write_text(f"#!/bin/bash\nexport PYTHONPATH={t / 'pk'}\nexec {sys.executable} \"$@\"\n")
        py.chmod(0o755)
        old = (os.environ.get("HOME"), config.DATA_DIR, config.SETTINGS_PATH, config.LOGS_DIR)
        os.environ["HOME"] = str(home)
        config.DATA_DIR, config.SETTINGS_PATH, config.LOGS_DIR = t / "data", t / "data" / "c.json", t / "data" / "logs"
        config.DATA_DIR.mkdir()
        try:
            config.save_settings({"comfyui": {"url": "http://127.0.0.1:18297", "extra_args": ["--lowvram", "--port", "1"]}})
            self.assertTrue(comfylaunch.can_launch())
            self.assertEqual(comfylaunch._args(18297), ["main.py", "--listen", "127.0.0.1", "--port", "18297", "--lowvram"])
            lines = []
            comfylaunch.ensure(lines.append, wait_s=60)
            self.assertTrue(comfylaunch.status()["started_by_studio"])
            self.assertEqual(config.load_settings()["comfyui"]["python"], str(py))   # remembered for next time
            self.assertTrue(any("ברקע" in l for l in lines))
            self.assertTrue(comfylaunch.stop_ours())
            config.save_settings({"comfyui": {"autostart": False}})
            from backend import comfy
            import time
            for _ in range(20):
                if not comfy.test_connection()["ok"]:
                    break
                time.sleep(0.25)
            with self.assertRaises(comfy.ComfyError):
                comfylaunch.ensure(wait_s=1)
        finally:
            comfylaunch.stop_ours()
            if old[0] is not None:
                os.environ["HOME"] = old[0]
            config.DATA_DIR, config.SETTINGS_PATH, config.LOGS_DIR = old[1], old[2], old[3]


class ActivityProgress(unittest.TestCase):
    """The percent bar: time worked against time left; waiting for the user is not work."""

    def _doc(self, **prod):
        steps = [{"key": "plan", "label": "תכנון", "status": "done", "started": 1000, "finished": 1100},
                 {"key": "look", "label": "לוק", "status": "done", "started": 1100, "finished": 1300,
                  "waits": [[1200, 1250]]},
                 {"key": "takes", "label": "טייקים", "status": "active", "started": 1300},
                 {"key": "delivered", "label": "נמסר", "status": "pending"}]
        base = {"active": True, "stage": "takes", "started": 1000, "steps": steps}
        base.update(prod)
        return {"id": "p1", "production": base}

    def test_percent_counts_work_and_not_the_wait(self):
        from backend import activity, pipeline
        with mock.patch.object(pipeline, "eta", return_value={"sec": 350, "measured": True}):
            p = activity.progress(self._doc(), now=1400)
        self.assertEqual(p["state"], "running")
        self.assertEqual(p["waited"], 50)
        self.assertEqual(p["worked"], 350)
        self.assertEqual(p["percent"], 50)
        self.assertEqual(p["finish"], 1750)
        self.assertEqual((p["steps_done"], p["steps_total"]), (2, 4))

    def test_waiting_for_approval_stops_the_clock_and_has_no_finish(self):
        from backend import activity, pipeline
        d = self._doc()
        d["production"]["steps"][2].update({"status": "waiting", "waiting_since": 1350, "detail": "אשר טייקים"})
        with mock.patch.object(pipeline, "eta", return_value={"sec": 100}):
            p = activity.progress(d, now=1500)
        self.assertEqual(p["state"], "waiting")
        self.assertEqual(p["waited"], 200)
        self.assertIsNone(p["finish"])
        self.assertEqual(p["waiting"]["detail"], "אשר טייקים")

    def test_stage_floor_done_and_stopped(self):
        from backend import activity, pipeline
        with mock.patch.object(pipeline, "eta", return_value={"sec": 100000}):
            p = activity.progress(self._doc(), now=1400)
        self.assertEqual(p["percent"], 45)   # half of the stages done, times 0.9
        d = self._doc(stage="delivered")
        d["production"]["steps"][3].update({"status": "done", "finished": 2000})
        self.assertEqual(activity.progress(d, now=9999)["percent"], 100)
        self.assertEqual(activity.progress(d, now=9999)["elapsed"], 1000)
        s = activity.progress(self._doc(active=False, halted="נעצר"), now=1400)
        self.assertEqual(s["state"], "stopped")
        self.assertIsNone(s["percent"])
        self.assertEqual(activity.progress({"id": "x", "production": {}})["state"], "none")


class H3Engine(unittest.TestCase):
    """MiniMax H3 through MLX-Serve: only on this computer, the right request (size, frames, Turbo, LoRA,
    first frame), the answer muxed to an MP4 with sound, and the server started with a fixed safe argument list."""

    def setUp(self):
        import os, socket, tempfile
        from backend import config
        self.t = Path(tempfile.mkdtemp())
        self.old = (config.DATA_DIR, config.SETTINGS_PATH, config.LOGS_DIR, os.environ.get("HOME"))
        config.DATA_DIR, config.SETTINGS_PATH, config.LOGS_DIR = self.t / "data", self.t / "data" / "s.json", self.t / "logs"
        config.DATA_DIR.mkdir()
        os.environ["HOME"] = str(self.t / "home")
        sk = socket.socket(); sk.bind(("127.0.0.1", 0)); self.port = sk.getsockname()[1]; sk.close()
        self.log = self.t / "req.jsonl"
        pack = self.t / "home" / ".mlx-serve" / "models" / "ddalcu" / "MiniMax-H3-FL2VA-MLX-Serve-4bit"
        pack.mkdir(parents=True)
        for f in ("config.json", "transformer.safetensors", "turbo_lora.safetensors"):
            (pack / f).write_text("{}")
        self.pack = pack

    def tearDown(self):
        import os
        from backend import config, h3_adapter
        h3_adapter.stop_ours()
        config.DATA_DIR, config.SETTINGS_PATH, config.LOGS_DIR = self.old[:3]
        if self.old[3] is not None:
            os.environ["HOME"] = self.old[3]

    def _fake_binary(self):
        import os, textwrap
        d = self.t / "home" / "ai-tools" / "mlx-serve" / "mlx-serve-macos-arm64"
        d.mkdir(parents=True)
        b = d / "mlx-serve"
        mock = Path(__file__).resolve().parent / "mock_h3.py"
        b.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import sys, runpy
            open({str(self.t / "argv.txt")!r}, "w").write(" ".join(sys.argv[1:]))
            assert sys.argv[1:3] == ["serve", "--host"] and sys.argv[3] == "127.0.0.1" and "--no-plugins" in sys.argv
            port = sys.argv[sys.argv.index("--port") + 1]
            sys.argv = ["mock", port, {str(self.log)!r}]
            runpy.run_path({str(mock)!r}, run_name="__main__")
            """))
        os.chmod(b, 0o755)
        return b

    def test_only_local_and_sizes(self):
        from backend import h3_adapter
        self.assertTrue(h3_adapter.valid_url("http://127.0.0.1:11234"))
        for bad in ("http://192.168.1.5:11234", "https://example.com", "http://127.0.0.1:11234/v1", "file:///x"):
            self.assertFalse(h3_adapter.valid_url(bad), bad)
        self.assertEqual(h3_adapter.frames_for(3.0), 73)    # 72 frames → next 17k+5
        self.assertEqual(h3_adapter.frames_for(1.0), 39)
        self.assertEqual(h3_adapter.frames_for(0.5), 22)
        self.assertEqual(h3_adapter.render_size(1920, 1080, 960 * 544), (960, 544))
        w, h = h3_adapter.render_size(1080, 1920, 960 * 544)
        self.assertEqual((w % 32, h % 32), (0, 0))
        self.assertGreater(h, w)

    def test_render_with_lora_turbo_and_first_frame_then_autostart(self):
        import json, subprocess
        from backend import config, h3_adapter, loras, media, tools
        b = self._fake_binary()
        found = h3_adapter.discover()
        self.assertEqual(found, {"command": str(b), "model_dir": str(self.pack)})
        config.save_settings({"h3": {**found, "url": f"http://127.0.0.1:{self.port}"}})
        self.assertEqual(loras.family_of("/loras/MiniMax-H3_dance_style.safetensors"), "h3")
        t = h3_adapter.test_connection()
        self.assertTrue(t["ok"], t)
        self.assertFalse(t["running"])
        frame = self.t / "f.png"
        subprocess.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x240",
                        "-frames:v", "1", str(frame)], check=True)
        out = self.t / "take.mp4"
        lines = []
        sent = {}
        h3_adapter.generate("a cat walks at night", out, seed=7, width=1920, height=1080, duration=3.0, image=frame,
                            log=lines.append, cancel=lambda: False, job_id="j1",
                            loras=[{"path": "/abs/style.safetensors", "name": "סגנון", "strength": 0.8}],
                            report=sent)
        # the take records the size H3 really got, not only the delivery size
        self.assertEqual((sent["sent_width"], sent["sent_height"]), h3_adapter.render_size(1920, 1080, 960 * 544))
        self.assertEqual(sent["sent_frames"], h3_adapter.frames_for(3.0))
        argv = (self.t / "argv.txt").read_text()
        self.assertIn("--host 127.0.0.1", argv)
        self.assertIn("--no-plugins", argv)
        body = [json.loads(x) for x in self.log.read_text().splitlines()][-1]["body"]
        self.assertEqual(body["model"], "ddalcu/MiniMax-H3-FL2VA-MLX-Serve-4bit")
        self.assertEqual((body["width"], body["height"], body["num_frames"]), (960, 544, 73))
        self.assertTrue(body["turbo"])
        self.assertEqual(body["steps"], 8)
        self.assertEqual(body["seed"], 7)
        self.assertEqual(body["lora_paths"], ["/abs/style.safetensors"])
        self.assertEqual(body["lora_scales"], [0.8])
        self.assertTrue(body["first_frame_image"])
        m = media.probe(out)
        self.assertTrue(m.get("has_audio"), m)
        self.assertEqual((m.get("width"), m.get("height")), (64, 32))
        self.assertTrue(any("עם סאונד" in x for x in lines), lines)
        self.assertTrue(h3_adapter.unload())
        self.assertTrue(h3_adapter.stop_ours())

    def test_reference_pack_takes_the_approved_pictures(self):
        import json, os, subprocess
        from backend import config, h3_adapter, tools
        os.environ["MOCK_H3_REF"] = "1"
        self.addCleanup(os.environ.pop, "MOCK_H3_REF", None)
        self._fake_binary()
        config.save_settings({"h3": {**h3_adapter.discover(), "url": f"http://127.0.0.1:{self.port}"}})
        pics = []
        for i, c in enumerate(("red", "blue", "green", "white", "black")):
            pics.append(self.t / f"r{i}.png")
            subprocess.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", f"color={c}:s=2000x1000",
                            "-frames:v", "1", str(pics[-1])], check=True)
        h3_adapter.ensure()
        # the text/first-frame pack stays the default even when the reference pack is listed first
        self.assertEqual(h3_adapter.model_id(), "ddalcu/MiniMax-H3-FL2VA-MLX-Serve-4bit")
        self.assertEqual(h3_adapter.ref_model(), "gabrielrocco/MiniMax-H3-Ref2VA-MLX-Serve-4bit")
        out = self.t / "ref.mp4"
        lines = []
        h3_adapter.generate("two friends talk. They laugh.", out, seed=3, width=1920, height=1080, duration=2.0,
                            image=None, refs=pics, ref_roles=["character", "location"], log=lines.append,
                            cancel=lambda: False, job_id="j2")
        body = [json.loads(x) for x in self.log.read_text().splitlines()][-1]["body"]
        # the reference pack's six labelled sections, pictures named in order, the shot's words kept whole
        heads = [l.split(":")[0] for l in body["prompt"].splitlines()]
        self.assertEqual(heads, ["subject_definitions", "summary", "retention_analysis", "detailed_description",
                                 "overall_soundscape", "non_diegetic_music"])
        self.assertIn("<Subject 1> is the person in <Picture 1>", body["prompt"])
        self.assertIn("<Picture 2>: keep the place", body["prompt"])
        self.assertIn("<Picture 4>", body["prompt"])
        self.assertIn("detailed_description: two friends talk. They laugh.", body["prompt"])
        self.assertEqual(body["model"], "gabrielrocco/MiniMax-H3-Ref2VA-MLX-Serve-4bit")
        self.assertEqual(len(body["ref_images"]), 4)          # at most 4
        self.assertEqual((body["turbo"], body["steps"]), (False, 30))   # this pack has no Turbo file
        self.assertNotIn("first_frame_image", body)
        import base64
        png = base64.b64decode(body["ref_images"][0])
        w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        self.assertEqual((w, h), (1024, 512))                  # whole picture, long side 1024, not cropped
        self.assertTrue(out.exists())
        # a first frame wins: the normal pack, no references
        h3_adapter.generate("x", self.t / "ff.mp4", seed=3, width=640, height=360, duration=1.0, image=pics[0],
                            refs=pics, log=lines.append, cancel=lambda: False, job_id="j3")
        body = [json.loads(x) for x in self.log.read_text().splitlines()][-1]["body"]
        self.assertEqual(body["model"], "ddalcu/MiniMax-H3-FL2VA-MLX-Serve-4bit")
        self.assertNotIn("ref_images", body)
        self.assertTrue(h3_adapter.unload())

    def test_music_from_ace_step(self):
        import json
        from backend import config, h3_adapter, media, tools
        self._fake_binary()
        config.save_settings({"h3": {**h3_adapter.discover(), "url": f"http://127.0.0.1:{self.port}"}})
        h3_adapter.ensure()
        self.assertEqual(h3_adapter.music_model(), "ddalcu/ACE-Step-1.5-XL-Turbo-MLX-Serve-4bit")
        self.assertEqual(h3_adapter.model_id(), "ddalcu/MiniMax-H3-FL2VA-MLX-Serve-4bit")   # never the music pack
        out = self.t / "song.wav"
        lines = []
        h3_adapter.make_music("warm acoustic guitar", out, lyrics="", duration=999, seed=4, log=lines.append,
                              cancel=lambda: False)
        body = [json.loads(x) for x in self.log.read_text().splitlines()][-1]["body"]
        self.assertEqual(body["duration_seconds"], h3_adapter.MUSIC_MAX_S)   # capped
        self.assertEqual(body["lyrics"], "[instrumental]")
        self.assertEqual(body["seed"], 4)
        m = media.probe(out)
        self.assertTrue(m.get("has_audio") or m.get("duration"), m)
        with self.assertRaises(tools.ToolError):   # a bad answer is refused, nothing written
            config.save_settings({"h3": {**config.load_settings()["h3"], "music_model": "nope"}})
            h3_adapter.make_music("x", self.t / "bad.wav", lyrics="", duration=5, seed=None, log=lines.append,
                                  cancel=lambda: False)
        self.assertFalse((self.t / "bad.wav").exists())

    def test_refuses_a_server_elsewhere(self):
        from backend import config, h3_adapter, tools
        config.save_settings({"h3": {"url": "http://10.0.0.2:11234"}})
        self.assertFalse(h3_adapter.test_connection()["ok"])
        with self.assertRaises(tools.ToolError):
            h3_adapter.generate("x", self.t / "o.mp4", seed=1, width=640, height=360, duration=1, image=None,
                                log=lambda s: None, cancel=lambda: False, job_id="j")


def _fake_lora(path, keys, meta=None):
    import json, struct
    h = {k: {"dtype": "F16", "shape": [2, 2], "data_offsets": [i * 8, i * 8 + 8]} for i, k in enumerate(keys)}
    if meta:
        h["__metadata__"] = meta
    b = json.dumps(h).encode()
    Path(path).write_bytes(struct.pack("<Q", len(b)) + b + b"\0" * (8 * len(keys)))


class LoraUpload(unittest.TestCase):
    """An uploaded LoRA: its model found from the file (metadata, layer names, file name), its trigger word and
    calling words filled in, stored where that model's engine can read it, and used by the project's productions."""

    def setUp(self):
        import tempfile
        from backend import config
        self.t = Path(tempfile.mkdtemp())
        self.old = (config.DATA_DIR, config.SETTINGS_PATH)
        config.DATA_DIR, config.SETTINGS_PATH = self.t / "data", self.t / "data" / "s.json"
        config.DATA_DIR.mkdir()
        (self.t / "ComfyUI" / "models" / "loras").mkdir(parents=True)
        config.save_settings({"comfyui": {"dir": str(self.t / "ComfyUI")}})

    def tearDown(self):
        from backend import config
        config.DATA_DIR, config.SETTINGS_PATH = self.old

    def _up(self, name, keys, meta=None, words=""):
        from backend import loras
        inc = loras.uploads_dir() / ".incoming"
        inc.mkdir(parents=True, exist_ok=True)
        tmp = inc / ("up_" + name)
        _fake_lora(tmp, keys, meta)
        return loras.place_upload(tmp, name, words)

    def test_families_triggers_and_places(self):
        import json
        from backend import loras
        wan = self._up("dana_character_v2.safetensors",
                       ["diffusion_model.blocks.0.cross_attn.q.lora_down.weight",
                        "diffusion_model.blocks.0.ffn.0.lora_up.weight"],
                       {"ss_tag_frequency": json.dumps({"img": {"dana woman": 40, "1girl": 50, "red coat": 12}})},
                       words="דנה")
        self.assertTrue(wan["ok"], wan)
        it = wan["item"]
        self.assertEqual(it["family"], "wan")
        self.assertEqual(it["trigger"], "dana woman")          # the most frequent real training tag
        self.assertIn("דנה", it["keywords"])
        self.assertIn("dana", it["keywords"])
        self.assertIn("studio-uploads", it["path"])            # ComfyUI reads only its own loras folder
        self.assertEqual(wan["info"]["family_why"], "לפי מבנה השכבות בקובץ")
        flux = self._up("ghibli_style.safetensors", ["lora_unet_double_blocks_0_img_attn.lora_down.weight"],
                        {"modelspec.architecture": "flux-1-dev/lora", "modelspec.trigger_phrase": "ghibli style"})
        self.assertEqual((flux["item"]["family"], flux["item"]["trigger"]), ("flux1", "ghibli style"))
        self.assertEqual(flux["info"]["family_why"], "לפי נתוני האימון שבקובץ")
        ltx = self._up("film_look.safetensors", ["transformer_blocks.0.audio_attn.to_q.lora_A.weight"])
        self.assertEqual(ltx["item"]["family"], "ltx")
        self.assertTrue(ltx["item"]["path"].startswith(str(loras.uploads_dir())))   # LTX/H3 get a full path
        h3 = self._up("MiniMax-H3_neon_city.safetensors", ["blocks.0.attn.qkv.lora_A.weight"])
        self.assertEqual(h3["item"]["family"], "h3")
        self.assertEqual(h3["info"]["family_why"], "לפי שם הקובץ")
        self.assertIn("neon", h3["item"]["keywords"])
        self.assertIn("״dana woman״", loras.describe(it, wan["info"]))
        unknown = self._up("mystery.safetensors", ["something.lora_down.weight"])
        self.assertTrue(unknown["needs_family"])
        with self.assertRaises(loras.LoraError):                # a whole model, not a LoRA
            self._up("model.safetensors", ["model.diffusion_model.input_blocks.0.weight"])
        bad = loras.uploads_dir() / ".incoming" / "up_bad.safetensors"
        bad.write_bytes(b"\xff" * 64)
        with self.assertRaises(loras.LoraError):
            loras.place_upload(bad, "bad.safetensors")
        # a LoRA uploaded into a project is used by its next production, in the engine of its own model
        doc = {"lora_uploads": [wan["item"]["id"], ltx["item"]["id"]]}
        ch = loras.choose_for_production(doc, "תפיק לי סרטון על חתול", False)
        self.assertEqual({c["id"] for c in ch["chosen"]}, {wan["item"]["id"], ltx["item"]["id"]})
        doc["loras"] = ch
        self.assertEqual([e["id"] for e in loras.for_shot(doc, "חתול", "ltx")], [ltx["item"]["id"]])
        self.assertEqual(loras.choose_for_production(doc, "בלי לורה", False)["chosen"], [])

    def test_a_broken_or_repeated_file_is_caught_before_it_is_used(self):
        import json, struct
        from backend import loras
        keys = ["diffusion_model.blocks.0.cross_attn.q.lora_down.weight", "diffusion_model.blocks.0.ffn.0.lora_up.weight"]
        inc = loras.uploads_dir() / ".incoming"
        inc.mkdir(parents=True, exist_ok=True)
        # a download cut in the middle
        cut = inc / "up_cut.safetensors"
        _fake_lora(cut, keys)
        cut.write_bytes(cut.read_bytes()[:-5])
        with self.assertRaisesRegex(loras.LoraError, "לא ירד עד הסוף"):
            loras.place_upload(cut, "cut.safetensors")
        # the login page saved instead of the file
        page = inc / "up_page.safetensors"
        page.write_bytes(b"<!DOCTYPE html><html><body>Sign in</body></html>")
        with self.assertRaisesRegex(loras.LoraError, "דף אינטרנט"):
            loras.place_upload(page, "page.safetensors")
        # a layer whose size does not match its shape
        bad = inc / "up_badlayer.safetensors"
        h = {keys[0]: {"dtype": "F16", "shape": [4, 4], "data_offsets": [0, 8]}}
        b = json.dumps(h).encode()
        bad.write_bytes(struct.pack("<Q", len(b)) + b + b"\0" * 8)
        with self.assertRaisesRegex(loras.LoraError, "לא בגודל הנכון"):
            loras.place_upload(bad, "badlayer.safetensors")
        # the same LoRA again, under another name: not added twice
        first = self._up("dana_v2.safetensors", keys)
        self.assertTrue(first["ok"])
        again = self._up("dana_copy.safetensors", keys)
        self.assertTrue(again.get("duplicate"))
        self.assertEqual(again["item"]["id"], first["item"]["id"])
        self.assertEqual(len(loras.library()), 1)

    def test_from_a_link_to_the_page(self):
        import io
        from backend import loras
        P = loras.parse_hf
        self.assertEqual(P("https://huggingface.co/someone/cool-lora"), ("someone/cool-lora", "main", None))
        self.assertEqual(P("https://huggingface.co/someone/cool-lora/blob/main/x/cool.safetensors?x=1"),
                         ("someone/cool-lora", "main", "x/cool.safetensors"))
        self.assertEqual(P("https://huggingface.co/someone/cool-lora/tree/v2"), ("someone/cool-lora", "v2", None))
        for bad in ("https://evil.example/someone/x", "http://huggingface.co/a/b", "https://huggingface.co/datasets/a/b",
                    "https://huggingface.co/a/b/blob/main/../../etc.safetensors"):
            with self.assertRaises(loras.LoraError, msg=bad):
                P(bad)
        one = [{"path": "cool.safetensors", "size": 100}]
        self.assertEqual(loras.pick_hf_file(one)[0]["path"], "cool.safetensors")
        two = [{"path": "base.safetensors", "size": 100}, {"path": "cool_lora.safetensors", "size": 90}]
        self.assertEqual(loras.pick_hf_file(two)[0]["path"], "cool_lora.safetensors")
        many = [{"path": "a.safetensors", "size": 1}, {"path": "b.safetensors", "size": 2}]
        self.assertEqual(loras.pick_hf_file(many), (None, many))      # several: the user is asked
        # the job: downloads, checks like a dragged file, and adds it to the library and the project
        src = self.t / "src.safetensors"
        _fake_lora(src, ["diffusion_model.blocks.0.cross_attn.q.lora_down.weight"])
        data = src.read_bytes()

        class R(io.BytesIO):
            headers = {"Content-Length": str(len(data))}
            def __enter__(self): return self
            def __exit__(self, *a): return False

        class C:
            def log(self, *_): pass
            def cancelled(self): return False
            def set_partial(self, *_): pass

        job = {"params": {"repo": "someone/cool-lora", "path": "cool.safetensors", "size": len(data)}, "project_id": None}
        with mock.patch.object(loras, "_hf_get", return_value=R(data)) as g:
            out = loras.h_lora_download(job, C())
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["item"]["family"], "wan")
        self.assertEqual(g.call_args[0][0], "https://huggingface.co/someone/cool-lora/resolve/main/cool.safetensors")
        # cut in the middle: the job fails and nothing is added
        job["params"]["path"] = "other.safetensors"
        with mock.patch.object(loras, "_hf_get", return_value=R(data[:-4])):
            with self.assertRaises(loras.LoraError):
                loras.h_lora_download(job, C())
        self.assertEqual(len(loras.library()), 1)
        self.assertEqual(list((loras.uploads_dir() / ".incoming").glob("*")), [])
        # a page with several files asks; one file starts a download job
        with mock.patch.object(loras, "hf_files", return_value=many):
            self.assertEqual(loras.from_link("https://huggingface.co/a/b")["choose"], many)
        with mock.patch.object(loras, "hf_files", return_value=one), \
                mock.patch.object(loras.jobs, "enqueue", return_value="j1") as enq:
            r = loras.from_link("https://huggingface.co/a/b")
        self.assertEqual((r["job_id"], enq.call_args[0][1]), ("j1", "lora_download"))

    def test_civitai_key_stays_home(self):
        import os
        import urllib.request
        from backend import config, loras
        self.assertEqual(loras.civitai_key_status(), {"has_key": False, "key_hint": ""})
        with self.assertRaises(loras.LoraError):
            loras.set_civitai_key("short key")
        key = "abcdef0123456789abcdef0123456789"
        st = loras.set_civitai_key(key)
        self.assertEqual(st, {"has_key": True, "key_hint": "…6789"})          # the key itself is never returned
        self.assertNotIn(key, json.dumps(st))
        self.assertEqual(os.stat(config.DATA_DIR / "civitai_key.json").st_mode & 0o777, 0o600)
        # sent to civitai only
        self.assertEqual(loras._cv_request("https://civitai.red/api/download/models/1").get_header("Authorization"),
                         "Bearer " + key)
        self.assertIsNone(loras._cv_request("https://evil.example/x").get_header("Authorization"))
        # civitai sends the download on to its storage: the key is not carried there
        h = [x for x in loras._cv_opener().handlers if isinstance(x, urllib.request.HTTPRedirectHandler)][0]
        req = loras._cv_request("https://civitai.com/api/download/models/1")
        to_store = h.redirect_request(req, None, 302, "Found", {}, "https://bucket.r2.cloudflarestorage.com/f.safetensors")
        self.assertIsNone(to_store.get_header("Authorization"))
        same = h.redirect_request(req, None, 302, "Found", {}, "https://civitai.com/api/download/models/2")
        self.assertEqual(same.get_header("Authorization"), "Bearer " + key)
        # a refused key: a plain message that says the key is the problem
        import urllib.error
        with mock.patch.object(loras, "_cv_opener") as op:
            op.return_value.open.side_effect = urllib.error.HTTPError("u", 401, "x", {}, None)
            with self.assertRaises(loras.LoraError) as e:
                loras._cv_get("https://civitai.com/api/download/models/1")
        self.assertIn("המפתח", str(e.exception))
        self.assertNotIn(key, str(e.exception))
        loras.set_civitai_key("")
        self.assertFalse((config.DATA_DIR / "civitai_key.json").exists())

    def test_from_a_civitai_page(self):
        import io
        import json as _json
        from backend import loras
        P = loras.parse_civitai
        self.assertEqual(P("https://civitai.com/models/123/cool-style"), ("civitai.com", "123", None))
        self.assertEqual(P("https://civitai.red/models/123?modelVersionId=456"), ("civitai.red", "123", "456"))
        for bad in ("https://civitai.evil/models/1", "http://civitai.com/models/1", "https://civitai.com/images/5"):
            with self.assertRaises(loras.LoraError, msg=bad):
                P(bad)

        def page(kind="LORA"):
            return {"name": "Cool style", "type": kind, "modelVersions": [
                {"id": 456, "baseModel": "Flux.1 D", "trainedWords": ["c00l"], "files": [
                    {"name": "cool.safetensors", "sizeKB": 1000, "primary": True,
                     "downloadUrl": "https://civitai.red/api/download/models/456"},
                    {"name": "evil.safetensors", "sizeKB": 1, "downloadUrl": "https://evil.example/x"}]},
                {"id": 400, "baseModel": "SDXL 1.0", "files": [
                    {"name": "old.safetensors", "sizeKB": 900, "primary": True,
                     "downloadUrl": "https://civitai.com/api/download/models/400"}]}]}

        class R(io.BytesIO):
            headers = {}
            def __enter__(self): return self
            def __exit__(self, *a): return False

        with mock.patch.object(loras, "_cv_get", side_effect=lambda u, **k: R(_json.dumps(page()).encode())) as g, \
                mock.patch.object(loras.jobs, "enqueue", return_value="j2") as enq:
            r = loras.from_link("https://civitai.red/models/123/cool-style")
            self.assertEqual(g.call_args[0][0], "https://civitai.red/api/v1/models/123")
            self.assertEqual(r["job_id"], "j2")
            prm = enq.call_args[0][3]
            self.assertEqual((prm["path"], prm["url"], prm["family"], prm["keywords"]),
                             ("cool.safetensors", "https://civitai.red/api/download/models/456", "flux1", "c00l"))
            loras.from_link("https://civitai.com/models/123?modelVersionId=400")
            self.assertEqual((enq.call_args[0][3]["path"], enq.call_args[0][3]["family"]), ("old.safetensors", "sdxl"))
        F = loras._cv_family
        self.assertEqual([F(b) for b in ("MiniMax H3", "MiniMax H3 Image", "Wan Video 2.2 I2V-A14B", "LTXV 2.3", "Qwen 2.1",
                                         "SDXL 1.0", "Illustrious", "Flux.1 D", "Krea 2", "")],
                         ["h3", "", "wan", "ltx", "qwen", "sdxl", "sdxl", "flux1", "", ""])
        with mock.patch.object(loras, "_cv_get", side_effect=lambda u, **k: R(_json.dumps(page("Checkpoint")).encode())):
            with self.assertRaises(loras.LoraError):     # a whole model, not a LoRA
                loras.from_link("https://civitai.com/models/123")
        # the job downloads from the address the page gave, with the same checks as a dragged file
        src = self.t / "cv.safetensors"
        _fake_lora(src, ["diffusion_model.blocks.0.cross_attn.q.lora_down.weight"])
        data = src.read_bytes()
        job = {"params": {"repo": "civitai 123", "path": "cv.safetensors", "size": len(data), "family": "wan",
                          "url": "https://civitai.com/api/download/models/456", "keywords": "c00l"}, "project_id": None}

        class C:
            def log(self, *_): pass
            def cancelled(self): return False
            def set_partial(self, *_): pass

        with mock.patch.object(loras, "_cv_get", return_value=R(data)) as g:
            out = loras.h_lora_download(job, C())
        self.assertTrue(out["ok"], out)
        self.assertEqual(g.call_args[0][0], "https://civitai.com/api/download/models/456")
        self.assertIn("c00l", out["item"]["keywords"])
        # a download that needs an account: a plain message, nothing added
        job["params"]["path"] = "locked.safetensors"
        with mock.patch.object(loras, "_cv_get", side_effect=loras.LoraError("צריך חשבון")):
            with self.assertRaises(loras.LoraError):
                loras.h_lora_download(job, C())
        self.assertEqual(len(loras.library()), 1)


class StudioRobotRoutes(unittest.TestCase):
    """The 3D studio's robots walk from room to room through the doors only (tests/studio_nav_test.js)."""

    def test_every_route_uses_doors_and_avoids_furniture(self):
        import shutil
        import subprocess
        root = Path(__file__).resolve().parent.parent
        if not shutil.which("node") or not (root / "frontend" / "node_modules" / ".bin" / "esbuild").exists():
            self.skipTest("node or the frontend's esbuild is not installed")
        r = subprocess.run(["node", str(root / "tests" / "studio_nav_test.js")], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("routes OK", r.stdout)


class FramesBeforeFilming(unittest.TestCase):
    """Full automation: an image-to-video engine never stops at the test take for a missing start frame (seen on the
    Mac: S01's frame was approved in the look tab but no longer linked to the shot after a new idea)."""

    def _run(self, doc, mode="auto"):
        from backend import pipeline
        prod = doc["production"]
        calls = {"goto": [], "halt": [], "advance": 0}

        def mutate(pid, fn, *a, **k):
            fn(doc)
            return doc
        with mock.patch.object(pipeline.db, "q1", return_value={"data": json.dumps({"video": {"needs_image": True}})}), \
                mock.patch.object(pipeline.projects, "mutate", side_effect=mutate), \
                mock.patch.object(pipeline.projects, "get", return_value=doc), \
                mock.patch.object(pipeline, "_halt", side_effect=lambda pid, why: calls["halt"].append(why)), \
                mock.patch.object(pipeline, "_advance", side_effect=lambda pid: calls.__setitem__("advance", calls["advance"] + 1)):
            moved = pipeline._ensure_frames("p1", doc, prod, mode, "comfyui", lambda st, label: calls["goto"].append(st))
        return moved, calls

    def _doc(self, approved=True):
        return {"workflow_id": "wf1", "takes": [], "references": [],
                "assets": [{"id": "a1", "type": "image"}, {"id": "a2", "type": "image"}],
                "shots": [{"id": "S01", "start_frame": None, "ref_ids": []}, {"id": "S02", "start_frame": "a2", "ref_ids": []}],
                "lookbook": [{"id": "L1", "kind": "frame", "ref": "S01", "selected": "a1" if approved else None,
                              "approved": approved, "images": [{"asset_id": "a1"}] if approved else []}],
                "production": {"stage": "test", "look": {"engine": {"id": "comfyui"}, "phase": 3}}}

    def test_approved_frame_is_linked_again_and_filming_goes_on(self):
        doc = self._doc(approved=True)
        moved, calls = self._run(doc)
        self.assertFalse(moved)
        self.assertEqual(doc["shots"][0]["start_frame"], "a1")
        self.assertEqual(calls["halt"], [])

    def test_missing_frame_sends_the_producer_back_to_make_it(self):
        doc = self._doc(approved=False)
        moved, calls = self._run(doc)
        self.assertTrue(moved)
        self.assertEqual(calls["goto"], ["look"])
        self.assertEqual(calls["halt"], [])
        self.assertEqual(doc["production"]["frames_for"], ["S01"])
        self.assertEqual(doc["production"]["look"]["phase"], 1)

    def test_quick_mode_without_pictures_still_makes_the_frames(self):
        doc = self._doc(approved=False)
        doc["production"]["options"] = {"quick": True, "lookbook": False}
        doc["production"].pop("look")
        moved, calls = self._run(doc)
        self.assertTrue(moved)
        self.assertEqual(calls["halt"], [])
        self.assertEqual(doc["production"]["options"], {"quick": True, "lookbook": True, "frames_only": True})

    def test_second_time_or_manual_mode_stops_with_a_clear_message(self):
        doc = self._doc(approved=False)
        doc["production"]["frames_retry"] = 1
        moved, calls = self._run(doc)
        self.assertTrue(moved)
        self.assertIn("S01", calls["halt"][0])
        moved, calls = self._run(self._doc(approved=False), mode="concept_test_roughcut")
        self.assertTrue(calls["halt"])


class StaleShots(unittest.TestCase):
    """״לא מעודכן״: the chosen take was made from older inputs than the shot has now."""

    def doc(self):
        return {
            "references": [{"id": "r1", "asset_id": "a1"}, {"id": "r2", "asset_id": "a2"}],
            "shots": [{"id": "s1", "selected_take": "t1", "prompt": {"version": 2}, "ref_ids": ["r1"], "start_frame": None}],
            "takes": [{"id": "t1", "shot_id": "s1", "prompt_version": 2,
                       "settings": {"image_ref_used": "r1", "image_ref_asset": "a1"}},
                      {"id": "t0", "shot_id": "s1", "prompt_version": 1, "settings": {}}],
            "timeline": {"video": [{"shot_id": "s1", "take_id": "t1"}]},
        }

    def test_up_to_date_is_not_flagged(self):
        self.assertEqual(editor.stale_report(self.doc()), {})

    def test_each_reason(self):
        d = self.doc()
        d["shots"][0]["prompt"]["version"] = 3
        self.assertEqual([x["kind"] for x in editor.stale_report(d)["s1"]], ["prompt"])
        d = self.doc()
        d["shots"][0]["ref_ids"] = ["r2"]
        self.assertEqual([x["kind"] for x in editor.stale_report(d)["s1"]], ["ref"])
        d = self.doc()
        d["references"][0]["asset_id"] = "a9"  # same reference, new picture
        self.assertEqual([x["kind"] for x in editor.stale_report(d)["s1"]], ["ref"])
        d = self.doc()
        d["takes"][0]["settings"]["start_frame_used"] = "f1"
        d["shots"][0]["start_frame"] = "f2"
        self.assertEqual([x["kind"] for x in editor.stale_report(d)["s1"]], ["start_frame"])
        d = self.doc()
        d["timeline"]["video"][0]["take_id"] = "t0"
        self.assertEqual([x["kind"] for x in editor.stale_report(d)["s1"]], ["timeline"])
        d["timeline"]["video"][0]["locked"] = True  # a locked clip is the user's choice
        self.assertEqual(editor.stale_report(d), {})

    def test_old_takes_without_records_are_not_flagged(self):
        d = self.doc()
        d["takes"][0] = {"id": "t1", "shot_id": "s1", "settings": {}}
        d["shots"][0]["prompt"]["version"] = 7
        self.assertEqual(editor.stale_report(d), {})
        d["takes"][0]["prompt_version"] = None  # recorded: made with no prompt, and one was written since
        self.assertEqual([x["kind"] for x in editor.stale_report(d)["s1"]], ["prompt"])


class OutdatedLookPictures(unittest.TestCase):
    """A shot's plan changes (a new idea): its old picture must not stay its start frame (a beach woman in a coffee clip)."""

    def doc(self, approved=False, auto=True, edited=False):
        img = {"asset_id": "a_beach", "settings": {"refs": [{"asset_id": "a_woman"}]}}
        return {"characters": [{"id": "c1", "name": "ספל", "look": "ספל קפה חם", "look_en": "a warm coffee cup"}],
                "scenes": [],
                "shots": [{"id": "S01", "action": "ספל קפה על שולחן", "frame_size": "WS", "angle": "eye", "camera_move": "push",
                           "start_frame": "a_beach" if approved else None, "character_ids": ["c1"]}],
                "lookbook": [{"id": "L1", "kind": "frame", "ref": "S01", "name": "S01", "description": "אישה על חוף · WS · eye · track",
                              "prompt_en": "", "images": [img], "selected": "a_beach", "approved": approved,
                              "approved_auto": approved and auto, "edited": edited, "shots": ["S01"]}]}

    def test_changed_plan_drops_the_old_picture(self):
        d = self.doc()
        lookbook.sync(d)
        it = next(i for i in d["lookbook"] if i["id"] == "L1")
        self.assertEqual((it["images"], it["selected"], it["approved"]), ([], None, False))
        self.assertEqual(it["old_images"][0]["asset_id"], "a_beach")     # kept, not deleted
        self.assertIn("ספל קפה", it["description"])

    def test_auto_approved_frame_is_unlinked_from_its_shot(self):
        d = self.doc(approved=True)
        lookbook.sync(d)
        self.assertIsNone(d["shots"][0]["start_frame"])

    def test_user_choices_stay(self):
        for kw in ({"approved": True, "auto": False}, {"edited": True}):
            d = self.doc(**kw)
            lookbook.sync(d)
            it = next(i for i in d["lookbook"] if i["id"] == "L1")
            self.assertEqual(it["selected"], "a_beach", kw)

    def test_same_plan_keeps_the_picture(self):
        d = self.doc()
        d["lookbook"][0]["description"] = "ספל קפה על שולחן · WS · eye · push"
        lookbook.sync(d)
        self.assertEqual(d["lookbook"][-1]["selected"], "a_beach")

    def test_new_character_picture_outdates_frames_made_from_it(self):
        d = self.doc()
        d["lookbook"][0]["description"] = "ספל קפה על שולחן · WS · eye · push"
        d["lookbook"].insert(0, {"id": "Lc", "kind": "character", "ref": "c1", "name": "ספל", "description": "אישה",
                                 "prompt_en": "a woman", "images": [{"asset_id": "a_woman"}], "selected": "a_woman",
                                 "approved": True, "approved_auto": True, "edited": False})
        lookbook.sync(d)
        fr = next(i for i in d["lookbook"] if i["id"] == "L1")
        self.assertIsNone(fr["selected"])


class AgentDecides(unittest.TestCase):
    """The user writes what they want; length, format and each file's role come from their words."""

    def test_length_and_format_from_words(self):
        P = planner.parse_request
        self.assertEqual(P("תפיק לי מאפס סרטון לטיקטוק על חתול").get("aspect"), "9:16")
        self.assertEqual(P("תפיק לי מאפס סרטון לטיקטוק על חתול").get("intent"), "auto_produce")
        self.assertEqual(P("קליפ של דקה וחצי").get("duration"), 90.0)
        self.assertEqual(P("סרטון של 2 דקות ביוטיוב").get("duration"), 120.0)
        self.assertEqual(P("סרטון של חצי דקה בריבוע").get("aspect"), "1:1")
        self.assertEqual(P("קליפ של 5 שניות ב־16:9").get("duration"), 5.0)
        self.assertEqual(P("תעשה מזה שורט").get("intent"), "talking_short")

    def test_role_from_words(self):
        R = orchestrator._role_from_words
        self.assertEqual(R("סרטון בסגנון של התמונה"), "style")
        self.assertEqual(R("פרסומת לבקבוק הבושם הזה"), "object")
        self.assertEqual(R("אני רוקד בחתונה"), "character")
        self.assertEqual(R("סרטון שמצולם בחדר הזה"), "location")
        self.assertIsNone(R("משהו יפה"))

    def _doc(self):
        return {"brief": {"aspect": "16:9"}, "music": {},
                "assets": [{"id": "a1", "type": "image", "name": "me.jpg"}, {"id": "v1", "type": "video", "name": "x.mp4",
                                                                            "auto_role": True, "origin": "upload"}],
                "references": [{"id": "r1", "asset_id": "a1", "role": "style", "auto_role": True}]}

    def _run(self, text, vision=None):
        doc = self._doc()
        def mutate(pid, fn, *a, **k):
            fn(doc)
            return doc
        req = planner.parse_request(text)
        with mock.patch.object(orchestrator.projects, "mutate", side_effect=mutate), \
                mock.patch.object(orchestrator, "_role_from_picture", return_value=vision):
            chosen, text2 = orchestrator._agent_choices("p1", doc, text, req)
        return doc, req, chosen, text2

    def test_words_decide_when_the_picture_cannot(self):
        doc, req, chosen, text = self._run("תפיק לי מאפס אני רוקד בחתונה")
        self.assertEqual(doc["references"][0]["role"], "character")
        self.assertNotIn("auto_role", doc["references"][0])
        self.assertEqual(req["duration"], 10.0)                       # no length written: a short clip
        self.assertIn("מהחומר שהעליתי", text)                          # the video is the user's footage
        self.assertTrue(any("10 שניות" in c for c in chosen))

    def test_the_picture_wins_and_a_video_to_copy_is_inspiration(self):
        doc, req, chosen, text = self._run("תפיק לי מאפס קליפ של 8 שניות כמו הסרטון הזה, עם אישה בחוף", vision="location")
        self.assertEqual(doc["references"][0]["role"], "location")
        self.assertEqual(doc["reference_video"]["asset_id"], "v1")
        self.assertEqual(doc["assets"][1]["origin"], "reference")
        self.assertNotIn("מהחומר שהעליתי", text)
        self.assertEqual(req["duration"], 8.0)

    def test_nothing_to_go_on_is_a_question(self):
        doc = {"assets": [], "references": [], "brief": {}}
        r = orchestrator._auto_produce("p1", doc, "תפיק לי מאפס", {}, {})
        self.assertIn("על מה הסרטון", r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
