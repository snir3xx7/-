"""Fast unit checks (no server): problems seen on the user's Mac, reproduced.

Run:  .venv/bin/python -m unittest tests.test_units -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import orchestrator, tools  # noqa: E402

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
