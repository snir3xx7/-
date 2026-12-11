"""Fast unit checks (no server): problems seen on the user's Mac, reproduced.

Run:  .venv/bin/python -m unittest tests.test_units -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import builtin_wf, comfy, orchestrator, tools  # noqa: E402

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
            for k in ("prompt", "seed", "width", "height", "image", "image2", "image3"):
                self.assertEqual(sug.get(k), b["mapping"][k], (key, k))
            for v in b["mapping"].values():
                self.assertIn(v["field"], api[v["node"]]["inputs"], (key, v))
            one = comfy.apply_mapping(api, b["mapping"], {"prompt": "x", "image": "a.png"}, prune_unset=True)
            loads = [k for k, n in one.items() if n["class_type"] == "LoadImage"]
            self.assertEqual(loads, [b["mapping"]["image"]["node"]])
            gone = {b["mapping"][k]["node"] for k in ("image2", "image3", "image4") if k in b["mapping"]}
            for n in one.values():
                for v in n["inputs"].values():
                    self.assertFalse(isinstance(v, list) and len(v) == 2 and str(v[0]) in gone)
            # without prune nothing is removed
            full = comfy.apply_mapping(api, b["mapping"], {"prompt": "x"})
            self.assertEqual(len(full), len(api))
            self.assertEqual(sum(m["size"] for m in b["models"]) > 30e9, True)

    def test_installer_lists_the_same_files(self):
        sh = (Path(__file__).resolve().parent.parent / "Install-Characters.command").read_text()
        sh = sh.replace("$HF", builtin_wf.HF)
        for b in builtin_wf.BUILTIN.values():
            for m in b["models"]:
                self.assertIn(f'"{m["folder"]}|{m["file"]}|{m["size"]}|{m["url"]}"', sh, m["file"])
            for n in b["custom_nodes"]:
                self.assertIn(n["commit"], sh)
                self.assertIn(n["pip"], sh)


if __name__ == "__main__":
    unittest.main(verbosity=2)
