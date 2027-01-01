"""Local correction checks. Opt in to public image tests with the paths in LOCAL.md."""

import base64
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile as tf

import local_registration as local
import registration_qc as qc
from segment import sha
from source import discover, save
from stitched import import_stitched
from test_orion import write_stack
from test_registration_qc import quiet, write_project
from virtual import VirtualImage
from workflow import append, current


def mark(x, y, dx, dy):
    return {"x": x, "y": y, "dx": dx, "dy": dy}


def paired(root, a, b):
    for i, image in enumerate((a, b)):
        write_stack(root / f"cycle{i}.ome.tif", image, ["DNA", "CK"])
    parent = import_stitched(root / "cycle0.ome.tif", root / "base")
    return append(
        parent,
        root / "cycle1.ome.tif",
        root / "pair",
        stitched_input=True,
        offset_yx=(0, 0),
        log=quiet,
    )


def shear(root, pixels):
    # The deformation is independent of the correction model. At each row
    # sample DNA and CK with a known sinusoidal horizontal translation.
    root.mkdir(parents=True, exist_ok=True)
    h, w = pixels.shape[1:]
    y, x = np.mgrid[:h, :w].astype("float32")

    def offset(y):
        return 6.0 * np.sin(2 * np.pi * y / h)

    moved = np.stack([cv2.remap(b, x - offset(y), y, cv2.INTER_LINEAR) for b in pixels])
    v = paired(root, pixels, moved)
    points = [
        mark(i, j, -float(offset(j)), 0)
        for i in range(60, w, 120)
        for j in range(60, h, 120)
    ]
    child = local.revise(v, root / "shear", 0, 2, points, 500, log=quiet)
    mx, my = local.coordinates(child, 1, 0, 0, w, h)
    np.testing.assert_array_equal(my, y)
    # Exclude a 100-pixel margin, and test away from the fitted landmarks.
    inside = np.s_[100:-100, 100:-100]
    offset_error = np.abs((mx - x - offset(y))[inside])
    q = float(np.percentile(offset_error, 95))
    mae = []
    for c in range(2):
        target = pixels[c][inside].astype(float)
        before = np.abs(target - v.read(c + 2)[inside]).mean()
        after = np.abs(target - child.read(c + 2)[inside]).mean()
        mae.append(float(after / before))
    return q, mae


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        rng = np.random.default_rng(1963)
        self.a = rng.integers(0, 65536, (2, 282, 2292), dtype=np.uint16)
        self.v = paired(self.path, self.a, self.a)
        self.points = [
            mark(300, 100, 7, -6),
            mark(815, 140, -7, 3),
            mark(2048, 190, 6, 8),
        ]

    def test_spatial_extent_all_channels_and_blocks(self):
        v = self.v
        corrected = local.revise(
            v, self.path / "rev", 0, 2, self.points, 535, log=quiet
        )
        for c in (0, 1):
            img = corrected.read(c + 2)
            np.testing.assert_array_equal(corrected.read(c), self.a[c])
            np.testing.assert_array_equal(img[:, 1400:1500], self.a[c, :, 1400:1500])
            for m in self.points:
                x, y, dx, dy = m.values()
                self.assertEqual(img[y, x], self.a[c, y - dy, x - dx])
            # A different request tiling gives identical pixels at both
            # chunk transitions and the 2048 px VirtualImage boundary.
            for x in (745, 2022):
                np.testing.assert_array_equal(
                    corrected.read(c + 2, x, 8, 178, 160), img[8:168, x : x + 178]
                )
            np.testing.assert_array_equal(
                corrected.read(c + 2, scale=2),
                np.rint(img.reshape(141, 2, 1146, 2).mean(axis=(1, 3))),
            )
        np.testing.assert_array_equal(v.read(2), self.a[0])

    def test_preview_is_non_destructive_and_matches_saved_image(self):
        v = self.v
        original = sha(v.folder / "project.json")
        (v.folder / "Cells-1").mkdir()
        save(v.folder / "analysis.json", {"run": "Cells-1", "project_sha256": original})
        options = ([mark(800, 150, 2.2, -1.45)], 270)
        b = local.preview(v, 0, 2, *options, point=[805, 130])
        self.assertTrue(base64.b64decode(b["moving"]).startswith(b"\x89PNG"))
        self.assertNotEqual(b["reference"], b["moving"])
        self.assertFalse(v.local_warps[1])
        corrected = local.revise(v, self.path / "fix", 0, 2, *options, log=quiet)
        self.assertEqual(qc.preview(corrected, 0, 2, point=[805, 130]), b)
        self.assertEqual(sha(v.folder / "project.json"), original)
        self.assertEqual(current(v), v.folder / "Cells-1")
        self.assertIsNone(current(corrected))
        self.assertEqual(
            corrected.meta["registration_edits"][-1]["parent_sha256"], original
        )
        with self.assertRaises(FileExistsError):
            local.revise(v, corrected.folder, 0, 2, *options)

    def test_raw_profile_and_global_edit(self):
        for i in range(1, 3):
            folder = self.path / f"cycle{i:02d}"
            folder.mkdir()
            for col in (0, 1):
                raw = self.a[:, :, col * 220 : (col + 1) * 220]
                write_stack(folder / f"r01_c{col + 1:02d}.ome.tif", raw, ["DNA", "CK"])
        v = write_project(self.path / "raw", discover(self.path), [[0, 0], [0, 220]])
        f = v.folder / "flat_02_01.tif"
        tf.imwrite(f, np.full((282, 220), 2, dtype=np.float32))
        v.meta["fitted_profiles"] = {f.name: [f.stat().st_size, f.stat().st_mtime_ns]}
        extra = v.folder / "flat_02_02.tif"
        tf.imwrite(extra, np.full((282, 220), 1, dtype=np.float32))
        v.meta["fitted_profiles"][extra.name] = [
            extra.stat().st_size,
            extra.stat().st_mtime_ns,
        ]
        v.meta["groups"][1]["correction"] = "fit"
        save(v.folder / "project.json", v.meta)
        v = VirtualImage(v.folder)
        child = local.revise(
            v, self.path / "rawcorrect", 0, 2, [mark(222, 110, 6, 0)], 90, log=quiet
        )
        self.assertEqual(sha(f), sha(child.folder / f.name))
        self.assertEqual(child.read(2)[110, 222], v.read(2)[110, 216])
        self.assertEqual(child.read(3)[110, 222], v.read(3)[110, 216])
        glob = qc.revise(child, self.path / "glob", 0, 2, dx=3)
        self.assertEqual(glob.read(2)[110, 222], v.read(2)[110, 213])
        single = qc.revise(glob, self.path / "single", 0, 2, field=0, dy=2)
        self.assertEqual(single.read(2)[110, 222], v.read(2)[108, 213])

    def test_nonuniform_displacement(self):
        a = np.random.default_rng(841).integers(
            0, 50000, (2, 960, 960), dtype=np.uint16
        )
        a = np.stack([cv2.GaussianBlur(x, (7, 7), 1.5) for x in a])
        d, r = shear(self.path / "shear-test", a)
        self.assertLess(d, 0.3)
        self.assertLess(max(r), 0.2)

    def test_stacking_and_append(self):
        first = local.revise(
            self.v, self.path / "a", 0, 2, [mark(1000, 120, 5, 2)], 230, log=quiet
        )
        second = local.revise(
            first, self.path / "b", 0, 2, [mark(1007, 117, 7, -3)], 330, log=quiet
        )
        self.assertEqual(second.read(3)[117, 1007], self.a[1, 118, 995])
        self.assertEqual(len(second.local_warps[1]), 2)
        write_stack(self.path / "extra.ome.tif", self.a, ["DNA", "CK"])
        new = append(
            second,
            self.path / "extra.ome.tif",
            self.path / "added",
            stitched_input=True,
            offset_yx=(0, 0),
            log=quiet,
        )
        np.testing.assert_array_equal(second.read(2), new.read(2))
        np.testing.assert_array_equal(new.read(4), self.a[0])
        self.assertEqual(len(new.meta["registration_edits"]), 2)

    def test_bad_controls_and_geometry(self):
        p = mark(100, 100, 5, -4)
        for pts, r in [
            ([], 150),
            ([p, p], 150),
            ([mark(100, 100, 32, -3)], 40),
            ([p], 0),
            ([mark(1, 1, 9, 7)], 300),
            ([mark(110, 90, float("nan"), 2)], 220),
            ([mark(100, 100, 0, 0)], 90),
            ([p], float("inf")),
            ([mark(700, 100, 542, 0)], 2500),
            ([p] * 257, 200),
        ]:
            with self.assertRaises(ValueError):
                local.revise(self.v, self.path / "invalid", 0, 2, pts, r, log=quiet)
        self.assertFalse((self.path / "invalid").exists())
        for pair in ((0, 0), (1, 0), (2, 0), (2, 3)):
            with self.assertRaises(ValueError):
                local.revise(self.v, self.path / "locked", *pair, [p], 180, log=quiet)
        shifted = qc.revise(self.v, self.path / "shifted", 0, 2, dx=140)
        with self.assertRaisesRegex(ValueError, "coverage"):
            local.revise(shifted, self.path / "gap", 0, 2, [p], 150, log=quiet)

    def test_suggest_outlier_and_loss_rejection(self):
        rows = [
            {
                "sample": [x, 20, 100, 160],
                "peak": 0.87,
                "dx": 2 + x * 0.0004,
                "dy": 0,
                "loss": 0.05,
                "reliable": True,
            }
            for x in range(0, 1900, 210)
        ]
        rows[0]["loss"] = 0.7
        rows[3]["dx"] = 45
        rows[6]["reliable"] = False
        rows[8]["peak"] = 0.1
        controls = local.suggest(self.v, 0, 2, rows, 520)
        self.assertEqual(len(controls), 6)
        self.assertTrue(all(2 <= m["dx"] < 3 for m in controls))
        with self.assertRaises(ValueError):
            local.suggest(self.v, 0, 2, rows[:3], 400)


