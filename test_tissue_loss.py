"""File-backed controls for registration-aware tissue support."""

import base64
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import tifffile as tf

from orion import inspect_base
from segment import sha
from source import describe, labels, save, stamp
from virtual import VirtualImage
import tissue_loss as tl


def quiet(*args):
    pass


def nuclei(h=417, w=541):
    rng = np.random.default_rng(813)
    a = np.full((h, w), 400, np.float32)
    for cy in range(9, h, 19):
        for cx in range(9, w, 19):
            dy, dx = rng.integers(-4, 5, 2)
            cv2.ellipse(
                a,
                (int(cx + dx), int(cy + dy)),
                (5, 7),
                float(rng.uniform(0, 180)),
                0,
                360,
                float(rng.uniform(8000, 35000)),
                -1,
            )
    a = cv2.GaussianBlur(a, (0, 0), 1.3)
    a += rng.normal(0, 10, a.shape)
    return a.astype(np.uint16)


def project(folder, arrays, offsets=None, stitched=True):
    folder.mkdir()
    groups = []
    for i, image in enumerate(arrays):
        name = folder / f"cycle{i + 1}.ome.tif"
        tf.imwrite(
            name,
            image,
            ome=True,
            photometric="minisblack",
            metadata={
                "axes": "YX",
                "PhysicalSizeX": 0.65,
                "PhysicalSizeY": 0.65,
                "Channel": {"Name": [f"DNA_{i + 1}"]},
            },
        )
        groups.append(inspect_base(name) if stitched else describe(name))
    offsets = offsets or [[0, 0] for g in groups]
    save(
        folder / "project.json",
        dict(
            groups=groups,
            shape=list(arrays[0].shape),
            warnings=[],
            settings=dict(
                correction="none", names=labels(groups), anchor=0, pixel=0.65
            ),
            sources=stamp(groups),
            alignment=[dict(positions_yx=[p]) for p in offsets],
        ),
    )
    return VirtualImage(folder)


