"""Offline adaptive cycling regression with synthetic nuclear texture and OME-TIFFs."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import tifffile as tf

import adaptive
from segment import sha
from source import save
from stitched import import_stitched
from test_tissue_loss import nuclei, quiet
from workflow import analyze, current


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def table(v):
    return pd.read_csv(current(v) / "cells.csv", float_precision="round_trip")


class AdaptiveCycles(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        dna = nuclei()
        labels = np.zeros_like(dna)
        labels[150:170, 175:190] = 1
        labels[280:315, 415:440] = 2
        labels[35:57, 14:25] = 3
        labels[308:333, 180:211] = 4
        self.labels = labels
        mask = self.root / "nuclei.tif"
        tf.imwrite(mask, labels)
        image = self.stack(dna, 1)
        self.base = import_stitched(
            image, self.root / "base", anchor=0, mask=mask, kind="nuclei", log=quiet
        )
        self.quantify(self.base)
        # The second acquisition loses the first cell's local DNA signal,
        # omits the left 64 columns, and has a dim but correlated region.
        altered = dna.copy()
        altered[95:265, 112:326] = 400
        altered[280:365, 90:305] //= 100
        self.second = self.stack(altered, 2, left=64)
        self.third = self.stack(dna, 3)

    def stack(self, dna, cycle, left=0):
        path = self.root / f"image{cycle}.ome.tif"
        gradient = np.indices(dna.shape)[1].astype(np.uint16) * 10 + cycle
        tf.imwrite(
            path,
            np.stack([dna, gradient])[:, :, left:],
            ome=True,
            photometric="minisblack",
            tile=(64, 64),
            metadata={
                "axes": "CYX",
                "PhysicalSizeX": 0.65,
                "PhysicalSizeY": 0.65,
                "Channel": {"Name": [f"DNA_{cycle}", f"Marker_{cycle}"]},
            },
        )
        return path

    def quantify(self, v):
        analyze(v, {"mode": "quant", "measurement": {"detail": False}}, log=quiet)

    def add(self, reuse=True):
        return adaptive.extend(
            self.base,
            self.second,
            self.root / "two",
            stitched_input=True,
            offset_yx=[0, 64],
            reuse=reuse,
            log=quiet,
        )

    def more(self, two):
        return adaptive.extend(
            two,
            self.third,
            self.root / "three",
            stitched_input=True,
            offset_yx=[0, 0],
            log=quiet,
        )

    def test_review_blanks_only_affected_columns_and_preserves_originals(self):
        parent = table(self.base)
        original = sha(current(self.base) / "labels.tif")
        v = self.add()
        data = table(v)
        report = adaptive.latest(v)
        base = v.folder / "adaptive"
        self.assertEqual(report["reused_channels"], 2)
        self.assertEqual(report["measured_channels"], 2)
        self.assertEqual(report["mask_sha256"], original)
        self.assertEqual(sha(current(v) / "labels.tif"), original)
        pd.testing.assert_frame_equal(data[parent.columns], parent, check_exact=True)
        pd.testing.assert_frame_equal(table(self.base), parent, check_exact=True)
        self.assertFalse((self.base.folder / "adaptive").exists())
        for i, name in enumerate(v.names):
            full = v.read(i)
            expected = [full[self.labels == j].mean() for j in range(1, 5)]
            np.testing.assert_allclose(data[name], expected, rtol=0, atol=1e-9)
        review = pd.read_csv(
            base / report["review_table"], float_precision="round_trip"
        )
        status = report["cycles"][0]["status_column"]
        self.assertEqual(
            review[status].tolist(), ["candidate", "retained", "uncovered", "uncertain"]
        )
        self.assertEqual(report["blanked_values"], 4)
        pd.testing.assert_frame_equal(review[parent.columns], parent, check_exact=True)
        self.assertTrue(review.loc[[0, 2], v.names[2:]].isna().all().all())
        pd.testing.assert_frame_equal(
            review.loc[[1, 3], v.names], data.loc[[1, 3], v.names], check_exact=True
        )
        for path in (
            "index.html",
            "summary.json",
            "review_fields.csv",
            "cycle-002/registration.csv",
            "cycle-002/tissue/cells.csv",
        ):
            self.assertTrue((base / path).is_file())
        self.assertIn(
            "cells_review.csv", (base / "index.html").read_text(encoding="utf8")
        )

    def test_cumulative_append_carries_verified_qc(self):
        two = self.add()
        old = adaptive.latest(two)
        with patch.object(
            adaptive, "_check_pair", wraps=adaptive._check_pair
        ) as checks:
            three = self.more(two)
        self.assertEqual(checks.call_count, 1)
        summary = adaptive.latest(three)
        self.assertEqual([s["cycle"] for s in summary["cycles"]], [2, 3])
        self.assertEqual(summary["cycles"][0]["files"], old["cycles"][0]["files"])
        self.assertEqual(summary["reused_channels"], 4)
        self.assertEqual(summary["measured_channels"], 2)
        self.assertEqual(summary["blanked_values"], 4)
        frame = table(three)
        pd.testing.assert_frame_equal(
            frame[table(two).columns], table(two), check_exact=True
        )
        review = pd.read_csv(three.folder / "adaptive" / summary["review_table"])
        self.assertTrue(review.loc[[0, 2], ["DNA_2", "Marker_2"]].isna().all().all())
        self.assertFalse(review[["DNA_3", "Marker_3"]].isna().any().any())

    def test_local_correction_refreshes_only_affected_channels(self):
        three = self.more(self.add())
        before = table(three)
        v = adaptive.correct(
            three,
            self.root / "revision",
            0,
            2,
            points=[{"x": 427, "y": 295, "dx": 5, "dy": -2}],
            radius=112,
            reuse=True,
            log=quiet,
        )
        after = table(v)
        info = read_json(current(v) / "measurements.json")
        self.assertEqual(info["measured_indices"], [2, 3])
        self.assertEqual(info["reused_channels"], 4)
        self.assertNotEqual(before.loc[1, "Marker_2"], after.loc[1, "Marker_2"])
        np.testing.assert_allclose(
            after.loc[1, "Marker_2"], v.read(3)[self.labels == 2].mean()
        )
        pd.testing.assert_frame_equal(
            before.drop(columns=["DNA_2", "Marker_2"]),
            after.drop(columns=["DNA_2", "Marker_2"]),
            check_exact=True,
        )
        self.assertEqual(
            sha(current(three) / "labels.tif"), sha(current(v) / "labels.tif")
        )
        self.assertEqual(len(adaptive.latest(v)["cycles"]), 2)
        pd.testing.assert_frame_equal(before, table(three), check_exact=True)

    def test_segmentation_marker_guard_and_clean_revision(self):
        two = self.add()
        p = current(two) / "segmentation.json"
        save(p, dict(read_json(p), channels=["DNA_2"]))
        dest = self.root / "fixed"
        points = [{"x": 427, "y": 295, "dx": 3, "dy": -1}]
        with self.assertRaisesRegex(ValueError, "segmentation marker"):
            adaptive.correct(
                two, dest, 0, 2, points=points, radius=112, reuse=True, log=quiet
            )
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob(".fixed-*")))
        clean = adaptive.correct(
            two, dest, 0, 2, points=points, radius=112, reuse=False, log=quiet
        )
        self.assertIsNone(current(clean))
        self.assertIsNone(adaptive.latest(clean)["review_table"])
        self.assertFalse((clean.folder / "adaptive" / "cells_review.csv").exists())

    def test_stale_summary_after_analysis_or_assembly_change(self):
        two = self.add()
        self.assertIsNotNone(adaptive.latest(two))
        self.quantify(two)
        self.assertIsNone(adaptive.latest(two))
        three = self.more(two)
        # Changing the analysis invalidates the old report, but must not
        # silently remove earlier cycle comparisons from the next review.
        summary = adaptive.latest(three)
        self.assertEqual([s["cycle"] for s in summary["cycles"]], [2, 3])
        review = pd.read_csv(three.folder / "adaptive" / summary["review_table"])
        self.assertTrue(review.loc[[0, 2], ["DNA_2", "Marker_2"]].isna().all().all())
        self.assertFalse(review[["DNA_3", "Marker_3"]].isna().any().any())
        save(three.folder / "project.json", dict(three.meta, warnings=["changed"]))
        self.assertIsNone(adaptive.latest(three))
        with self.assertRaises(ValueError):
            adaptive.correct(three, self.root / "bad", 0, 4, dx=1, log=quiet)

    def test_carry_rejects_changed_artifact_and_removes_staging_folder(self):
        two = self.add()
        old = two.folder / "adaptive" / "cycle-002" / "tissue" / "cells.csv"
        old.write_text("changed", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "QC changed"):
            self.more(two)
        self.assertFalse((self.root / "three").exists())
        self.assertFalse(list(self.root.glob(".three-*")))
        self.assertEqual(len(table(two)), 4)


if __name__ == "__main__":
    unittest.main()