class RealImages(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("MOSAIC_EXEMPLAR002"),
        "Set MOSAIC_EXEMPLAR002 to the ten-cycle project",
    )
    def test_exemplar002(self):
        v = VirtualImage(os.environ["MOSAIC_EXEMPLAR002"], device="cpu")
        self.assertEqual(v.names[36], "DNA_10")
        before = qc._measure(v, 0, 36, quiet, "cpu")
        points = local.suggest(v, 0, 36, before["rows"], 1536)
        with TemporaryDirectory() as tmp:
            child = local.revise(
                v, Path(tmp) / "corrected", 0, 36, points, 1536, log=quiet
            )
            after = qc._measure(child, 0, 36, quiet, "cpu")
            self.assertEqual(len(after["rows"]), 30)
            self.assertGreaterEqual(len(points), 3)
            self.assertLess(after["median_shift"], before["median_shift"])
            np.testing.assert_array_equal(
                child.read(0, 700, 600, 420, 200), v.read(0, 700, 600, 420, 200)
            )
            print(
                json.dumps(
                    {
                        "landmarks": len(points),
                        "Exemplar-002": [
                            {
                                "median_shift_px": q["median_shift"],
                                "flagged": q["flagged"],
                                "median_ncc": float(
                                    np.median([r["ncc"] for r in q["rows"]])
                                ),
                            }
                            for q in (before, after)
                        ],
                    }
                )
            )

    @unittest.skipUnless(
        os.environ.get("ORION_SAMPLE"), "Set ORION_SAMPLE to LSP19257.ome.tiff"
    )
    def test_orion_simulated_displacement(self):
        with TemporaryDirectory() as tmp, tf.TiffFile(os.environ["ORION_SAMPLE"]) as f:
            pixels = np.stack(
                [
                    f.pages[i].asarray(maxworkers=2)[1750:2710, 720:1680].copy()
                    for i in (0, 16)
                ]
            )
            d, r = shear(Path(tmp), pixels)
            print(
                json.dumps(
                    {
                        "LSP19257 simulated displacement": {
                            "p95_position_error_px": d,
                            "corrected_over_input_mae": r,
                        }
                    }
                )
            )
            self.assertLess(d, 0.3)
            self.assertLess(max(r), 0.2)
