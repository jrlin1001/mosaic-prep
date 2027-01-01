"""The slide comparison uses the saved transform without editing or exporting it."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tifffile as tf

import paired
from pairview import preview
from stitched import import_stitched
from test_paired import decode, quiet


class PairView(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        rng = np.random.default_rng(42)
        data = rng.integers(0, 256, (2, 192, 288), dtype=np.uint8)
        tf.imwrite(root / "if.ome.tif", data, metadata={"axes": "CYX"})
        self.v = import_stitched(
            root / "if.ome.tif",
            root / "project",
            pixel=0.5,
            anchor=0,
            names=["DNA", "CK"],
            log=quiet,
        )

        self.path = root / "stain.ome.tif"
        stain = data[0, 10:170, 14:270].astype(float) / 255
        self.rgb = np.rint(255 * np.exp(-stain[..., None] * [1.25, 1.42, 0.52])).astype(
            "uint8"
        )
        self.level = self.rgb[::2, ::2].copy()
        with tf.TiffWriter(self.path, ome=True) as writer:
            kw = {"tile": (64, 64), "photometric": "rgb", "compression": "deflate"}
            writer.write(self.rgb, subifds=1, metadata={"axes": "YXS"}, **kw)
            writer.write(self.level, subfiletype=1, **kw)

    def fit(self, pixel=None):
        info = paired.inspect_pair(self.v, self.path, 0, pixel=pixel, log=quiet)
        xy = np.array([[18, 12], [150, 38], [35, 134], [216, 146]])
        fit = paired.fit(
            self.v,
            self.path,
            0,
            identity=info["identity"],
            pixel=pixel,
            fixed_points=(xy + [14, 10]).tolist(),
            moving_points=xy.tolist(),
            section="serial",
            kind="IHC",
            log=quiet,
        )
        return {
            "id": fit["id"],
            "digest": fit["digest"],
            "rect": [14, 10, 256, 160],
            "scale": 1,
            "aligned": True,
        }

    def test_saved_fit_and_original(self):
        d = self.fit()
        folder = self.v.folder / d["id"]
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        result = preview(self.v, d)
        self.assertEqual(result["kind"], "IHC")
        self.assertEqual(result["section"], "serial")
        self.assertFalse(result["calibrated"])
        np.testing.assert_array_equal(decode(result["data"]), self.rgb)
        d.update(aligned=False, rect=[0, 0, 288, 192])
        image = decode(preview(self.v, d)["data"])
        np.testing.assert_array_equal(image[:160, :256], self.rgb)
        self.assertTrue((image[160:] == 255).all())
        self.assertTrue((image[:, 256:] == 255).all())
        self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})

    def test_preview_uses_pyramid_on_both_sides(self):
        d = self.fit()
        d.update(scale=2)
        np.testing.assert_array_equal(decode(preview(self.v, d)["data"]), self.level)
        d.update(aligned=False, rect=[0, 0, 256, 160])
        np.testing.assert_array_equal(decode(preview(self.v, d)["data"]), self.level)
        d.update(rect=[2, 4, 99, 17])
        self.assertEqual(decode(preview(self.v, d)["data"]).shape, (9, 50, 3))

    def test_original_matches_physical_spacing(self):
        d = self.fit(pixel=1.0)
        d.update(aligned=False, scale=2, rect=[0, 0, 256, 160])
        result = preview(self.v, d)
        self.assertTrue(result["calibrated"])
        np.testing.assert_array_equal(decode(result["data"]), self.rgb[:80, :128])

    def test_invalid_requests_and_changed_companion(self):
        d = self.fit()
        for change in (
            {"id": "../fit"},
            {"digest": "wrong"},
            {"rect": [-1, 0, 1, 2]},
            {"aligned": 1},
            {"scale": 3},
            {"rect": [0, 0, 100000, 100000]},
            {"rect": [0, 0]},
            {"rect": [1.5, 2, 3, 4]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                preview(self.v, d | change)
        t = self.path.stat().st_mtime_ns + 10_000_000
        os.utime(self.path, ns=(t, t))
        with self.assertRaisesRegex(ValueError, "changed"):
            preview(self.v, d)
