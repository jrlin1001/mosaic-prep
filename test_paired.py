"""Offline integration checks for the reviewed companion-slide workflow."""

import base64
import csv
import hashlib
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile as tf
from PIL import Image

import paired
from stitched import import_stitched
from virtual import VirtualImage, display


def quiet(*args):
    pass


def decode(url):
    prefix, encoded = url.split(",", 1)
    assert prefix == "data:image/png;base64"
    with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as im:
        return np.asarray(im)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


class PairedWorkflow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "markers.ome.tif"
        self.companion = self.root / "stain.tif"
        rng = np.random.default_rng(193)
        # Brightfield is a cropped, stain-like rendering of channel 1.
        data = rng.integers(0, 256, (2, 224, 800), dtype=np.uint8)
        data[1] = cv2.GaussianBlur(data[1], (0, 0), 1.15)
        self.dna = data[1].astype(np.uint16) * 190
        tf.imwrite(self.source, data.astype(np.uint16) * 190, metadata={"axes": "CYX"})
        self.v = import_stitched(
            self.source,
            self.root / "project",
            anchor=1,
            pixel=0.5,
            names=["CK", "DNA"],
            log=quiet,
        )
        stain = data[1, 7:, 11:].astype(float) / 255
        self.rgb = np.rint(255 * np.exp(-stain[..., None] * [1.25, 1.42, 0.52])).astype(
            "uint8"
        )
        tf.imwrite(self.companion, self.rgb, photometric="rgb")
        self.expected = np.full((224, 800, 3), 255, dtype=np.uint8)
        self.expected[7:, 11:] = self.rgb
        self.points = self.root / "cells.csv"
        self.points.write_text("id,x,y\n008,91,29\n", encoding="utf8")
        self.preview = paired.inspect_pair(self.v, self.companion, 1, log=quiet)

    def fit(self, automatic=False, **opts):
        if not automatic:
            xy = np.array([[22, 10], [711, 62], [57, 200], [564, 191]])
            opts.update(fixed_points=(xy + [11, 7]).tolist(), moving_points=xy.tolist())
        return paired.fit(
            self.v,
            self.companion,
            1,
            identity=self.preview["identity"],
            log=quiet,
            **opts,
        )

    def export(self, fit, **opts):
        return paired.export(
            self.v, fit["id"], digest=fit["digest"], reviewed=True, log=quiet, **opts
        )

    def test_automatic_save_reopen_and_independent_manual_fit(self):
        self.assertEqual(paired.history(self.v), [])
        self.assertEqual(self.preview["marker"], "DNA")
        self.assertIsNone(self.preview["moving_pixel"])
        np.testing.assert_array_equal(
            decode(self.preview["fixed"]), display(self.dna)[0]
        )
        np.testing.assert_array_equal(decode(self.preview["moving"]), self.rgb)
        auto = self.fit(automatic=True)
        self.assertGreater(auto["fit"]["score"], 0.85)
        self.assertTrue(any("calibration" in s for s in auto["fit"]["warnings"]))
        manual = self.fit()
        self.assertEqual(manual["matches"], 4)
        self.assertLess(manual["fit"]["landmark_rms_px"], 1e-8)
        self.assertCountEqual(paired.history(self.v), [auto["id"], manual["id"]])
        reopened = VirtualImage(self.v.folder)
        for fit in (auto, manual):
            path = Path(fit["path"]) / "transform.json"
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(), fit["digest"]
            )
            self.assertEqual(paired.load(reopened, fit["id"], log=quiet), fit)

    def test_native_crops_reviewed_story_and_registered_pixels(self):
        fit = self.fit()
        for x, left in [(0, 0), (400, 144), (799, 288)]:
            crop = paired.detail(self.v, fit["id"], fit["digest"], x, 199)
            self.assertEqual(crop["rect"], [left, 0, 512, 224])
            np.testing.assert_array_equal(
                decode(crop["aligned"]), self.expected[:, left : left + 512]
            )
            np.testing.assert_array_equal(
                decode(crop["fixed"]), display(self.dna[:, left : left + 512])[0]
            )
        with self.assertRaises(ValueError):
            paired.detail(self.v, fit["id"], fit["digest"], 800, 0)
        report = self.export(
            fit, image=True, story=True, channels=[1, 0], points=self.points
        )
        out = Path(report["path"])
        self.assertEqual(report["transform_sha256"], fit["digest"])
        self.assertEqual(
            read(out / "review.json"), {k: v for k, v in report.items() if k != "path"}
        )
        self.assertTrue((out / "paired.html").is_file())
        story = read(out / "paired.json")
        self.assertEqual(story["channels"], ["DNA", "CK", "H&E · registered"])
        self.assertEqual((story["width"], story["height"]), (200, 56))
        np.testing.assert_array_equal(
            tf.imread(out / "registered.ome.tif"), self.expected
        )
        mapped = out / "mapped" / "points.csv"
        with mapped.open(encoding="utf8") as f:
            cell = next(csv.DictReader(f))
        self.assertEqual(cell["id"], "008")
        np.testing.assert_allclose([float(cell["x"]), float(cell["y"])], [102, 36])
        reverse = self.export(fit, points=mapped, inverse=True)
        self.assertNotEqual(reverse["path"], report["path"])
        with (Path(reverse["path"]) / "mapped" / "points.csv").open(
            encoding="utf8"
        ) as f:
            original = next(csv.DictReader(f))
        np.testing.assert_allclose(
            [float(original["x"]), float(original["y"])], [91, 29]
        )
        self.assertEqual(self.points.read_text(encoding="utf8"), "id,x,y\n008,91,29\n")
        np.testing.assert_array_equal(tf.imread(self.companion), self.rgb)

    def test_serial_sections_allow_regions_but_block_cells_and_labels(self):
        fit = self.fit(section="serial", kind="IHC")
        self.assertTrue(any("different cells" in s for s in fit["fit"]["warnings"]))
        for kw in ({"points": self.points}, {"mask": self.source}):
            for inverse in (True, False):
                with self.assertRaisesRegex(ValueError, "serial"):
                    self.export(fit, inverse=inverse, **kw)
        roi = self.root / "region.geojson"
        roi.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [25, 30]},
                        }
                    ],
                }
            ),
            encoding="utf8",
        )
        with self.assertRaisesRegex(ValueError, "serial"):
            self.export(fit, rois=roi)
        ring = [[20, 30], [60, 30], [60, 70], [20, 30]]
        roi.write_text(
            json.dumps({"type": "Polygon", "coordinates": [ring]}), encoding="utf8"
        )
        out = Path(self.export(fit, rois=roi, story=True)["path"])
        mapped = read(out / "mapped" / "rois.geojson")
        np.testing.assert_allclose(mapped["coordinates"][0], np.array(ring) + [11, 7])
        self.assertEqual(read(out / "paired.json")["companion"], "IHC · serial section")

    def test_reject_changed_inspection_or_stale_inputs(self):
        for channel, pixel in [(0, None), (1, 0.25)]:
            with self.assertRaises(ValueError):
                paired.fit(
                    self.v,
                    self.companion,
                    channel,
                    identity=self.preview["identity"],
                    pixel=pixel,
                    log=quiet,
                )
        self.assertFalse(paired.history(self.v))
        fit = self.fit()
        manifest = self.v.folder / "project.json"
        original = manifest.read_bytes()
        manifest.write_bytes(original + b"\n")
        with self.assertRaises(ValueError):
            paired.load(self.v, fit["id"], log=quiet)
        manifest.write_bytes(original)
        for path in [self.source, self.companion]:
            stat = path.stat()
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
            with self.assertRaises(ValueError):
                self.export(fit, points=self.points)
            with self.assertRaises(ValueError):
                self.fit()
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    def test_review_digest_and_failed_export_cleanup(self):
        fit = self.fit()
        for digest, reviewed in [(fit["digest"], False), ("invalid", True)]:
            with self.assertRaises(ValueError):
                paired.export(
                    self.v,
                    fit["id"],
                    digest=digest,
                    reviewed=reviewed,
                    story=True,
                    log=quiet,
                )
        for options in [
            {},
            {"story": True, "scale": 3, "points": self.points},
            {"story": True, "channels": [2]},
        ]:
            with self.assertRaises(ValueError):
                self.export(fit, **options)
        self.assertFalse(list(Path(fit["path"]).glob("Export-*")))
        file = Path(fit["path"]) / "transform.json"
        file.write_bytes(file.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            self.export(fit, points=self.points)
        with self.assertRaises(ValueError):
            paired.load(self.v, fit["id"], log=quiet)

    def test_manual_rigid_calibration_between_native_and_preview_pixels(self):
        companion = self.root / "gray.ome.tif"
        tf.imwrite(
            companion,
            np.repeat(np.repeat(self.dna, 2, axis=0), 2, axis=1),
            metadata={"axes": "YX", "PhysicalSizeX": 0.25, "PhysicalSizeY": 0.25},
        )
        preview = paired.inspect_pair(self.v, companion, 1, log=quiet)
        self.assertEqual(preview["moving_shape"], [448, 1600])
        self.assertEqual(decode(preview["moving"]).shape, (420, 1500, 3))
        fixed = np.array([[82, 56], [601, 173]])
        moving = (fixed + 0.5) * (1500 / 800) - 0.5
        fit = paired.fit(
            self.v,
            companion,
            1,
            identity=preview["identity"],
            mode="rigid",
            fixed_points=fixed,
            moving_points=moving,
            kind="Other",
            log=quiet,
        )
        self.assertLess(fit["fit"]["landmark_rms_px"], 1e-8)
        out = Path(self.export(fit, image=True)["path"])
        np.testing.assert_array_equal(tf.imread(out / "registered.ome.tif"), self.dna)


if __name__ == "__main__":
    unittest.main()
