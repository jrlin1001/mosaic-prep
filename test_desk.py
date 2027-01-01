"""The review workspace is display-only and does not mutate analysis inputs."""

import base64
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import tifffile as tf

import app
import desk
from segment import sha
from stitched import import_stitched


class DeskTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name).resolve()
        slide = directory / "slide.ome.tif"
        pixels = np.arange(160 * 128, dtype=np.uint16).reshape(128, 160)
        data = np.stack([pixels, pixels[::-1], pixels[:, ::-1]])
        tf.imwrite(slide, data, photometric="minisblack", metadata={"axes": "CYX"})
        self.v = import_stitched(
            slide,
            directory / "work",
            pixel=0.325,
            anchor=0,
            names=["DNA", "CD45", "SMA"],
            log=lambda *_: None,
        )
        self.root = self.v.folder
        self.folder = str(self.root)
        self.params = {"folder": self.folder, "corrected": True}
        active = patch.object(app, "active", self.v)
        active.start()
        self.addCleanup(active.stop)
        self.addCleanup(app.layer.cache_clear)

    def render(self, **changes):
        return app.api("render", {**self.params, **changes})

    def test_presets_do_not_reassign_sma(self):
        def rgb(ids, colors):
            response = self.render(channels=ids, colors=colors)
            img = Image.open(io.BytesIO(base64.b64decode(response["data"])))
            return np.asarray(img).astype(int)

        red, green = "ff0000", "00ff00"
        on = rgb([1, 2], [green, red])
        off = rgb([2], [red])
        swapped = rgb([2, 1], [red, green])
        np.testing.assert_array_equal(on, swapped)
        self.assertLess(np.mean(abs(on[:, :, 0] - off[:, :, 0])), 2)
        self.assertLess(off[:, :, 1].mean(), 2)
        self.assertGreater(on[:, :, 1].mean(), 90)

    def test_lock_limits_and_native_rect(self):
        box = [12, 12, 30, 40]
        full = self.render(channels=[0])
        locked = self.render(window=box, channels=[0], lock=True, gains=[1.5])
        adaptive = self.render(window=box, channels=[0])
        self.assertEqual(locked["rect"], box)
        self.assertEqual(locked["limits"], full["limits"])
        self.assertNotEqual(locked["limits"], adaptive["limits"])
        self.assertEqual(self.render(point=[50, 40], channels=[0]), full)

    def test_bad_styles_and_oversize_crops(self):
        for change in [
            {"window": [0, -1, 4, 5]},
            {"window": [1, 1, 160, 128]},
            {"window": [0, 1, 2.5, 2]},
            {"gains": [float("nan")]},
            {"colors": ["ff00"]},
            {"channels": [2, 2]},
            {"channels": [True]},
            {"channels": [3]},
            {"colors": []},
            {"gains": [0]},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.render(**{"channels": [0], **change})

    def test_review_separate_from_presets_and_analysis(self):
        meta = self.root / "project.json"
        digest = sha(meta)
        args = {"folder": self.folder}
        api = lambda t, **d: app.api(t, {**args, **d})
        self.assertEqual(api("deskReview")["events"], [])
        self.assertFalse(list(self.root.glob(".prep-*")))
        group = {
            "name": "Immune",
            "channels": [0, 2],
            "colors": ["112233", "fa408f"],
            "gains": [1, 1.2],
            "lock": True,
        }
        api("deskPresets", **group)
        for status in ("revisit", "accepted"):
            api(
                "deskReview", key="registration:0:1:0", status=status, note="Check edge"
            )
        events = api("deskReview")["events"]
        self.assertEqual([e["status"] for e in events], ["revisit", "accepted"])
        self.assertEqual(sha(meta), digest)
        (self.root / "analysis.json").write_text('{"run":"new"}')
        self.assertEqual(api("deskReview")["events"], [])
        self.assertEqual(api("deskPresets")["presets"], [group])
        (self.root / "analysis.json").unlink()
        self.assertEqual(api("deskReview")["events"], events)
        self.assertFalse(api("deskPresets", remove=True, name="Immune")["presets"])

    def test_wrong_project_and_invalid_note(self):
        with self.assertRaises(ValueError):
            app.api("deskReview", {"folder": "another assembly"})
        for change in [{"note": "x" * 501}, {"key": "../bad"}, {"status": "exclude"}]:
            with self.assertRaises(ValueError):
                desk.review(
                    self.v, {"key": "registration:0:1:0", "status": "pending", **change}
                )
        self.assertFalse(list(self.root.glob(".prep-*")))

    def test_scan_reopens_only_with_original_csv(self):
        path = self.root / "Registration-20270101-123456-ab4eca.csv"
        path.write_text("original")
        query = {
            "csv": str(path),
            "reference": 0,
            "moving": 1,
            "median_shift": 0.1,
            "rows": [{"id": 0}],
        }
        desk.save_scan(self.v, query)
        self.assertEqual(desk.review(self.v, {})["reports"][0]["rows"], query["rows"])
        path.write_text("changed")
        self.assertEqual(desk.review(self.v, {})["reports"], [])

    def test_latest_complete_image_qc(self):
        self.assertIsNone(desk.image_report(self.v))
        directory = self.root / "ImageQC-20270101-120012-abcd"
        directory.mkdir()
        report = {
            "schema": "mosaic-prep.image-qc/1",
            "project_sha256": sha(self.root / "project.json"),
            "channels": [{"marker": n, "flags": "Low focus"} for n in self.v.names],
            "preview_xywh": [1, 2, 20, 20],
            "sampled_windows": 4,
        }
        path = directory / "summary.json"
        path.write_text(json.dumps(report))
        self.assertIsNone(desk.image_report(self.v))
        (directory / "index.html").touch()
        self.assertEqual(desk.image_report(self.v)["flags"], ["Low focus"] * 3)
        report["project_sha256"] = "earlier"
        path.write_text(json.dumps(report))
        self.assertIsNone(desk.image_report(self.v))
