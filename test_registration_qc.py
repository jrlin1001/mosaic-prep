"""Small file-backed registration QC checks. Run with python -m unittest test_registration_qc."""

import base64
import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np
import tifffile as tf
from scipy.ndimage import shift

import registration_qc as qc
from segment import sha
from source import describe, discover, labels, save, stamp
from virtual import VirtualImage
from workflow import current


def quiet(*args):
    pass


def write_project(folder, groups, positions):
    h, w = groups[0]["size"]
    folder.mkdir()
    meta = {
        "groups": groups,
        "shape": [h, w * len(positions)],
        "sources": stamp(groups),
        "settings": {
            "correction": "none",
            "device": "cpu",
            "names": labels(groups),
            "pixel": 0.65,
            "anchor": 0,
        },
        "alignment": [{"positions_yx": positions} for group in groups],
        "warnings": [],
    }
    save(folder / "project.json", meta)
    return VirtualImage(folder)


class TestRegistrationQC(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        rng = np.random.default_rng(98)
        self.data = [
            rng.integers(0, 4096, size=(192, 224), dtype=np.uint16) for _ in range(2)
        ]
        for i in [0, 1]:
            folder = self.root / f"cycle{i + 1:02d}"
            folder.mkdir()
            for n, img in enumerate(self.data):
                moving = np.roll(img, (5, -7), axis=(0, 1)) if i else img
                tf.imwrite(
                    folder / f"r01_c{n + 1:02d}.ome.tif",
                    np.stack([moving, np.zeros_like(img)]),
                    photometric="minisblack",
                    metadata={"axes": "CYX", "Channel": {"Name": ["DNA", "blank"]}},
                )
        self.v = write_project(
            self.root / "parent", discover(self.root), [[0, 0], [0, 224]]
        )

    def test_scan_and_preview(self):
        v = self.v
        v.meta["alignment"][1]["anchor"] = 999
        self.assertEqual(qc.anchors(v), [0, 2])
        result = qc.scan(v, 0, 2, log=quiet)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["flagged"], 2)
        self.assertEqual(result["kind"], "tile")
        self.assertTrue(result["editable"])
        self.assertTrue(Path(result["csv"]).is_absolute())
        with Path(result["csv"]).open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["project_sha256"], sha(v.folder / "project.json"))
        for row in result["rows"]:
            self.assertTrue(row["reliable"])
            self.assertAlmostEqual(row["dx"], 7, delta=0.02)
            self.assertAlmostEqual(row["dy"], -5, delta=0.02)
            self.assertGreater(row["peak"], 0.999)
            self.assertLess(row["loss"], 0.001)
        preview = qc.preview(v, 0, 2, point=[200, 0], dx=7, dy=-5)
        imgs = [
            cv2.imdecode(
                np.frombuffer(base64.b64decode(preview[key]), dtype=np.uint8),
                cv2.IMREAD_GRAYSCALE,
            )
            for key in ["reference", "moving"]
        ]
        self.assertEqual(imgs[0].shape, (preview["height"], preview["width"]))
        self.assertEqual(preview["rect"], [0, 0, 448, 192])
        self.assertGreater(
            np.corrcoef(
                imgs[0][20:-20, 20:200].ravel(), imgs[1][20:-20, 20:200].ravel()
            )[0, 1],
            0.999,
        )
        np.testing.assert_array_equal(v.positions[1], [[0, 0], [0, 224]])

    def test_field_and_cycle_revision(self):
        v = self.v
        original = sha(v.folder / "project.json")
        (v.folder / "Cells-1").mkdir()
        save(v.folder / "analysis.json", {"run": "Cells-1", "project_sha256": original})
        child = qc.revise(v, self.root / "single", 0, 2, field=0, auto=True, log=quiet)
        self.assertEqual(sha(v.folder / "project.json"), original)
        self.assertEqual(current(v), v.folder / "Cells-1")
        self.assertIsNone(current(child))
        self.assertFalse((child.folder / "Cells-1").exists())
        self.assertEqual(child.meta["registration_edits"][0]["parent_sha256"], original)
        np.testing.assert_allclose(child.positions[1], [[-5, 7], [0, 224]], atol=0.02)
        scan = qc.scan(child, 0, 2, log=quiet)
        self.assertEqual(scan["flagged"], 1)
        self.assertLess(scan["rows"][0]["shift"], 0.05)
        cycle = qc.revise(v, self.root / "cycle", 0, 2, auto=True, log=quiet)
        np.testing.assert_allclose(cycle.positions[1], [[-5, 7], [-5, 231]], atol=0.02)
        self.assertLess(qc.scan(cycle, 0, 2, log=quiet)["median_shift"], 0.05)
        with self.assertRaises(FileExistsError):
            qc.revise(v, cycle.folder, 0, 2, dx=1)

    def test_stitched_manual_translation(self):
        groups = []
        for i in [0, 1]:
            file = self.root / f"slide-{i}.ome.tif"
            tf.imwrite(file, self.data[0])
            groups.append({**describe(file, stitched=True), "kind": "stitched"})
        v = write_project(self.root / "stitched", groups, [[0, 0]])
        edited = qc.revise(v, self.root / "edited", 0, 1, dx=-7, dy=5)
        result = qc.scan(edited, 0, 1, log=quiet)
        self.assertEqual(result["kind"], "region")
        self.assertAlmostEqual(result["rows"][0]["dx"], 7, delta=0.02)
        self.assertAlmostEqual(result["rows"][0]["dy"], -5, delta=0.02)
        restored = qc.revise(edited, self.root / "restored", 0, 1, auto=True, log=quiet)
        self.assertLess(qc.scan(restored, 0, 1, log=quiet)["median_shift"], 0.05)
        self.assertEqual(len(restored.meta["registration_edits"]), 2)
        with self.assertRaises(ValueError):
            qc.revise(v, self.root / "bad", 0, 1, field=0, dx=1)

    def test_flat_and_invalid(self):
        v = self.v
        result = qc.scan(v, 0, 3, log=quiet)
        self.assertIsNone(result["median_shift"])
        self.assertEqual(result["flagged"], 2)
        self.assertTrue(
            all(r["reason"] == "insufficient texture" for r in result["rows"])
        )
        self.assertFalse(qc.scan(v, 0, 1, log=quiet)["editable"])
        dest = self.root / "invalid"
        for ref, moving, options in [
            (0, 3, {"auto": True}),
            (0, 0, {}),
            (2, 0, {}),
            (2, 3, {}),
            (-1, 2, {}),
            (0, 2, {"field": 10}),
            (0, 2, {"dy": 500}),
            (0, 2, {"dx": float("nan")}),
            (0, 2, {"dx": -513}),
        ]:
            with self.assertRaises(ValueError):
                qc.revise(v, dest, ref, moving, log=quiet, **{"dx": 1, **options})
        self.assertFalse(dest.exists())

    def test_flag_loss_no_false_consensus(self):
        fixed = self.data[0]
        moving = fixed.copy()
        moving[:, :112] = 0
        with patch.object(self.v, "read", side_effect=[fixed, moving]):
            row = qc._row(self.v, 0, 2, 0, (0, 0, 224, 192), "cpu")
        self.assertTrue(row["reliable"])
        self.assertGreater(row["loss"], 0.4)
        self.assertIn("possible signal loss", row["reason"])
        with self.assertRaisesRegex(ValueError, "No consistent translation"):
            qc._auto([{"dx": x, "dy": 0, "reliable": True} for x in [10, -10]])

    def test_subpixel_and_ambiguous(self):
        a = self.data[0]
        b = shift(a, [-1.5, 1.25], order=1)
        *_, dx, dy, reliable, _ = qc._residual(
            qc._structure(a), qc._structure(b), 38, "cpu"
        )
        self.assertTrue(reliable)
        self.assertAlmostEqual(dx, -1.25, delta=0.08)
        self.assertAlmostEqual(dy, 1.5, delta=0.08)
        pattern = qc._structure(np.tile(a[:16, :16], (12, 14)))
        _, _, dx, dy, reliable, _ = qc._residual(pattern, pattern, 38, "cpu")
        self.assertFalse(reliable)
        self.assertIsNone(dx)
        self.assertIsNone(dy)

    def test_estimated_profiles_and_session_override(self):
        folder = self.v.folder
        profile = folder / "flat_01_01.tif"
        tf.imwrite(profile, np.ones_like(self.data[0], dtype=np.float32))
        meta = self.v.meta
        meta["fitted_profiles"] = {
            profile.name: [profile.stat().st_size, profile.stat().st_mtime_ns]
        }
        meta["alignment"][1]["estimated"] = [1]
        meta["settings"]["device"] = "cuda"
        save(folder / "project.json", meta)
        v = VirtualImage(folder, device="cpu")
        qc.preview(v, 0, 2, dx=7, dy=-5)
        child = qc.revise(v, self.root / "session", 0, 2, dx=7, dy=-5)
        self.assertEqual(child.settings["device"], "cpu")
        self.assertEqual(sha(child.folder / profile.name), sha(profile))
        result = qc.scan(child, 0, 2, log=quiet)
        self.assertEqual(result["flagged"], 1)
        self.assertIn("initial position estimated", result["rows"][1]["reason"])

    def test_accelerated_path_checks_distant_peaks(self):
        a = qc._structure(self.data[0])
        b = qc._structure(np.roll(self.data[0], (5, -7), axis=(0, 1)))
        r = 38
        scores = cv2.matchTemplate(a, b[r:-r, r:-r], cv2.TM_CCOEFF_NORMED)
        scores[r - 5, r + 7 + 16] = 0.99
        with patch("accelerate.ncc_scores", return_value=scores) as search:
            _, peak, dx, dy, reliable, reason = qc._residual(a, b, r, "cuda")
        self.assertEqual(search.call_args.kwargs["device"], "cuda")
        self.assertEqual(search.call_args.args[1].shape, b[r:-r, r:-r].shape)
        self.assertFalse(reliable)
        self.assertGreater(peak, 0.999)
        self.assertIsNone(dx)
        self.assertIsNone(dy)
        self.assertEqual(reason, "ambiguous match")


if __name__ == "__main__":
    unittest.main()
