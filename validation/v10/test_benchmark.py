"""Checks for the comparison harness. No data or CUDA device required."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from validation.v10.benchmark import compare_tables, masks, timed


class Benchmark(unittest.TestCase):
    def test_timer_forwards_device_and_synchronizes(self):
        with (
            patch("torch.cuda.synchronize") as sync,
            patch("torch.cuda.reset_peak_memory_stats"),
        ):
            backend, seconds = timed("cuda", lambda *, device: device, device="cuda")
        self.assertEqual(backend, "cuda")
        self.assertGreaterEqual(seconds, 0)
        self.assertEqual(sync.call_count, 2)

    def test_sparse_label_ids_and_strict_iou(self):
        a = np.array([[1, 1, 2, 2, 0]])
        b = np.array([[7, 7, 9, 9, 0]])
        r = masks(a, b)
        self.assertEqual(r["instance_f1"], 1)
        b[0, 3] = 10  # IoU of 0.5 for each part of the second nucleus
        r = masks(a, b)
        self.assertEqual(r["matched_iou_gt_half"], 1)
        self.assertEqual(r["instance_f1"], 0.4)
        self.assertEqual(r["foreground_dice"], 1)
        with self.assertRaisesRegex(ValueError, "detected no|Neither"):
            masks(a * 0, b * 0)

    def test_same_mask_requires_same_geometry(self):
        with TemporaryDirectory() as tmp:
            report = Path(tmp)
            a, b = report / "a", report / "b"
            a.mkdir()
            b.mkdir()
            table = pd.DataFrame(
                dict(
                    CellID=[1, 2],
                    Area=[7, 4],
                    X_centroid=[1, 2],
                    Y_centroid=[3, 4],
                    DNA=[0.5, 2.0],
                )
            )
            table.to_csv(a / "cells.csv", index=False)
            table.loc[1, "DNA"] += 0.5
            table.to_csv(b / "cells.csv", index=False)
            result = compare_tables(a, b, ["DNA"], report)
            self.assertEqual(result["exact"], 1)
            self.assertEqual(result["mean_abs"], 0.25)
            table.loc[0, "Area"] += 1
            table.to_csv(b / "cells.csv", index=False)
            with self.assertRaises(AssertionError):
                compare_tables(a, b, ["DNA"], report)


if __name__ == "__main__":
    unittest.main()
