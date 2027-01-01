"""Native window QC, correction comparisons and report integrity."""

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np
import tifffile as tf

from background import apply
from image_qc import _axis, _optics, scan
from stitched import import_stitched


def quiet(*args):
    pass


class ImageQC(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        a = np.zeros((5, 128, 128), np.uint16)
        a[0, 16:112, 16:112] = 5000
        a[1, ::2, :] = 65535
        a[2] = 200
        a[3] = np.arange(128)[None, :] + 300
        src = self.root / "sample.ome.tif"
        tf.imwrite(
            src,
            a,
            photometric="minisblack",
            tile=(64, 64),
            metadata={"axes": "CYX", "PhysicalSizeX": 0.5, "PhysicalSizeY": 0.5},
        )
        self.v = import_stitched(
            src,
            self.root / "slide",
            anchor=0,
            names=["DNA", "Bands", "Blank", "Target", "<script>alert(1)</script>"],
        )
        self.out = self.root / "qc"

    def test_complete_native_report(self):
        v = self.v
        with patch.object(v, "read", wraps=v.read) as read:
            result = scan(v, self.out, size=64, grid=6, log=quiet)
        self.assertTrue(all(c.args[3:5] == (64, 64) for c in read.call_args_list))
        self.assertEqual(result["sampled_fraction"], 1)
        self.assertEqual(result["sampled_windows"], 4)
        self.assertTrue(0.55 < result["tissue_fraction"] < 0.8)
        s = result["channels"]
        self.assertEqual(s[1]["saturated_fraction"], 0.5)
        self.assertEqual(s[1]["zero_fraction"], 0.5)
        self.assertEqual(s[1]["contrast"], 65535)
        self.assertIn("Banding", s[1]["flags"])
        self.assertIn("Clipping", s[1]["flags"])
        self.assertIn("Mostly zero", s[4]["flags"])
        self.assertIsNone(s[4]["median_focus"])
        self.assertEqual(s[3]["p01"], 301)
        self.assertEqual(s[3]["p99"], 426)
        with (self.out / "windows.csv").open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 20)
        self.assertEqual(
            [(int(r["x"]), int(r["y"])) for r in rows[:4]],
            [(0, 0), (64, 0), (0, 64), (64, 64)],
        )
        html = Path(result.pop("path")).read_text(encoding="utf8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("data:image/png;base64,", html)
        self.assertEqual(
            json.loads((self.out / "summary.json").read_text(encoding="utf8")), result
        )
        with self.assertRaises(FileExistsError):
            scan(v, self.out, log=quiet)
        self.assertEqual(html, (self.out / "index.html").read_text(encoding="utf8"))

    def test_background_before_and_after(self):
        adjusted = apply(
            self.v,
            self.root / "adjusted",
            [{"target": 3, "blank": 2, "exposure": 2, "blank_exposure": 1}],
            log=quiet,
        )
        result = scan(adjusted, self.out, size=128, log=quiet)
        c = result["channels"][3]
        self.assertEqual(c["comparison"], "Before background")
        self.assertEqual((c["before_median"], c["median"]), (363, 0))
        self.assertEqual((c["display_low"], c["display_high"]), (0, 426))
        self.assertEqual(
            (c["before_zero_fraction"], c["zero_fraction"]), (0, 101 / 128)
        )
        selected = scan(
            adjusted, self.root / "single", compare=False, anchor=4, log=quiet
        )
        self.assertIsNone(selected["channels"][3]["before_median"])
        self.assertEqual(selected["tissue_fraction"], 0)

    def test_focus_sampling_and_failure(self):
        a = np.random.default_rng(17).integers(0, 255, (128, 128), np.uint8)
        self.assertGreater(_optics(a)[0], _optics(cv2.GaussianBlur(a, (0, 0), 4))[0])
        self.assertEqual(
            list(_axis(6000, 3, 128)), [(936, 128), (2936, 128), (4936, 128)]
        )
        for kw in [
            {"grid": 13},
            {"size": 63},
            {"anchor": -1},
            {"compare": "false"},
        ]:
            with self.assertRaises(ValueError):
                scan(self.v, self.out, **kw, log=quiet)
        with (
            patch("image_qc.save", side_effect=OSError("simulated failure")),
            self.assertRaisesRegex(OSError, "simulated"),
        ):
            scan(self.v, self.out, log=quiet)
        self.assertFalse(self.out.exists())
