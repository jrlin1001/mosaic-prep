"""CPU regression tests for watershed segmentation and nuclear expansion."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import tifffile as tf
from skimage.segmentation import expand_labels as reference_expansion

from classical import expand_labels
from preview import preview
from segment import segment, sha


def quiet(*args):
    pass


class Image:
    def __init__(self):
        self.names = ["DNA", "Membrane"]
        self.settings = {"workers": 2}
        self.h = self.w = 512
        y, x = np.indices((self.h, self.w))
        self.image = np.zeros((self.h, self.w), dtype="uint16")
        # Cross a corner and each type of seam. Include two touching nuclei.
        self.centers = [
            (256, 256),
            (250, 52),
            (80, 250),
            (380, 394),
            (380, 409),
            (60, 30),
        ]
        for cy, cx in self.centers:
            self.image[(x - cx) ** 2 + (y - cy) ** 2 <= 9**2] = 4280
        self.reads = []

    def read(self, channel, x, y, w, h):
        self.reads.append((w, h))
        return self.image[y : y + h, x : x + w]

    def verify(self):
        pass


class ClassicalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.v = Image()

    def run_watershed(self, name, **kwargs):
        out = self.root / name
        result = segment(self.v, out, model="watershed", log=quiet, **kwargs)
        labels = tf.imread(out / "labels.tif")
        self.assertEqual(result["mask_sha256"], sha(out / "labels.tif"))
        self.assertEqual(result, json.loads((out / "segmentation.json").read_text()))
        return result, labels

    def test_watershed_tiled_and_preview(self):
        r, mask = self.run_watershed("tiled", tile=256)
        self.assertEqual(r["kind"], "nuclei")
        self.assertEqual(r["count"], 6)
        self.assertEqual(r["matched_across_windows"], 5)
        self.assertEqual(r["watershed"]["threshold_native"], 2140)
        self.assertTrue(all(max(shape) <= 256 + 2 * 64 for shape in self.v.reads))
        self.assertEqual({mask[c] for c in self.v.centers}, set(range(1, 7)))
        self.assertTrue(np.all(mask[252:260, 252:260] == mask[256, 256]))
        _, whole = self.run_watershed("whole", tile=512)
        np.testing.assert_array_equal(whole, mask)
        grown, cells = self.run_watershed("grown", tile=256, expansion=12)
        self.assertEqual(grown["kind"], "cells")
        self.assertEqual(grown["expansion_px"], 12)
        self.assertEqual(grown["nuclei_sha256"], r["mask_sha256"])
        np.testing.assert_array_equal(cells, reference_expansion(mask, 12))
        result = preview(
            self.v,
            (200, 200),
            {"channel": 0, "model": "watershed", "expansion": 8},
            log=quiet,
        )
        self.assertEqual(result["objects"], 6)
        self.assertTrue(result["data"].startswith("iVBOR"))

    def test_growth_matches_untiled_edt_including_ties(self):
        labels = np.zeros((193, 203), dtype="uint32")
        labels[33, 27] = 11
        labels[33, 39] = 23
        labels[98:104, 114:119] = 83532
        labels[0, 0] = 5
        labels[-1, -1] = 2
        path = self.root / "labels.tif"
        for radius in (1, 12, 100):
            tf.imwrite(path, labels)
            expand_labels(path, radius, tile=33, log=quiet)
            np.testing.assert_array_equal(
                tf.imread(path), reference_expansion(labels, radius)
            )
        tf.imwrite(path, labels)
        with self.assertRaisesRegex(RuntimeError, "aborted"):
            expand_labels(path, 7, log=Mock(side_effect=RuntimeError("aborted")))
        np.testing.assert_array_equal(tf.imread(path), labels)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_sparse_signal_and_rejections(self):
        self.v.image.fill(0)
        self.v.image[252:262, 252:262] = 200
        r, _ = self.run_watershed("sparse", tile=256)
        self.assertEqual(r["count"], 1)
        with self.assertRaisesRegex(ValueError, "no objects"):
            self.run_watershed("empty", min_size=200)
        self.v.image.fill(5)
        with self.assertRaisesRegex(ValueError, "dynamic range"):
            self.run_watershed("uniform")
        for custom in (
            {"expansion": -1},
            {"expansion": 101},
            {"expansion": True},
            {"expansion": 1.2},
            {"secondary": 1},
            {"device": "cuda"},
        ):
            with self.assertRaises(ValueError):
                self.run_watershed("invalid", **custom)
        with self.assertRaisesRegex(ValueError, "Expansion"):
            segment(self.v, self.root / "invalid", model="cyto3", expansion=20)
        self.assertFalse((self.root / "invalid").exists())

    def test_nuclear_cellpose_expansion_uses_global_ids(self):
        import torch

        device = torch.device("cpu")
        model = SimpleNamespace(
            gpu=False,
            device=device,
            net=Mock(device=device),
            pretrained_model="fixture",
            eval=lambda image, **kw: ((image > 0).astype("uint32"),),
        )
        self.v.image.fill(0)
        self.v.image[240:275, 245:270] = 256
        path = self.root / "cp"
        digest = "89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303"
        with (
            patch("cellpose.models.model_path", return_value="fixture"),
            patch("cellpose.models.CellposeModel", return_value=model),
            patch(
                "segment.sha",
                side_effect=lambda p: digest if str(p) == "fixture" else sha(p),
            ),
            patch("torch.set_num_threads"),
        ):
            r = segment(self.v, path, model="nuclei", tile=256, expansion=8, log=quiet)
        self.assertEqual((r["kind"], r["count"]), ("cells", 1))
        np.testing.assert_array_equal(
            tf.imread(path / "labels.tif"),
            reference_expansion((self.v.image > 0).astype("uint32"), 8),
        )


if __name__ == "__main__":
    unittest.main()