class TissueLoss(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ref = nuclei()

    def run_pair(self, moving, name="pair", labels_file=None, **kw):
        v = project(self.root / name, [self.ref, moving], **kw)
        output = self.root / (name + "-qc")
        report = tl.detect(v, 0, 1, output, labels_file, log=quiet)
        self.assertEqual(report, json.loads((output / "loss.json").read_text()))
        self.assertEqual(
            report["counts"]["background"] + report["reference_samples"],
            ((v.w + 3) // 4) * ((v.h + 3) // 4),
        )
        with (output / "regions.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), report["region_count"])
            self.assertEqual(sum(int(r["w"]) * int(r["h"]) for r in rows), v.w * v.h)
            for k, n in report["counts"].items():
                self.assertEqual(n, sum(int(r[k]) for r in rows))
        if report["reference_samples"]:
            self.assertAlmostEqual(sum(report["fractions"].values()), 1)
        return output, report

    def test_gain_and_background(self):
        self.ref[:75] = 400
        output, r = self.run_pair(self.ref // 4)
        self.assertGreater(r["fractions"]["retained"], 0.998)
        self.assertEqual(r["counts"]["candidate"], 0)
        self.assertTrue((np.load(output / "loss.npy")[:10, :] == tl.BACKGROUND).all())
        self.assertIsNone(r["cells"])
        self.assertFalse(r["cell_counts"])

    def test_known_signal_loss(self):
        altered = self.ref.copy()
        altered[95:265, 112:326] = 400
        ids = np.zeros(self.ref.shape, np.uint32)
        ids[150:170, 175:190] = 1
        ids[280:315, 415:440] = 2
        p = self.root / "labels.tif"
        tf.imwrite(p, ids)
        before = sha(p)
        folder, r = self.run_pair(altered, labels_file=p)
        self.assertEqual(before, sha(p))
        self.assertEqual(r["labels_sha256"], before)
        grid = np.load(folder / "loss.npy")
        y, x = np.indices(grid.shape) * 4 + 2
        inner = (y >= 128) & (y < 233) & (x >= 145) & (x < 293)
        unchanged = (y < 95) | (y >= 265) | (x < 112) | (x >= 326)
        self.assertGreater((grid[inner] == tl.CANDIDATE).mean(), 0.95)
        self.assertLess((grid[unchanged] == tl.CANDIDATE).mean(), 0.001)
        self.assertEqual(r["cell_counts"]["candidate"], 1)
        with (folder / "cells.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
            self.assertEqual([a["status"] for a in rows], ["candidate", "retained"])
            self.assertEqual([a["CellID"] for a in rows], ["1", "2"])
        encoded = tl.overlay(folder, [100, 90, 260, 225], 260, 225)
        buf = np.frombuffer(base64.b64decode(encoded), np.uint8)
        colors = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
        np.testing.assert_array_equal(colors[70, 80], [111, 82, 255, 174])
        self.assertEqual(colors.shape, (225, 260, 4))
        with self.assertRaises(ValueError):
            tl.overlay(folder, [100, 90, 260, 400], 260, 400)

    def test_uncovered_raw_and_stitched(self):
        p = self.root / "labels.tif"
        ids = np.zeros(self.ref.shape, np.uint32)
        ids[175:192, 28:40] = 1
        ids[280:315, 415:440] = 2
        tf.imwrite(p, ids)
        for stitched in [False, True]:
            folder, r = self.run_pair(
                self.ref[:, 80:],
                str(stitched),
                p,
                offsets=[[0, 0], [0, 80]],
                stitched=stitched,
            )
            grid = np.load(folder / "loss.npy")
            self.assertTrue((grid[:, :20] == tl.UNCOVERED).all())
            self.assertEqual(r["cell_counts"]["uncovered"], 1)
            self.assertEqual(r["counts"]["candidate"], 0)
            self.assertEqual(r["cell_counts"]["retained"], 1)

    def test_geometric_coverage_follows_local_revision(self):
        from local_registration import revise

        v = project(
            self.root / "pair", [self.ref, self.ref[:, 80:]], offsets=[[0, 0], [0, 80]]
        )
        moved = revise(
            v,
            self.root / "revised",
            0,
            1,
            [{"x": 118, "y": 210, "dx": 22, "dy": 0}],
            160,
            log=quiet,
        )
        self.assertTrue(tl._coverage(v, 1, (85, 210, 1, 1))[0, 0])
        self.assertFalse(tl._coverage(moved, 1, (85, 210, 1, 1))[0, 0])
        self.assertTrue(tl._coverage(moved, 1, (85, 10, 1, 1))[0, 0])
        output = self.root / "moved"
        tl.detect(moved, 0, 1, output, log=quiet)
        self.assertEqual(np.load(output / "loss.npy")[52, 21], tl.UNCOVERED)

    def test_shift_and_global_loss_are_indeterminate(self):
        moving = np.roll(self.ref, (5, 7), axis=(0, 1))
        _, r = self.run_pair(moving, "offset")
        self.assertGreater(r["fractions"]["uncertain"], 0.85)
        self.assertEqual(r["counts"]["candidate"], 0)
        for name, blank in [
            ("blank", np.zeros_like(self.ref)),
            ("low", self.ref // 200),
        ]:
            _, r = self.run_pair(blank, name)
            self.assertEqual(r["fractions"]["uncertain"], 1)
            self.assertTrue(r["warnings"])
            self.assertEqual(r["counts"]["candidate"], 0)

    def test_local_fading_and_absent_reference(self):
        dim = self.ref.copy()
        dim[80:320, 140:300] //= 100
        out, r = self.run_pair(dim, "attenuated")
        # Despite near extinction in this rectangle, the DNA pattern still matches.
        self.assertTrue((np.load(out / "loss.npy")[30:70, 45:65] == tl.UNCERTAIN).all())
        self.ref[:] = 0
        out, r = self.run_pair(dim, "blankref")
        self.assertEqual(r["reference_samples"], 0)
        self.assertTrue(r["warnings"])

    def test_block_independence_and_overlap(self):
        a = self.ref.copy()
        a[80:215, 150:360] = 0
        whole, _ = self.run_pair(a, "whole")
        # Small blocks stress the halo, coordinate origin and partial final bins.
        original = tl._blocks

        def small(w, h, block=128):
            return original(w, h, block)

        with patch.object(tl, "_blocks", small):
            chunks, _ = self.run_pair(a, "chunks")
        np.testing.assert_array_equal(
            np.load(whole / "loss.npy"), np.load(chunks / "loss.npy")
        )

    def test_guard_changed_inputs_and_invalid_mask(self):
        v = project(self.root / "run", [self.ref, self.ref])
        target = self.root / "report"
        empty = self.root / "bad.tif"
        tf.imwrite(empty, np.zeros_like(self.ref))
        with self.assertRaises(ValueError):
            tl.detect(v, 0, 1, target, empty, log=quiet)
        self.assertFalse(target.exists())
        with self.assertRaises(ValueError):
            tl.detect(v, 0, 0, target, log=quiet)
        target.mkdir()
        with self.assertRaises(FileExistsError):
            tl.detect(v, 0, 1, target, log=quiet)
        (v.folder / "cycle2.ome.tif").unlink()
        with self.assertRaises((FileNotFoundError, ValueError)):
            tl.detect(v, 0, 1, self.root / "other", log=quiet)


if __name__ == "__main__":
    unittest.main()
