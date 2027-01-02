"""Rotation, full-resolution export and saved-mask integration regressions."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import tifffile as tf
from scipy.ndimage import rotate, shift

import batch
import batch_manager
import cycle_rotation
from project import build
from segment import sha
from stitched import export_ome, import_stitched
from test_classical import Image
from test_tissue_loss import nuclei
from tiff_storage import PRESETS, mask_map, mask_region, write_mask
from tissue_loss import _coverage
from virtual import VirtualImage
from workflow import analyze, current


def quiet(*args):
    pass


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_angles_and_blank(self):
        a = nuclei(512, 511)
        for angle in [-1.4, -0.25, 0, 0.15, 1.1]:
            b = shift(rotate(a, angle, reshape=False, order=1), (3, -4), order=1)
            self.assertAlmostEqual(cycle_rotation.estimate(a, b), -angle, delta=0.025)
        self.assertIsNone(cycle_rotation.estimate(a, np.zeros_like(a)))
        self.assertIsNone(cycle_rotation.estimate(a, a[:40]))

    def test_rotation_requires_consistent_evidence(self):
        reader = SimpleNamespace(
            metadata=SimpleNamespace(origin=np.zeros(2), size=(960, 960)),
            thumbnail_scale=0.1,
            thumbnail=None,
        )
        layer = SimpleNamespace(
            reader=reader,
            reference_aligner=SimpleNamespace(reader=reader),
            cycle_offset=np.zeros(2),
            workers=1,
            metadata=reader.metadata,
            overlap=lambda i: (i, None, None),
            pair=lambda pos: None,
        )
        for coarse, angles in [
            (None, [1, 1, None, None]),
            (None, [1, -1, 2, -2]),
            (None, [6, 6, 6, 6]),
            (1, [-1, -1, -1, -1]),
        ]:
            with (
                patch.object(cycle_rotation, "estimate", side_effect=[coarse, *angles]),
                patch.object(cycle_rotation, "candidates", return_value=range(4)),
                patch.object(cycle_rotation, "centers", return_value=None),
            ):
                result = cycle_rotation.check(layer)
                self.assertEqual(result["status"], "inconclusive")
                self.assertEqual(result["applied_deg"], 0.0)

    def test_registration_reopen_and_coverage(self):
        raw = self.root / "raw_grid"
        image = nuclei(972, 972)
        rng = np.random.default_rng(4192)
        for i, a in enumerate([image, rotate(image, 0.8, reshape=False, order=1)]):
            d = raw / f"cycle{i:02d}"
            d.mkdir(parents=True)
            for y, x in np.ndindex(2, 2):
                block = a[384 * y : 384 * y + 512, 384 * x : 384 * x + 512].astype(
                    float
                )
                block += rng.normal(0, 10, block.shape)
                tf.imwrite(
                    d / f"r{y}_c{x}.ome.tif",
                    block.clip(0, 65535).astype("u2"),
                    metadata={
                        "axes": "YX",
                        "PhysicalSizeX": 0.65,
                        "PhysicalSizeY": 0.65,
                    },
                )
        views = {}
        for mode in ["off", "check", "auto"]:
            path = self.root / mode
            build(raw, path, {"correction": "none", "rotation": mode}, quiet)
            views[mode] = VirtualImage(path)
        v = views["auto"]
        r = v.meta["alignment"][1]["rotation"]
        self.assertEqual(r["status"], "corrected")
        self.assertAlmostEqual(r["applied_deg"], -0.8, delta=0.03)
        self.assertEqual(
            views["check"].meta["alignment"][1]["rotation"]["status"], "detected"
        )
        np.testing.assert_array_equal(views["check"].read(1), views["off"].read(1))

        def corr(view):
            x, y = [view.read(c)[32:-32, 32:-32].ravel() for c in [0, 1]]
            return np.corrcoef(x, y)[0, 1]

        self.assertGreater(corr(v), 0.98)
        self.assertGreater(corr(v), corr(views["off"]))
        support = _coverage(v, 1, (0, 0, v.w, v.h))
        self.assertTrue(support[65:-65, 65:-65].all())
        self.assertTrue((v.read(1)[~support] == 0).all())
        self.assertFalse(support.all())
        path = export_ome(
            v, self.root / "corrected.ome.tiff", quiet, compression="compact"
        )
        np.testing.assert_array_equal(tf.imread(path)[1], v.read(1))

    def test_saved_labels_remeasure(self):
        raw = self.root / "image.ome.tiff"
        image = Image().image
        tf.imwrite(
            raw,
            image,
            metadata={"axes": "YX", "PhysicalSizeX": 0.5, "PhysicalSizeY": 0.5},
        )
        v = import_stitched(raw, self.root / "proj", anchor=0)
        cfg = {
            "model": "watershed",
            "mask_compression": "compact",
            "tile": 256,
            "expansion": 5,
        }
        analyze(v, {"segmentation": cfg}, quiet)
        out = current(v)
        meta = json.loads((out / "segmentation.json").read_text())
        path = out / "labels.tif"
        self.assertEqual(meta["mask_sha256"], sha(path))
        self.assertGreater(meta["mask_original_bytes"], meta["mask_bytes"])
        analyze(v, {"mode": "quant"}, quiet)
        self.assertEqual(
            (out / "cells.csv").read_bytes(), (current(v) / "cells.csv").read_bytes()
        )

    def test_mask_roundtrip_and_failure(self):
        a = np.zeros((535, 725), np.uint32)
        a[490:524, 420:706] = 123456789
        src = self.root / "labels.tif"
        tf.imwrite(src, a)
        for name in PRESETS:
            dst = write_mask(src, self.root / (name + ".tif"), name)
            m = mask_map(dst)
            np.testing.assert_array_equal(m, a)
            m._mmap.close()
            y, x = slice(456, 531, 3), slice(90, 713, 3)
            np.testing.assert_array_equal(mask_region(dst, y, x), a[y, x])
            with self.assertRaises(FileExistsError):
                write_mask(src, dst, name)
        with self.assertRaises(ValueError):
            write_mask(src, self.root / "lossy.tif", "jpeg")
        with (
            patch("tiff_storage.tf.imwrite", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            write_mask(src, src, "fast", replace=True)
        np.testing.assert_array_equal(tf.imread(src), a)

    def test_ome_level_zero(self):
        raw = self.root / "slide.ome.tiff"
        image = np.random.default_rng(22).integers(
            0, 65536, (2, 523, 711), dtype=np.uint16
        )
        tf.imwrite(
            raw,
            image,
            metadata={
                "axes": "CYX",
                "PhysicalSizeX": 0.65,
                "PhysicalSizeY": 0.65,
                "Channel": {"Name": ["DNA", "CD45"]},
            },
            photometric="minisblack",
        )
        v = import_stitched(raw, self.root / "image")
        for name in PRESETS:
            path = export_ome(
                v, self.root / (name + ".ome.tiff"), quiet, compression=name
            )
            with tf.TiffFile(path) as f:
                self.assertTrue(f.is_ome and f.is_bigtiff and f.pages[0].is_tiled)
                self.assertEqual(len(f.series[0].levels), 1)
                self.assertEqual(
                    int(f.pages[0].compression),
                    {"none": 1, "lzw": 5, "fast": 32946, "compact": 32946}[name],
                )
                self.assertIn('Name="CD45"', f.ome_metadata)
                self.assertIn('PhysicalSizeX="0.65"', f.ome_metadata)
                np.testing.assert_array_equal(f.asarray(), image)
        with self.assertRaises(ValueError):
            export_ome(v, self.root / "bad.ome.tif", quiet, compression="jpeg")

    def test_batch_modes(self):
        slide = {"id": "raw", "kind": "raw", "path": str(self.root)}
        recipe = {
            "analysis": "watershed",
            "mask_compression": "compact",
            "rotation": "auto",
            "ome": True,
            "ome_compression": "lzw",
        }
        plan = batch_manager.configure([slide], recipe)["slides"][0]
        stages = dict(batch._plan(plan))
        self.assertEqual(stages["assemble"]["rotation"], "auto")
        self.assertEqual(stages["segment"]["mask_compression"], "compact")
        self.assertEqual(stages["ome"], {"compression": "lzw"})
        for key in ("rotation", "mask_compression", "ome_compression"):
            with self.assertRaises(ValueError):
                batch_manager.configure([slide], {key: "invalid"})
