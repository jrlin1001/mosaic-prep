"""Deterministic unit checks for label joining, feature reduction and revision safety."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tifffile as tf

from project import build
from quant import measure
from sample import generate
from segment import merge_window
from virtual import VirtualImage
from workflow import append


class Fixture:
    def __init__(self):
        self.w = 139
        self.h = 1131
        self.names = ["red", "green", "blue"]
        self.stack = np.random.default_rng(24).integers(
            0, 65536, (3, self.h, self.w), dtype=np.uint16
        )

    def read(self, ch, x, y, w, h):
        return self.stack[ch, y : y + h, x : x + w]


class Tests(unittest.TestCase):
    def test_seams(self):
        target = np.zeros((100, 100), np.uint32)
        for i, (x, y) in enumerate(
            [(15, 15), (50, 24), (50, 50), (75, 50), (60, 75)], 1
        ):
            target[y - 6 : y + 6, x - 7 : x + 7] = i
        assembled = np.zeros_like(target)
        offset = 0
        for y in (0, 50):
            for x in (0, 50):
                a, b = max(0, y - 12), max(0, x - 12)
                label = target[a : y + 62, b : x + 62]
                # Permute local IDs. Global matching must use pixels, not ID equality.
                label = np.where(label, 7 - label, 0)
                offset, _ = merge_window(assembled, label, a, b, (y, x, 50, 50), offset)
        self.assertEqual(offset, 5)
        np.testing.assert_array_equal(target > 0, assembled > 0)
        for i in range(1, 6):
            self.assertEqual(len(np.unique(assembled[target == i])), 1)

    def test_fragments(self):
        from segment import finish_mask

        with TemporaryDirectory() as td:
            p = Path(td) / "mask.tif"
            a = np.zeros((40, 40), dtype=np.uint32)
            a[1, 1:4] = 1
            a[3:7, 15:19] = 2
            tf.imwrite(p, a)
            self.assertEqual(finish_mask(p, 15), 1)
            self.assertEqual(finish_mask(p, 15), 1)
            np.testing.assert_array_equal(tf.imread(p), (a == 2).astype("uint32"))

    def test_table(self):
        v = Fixture()
        mask = np.zeros((v.h, v.w), np.uint32)
        mask[0, 0] = 1
        mask[1020:1034, 70:85] = 2
        mask[-25:, -7:] = 3
        full = measure(v, mask)
        simple = measure(v, mask, detail=False, workers=1)
        np.testing.assert_array_equal(full[simple.columns], simple)
        for c, name in enumerate(v.names):
            for i in range(1, 4):
                self.assertEqual(v.stack[c][mask == i].mean(), full[name].iloc[i - 1])
        again = measure(v, mask, first=2, previous=full.drop(columns=["blue"]))
        np.testing.assert_array_equal(full, again)
        rounded = measure(v, mask, rounding=2)
        np.testing.assert_array_equal(rounded[v.names], np.round(full[v.names], 2))
        with self.assertRaises(ValueError):
            measure(v, mask[:50])
        with self.assertRaises(ValueError):
            measure(v, np.zeros_like(mask))
        mask[mask == 2] = 4
        with self.assertRaises(ValueError):
            measure(v, mask)

    def test_append(self):
        with TemporaryDirectory() as t:
            base = Path(t)
            generate(base / "data")
            for i in (1, 2):
                root = base / str(i)
                root.mkdir()
                (base / "data" / f"cycle{i:02}").rename(root / f"cycle{i:02}")
            build(base / "1", base / "base", dict(correction="none"))
            v = VirtualImage(base / "base")
            img = v.read(0)
            with self.assertRaises(ValueError):
                append(v, base / "1", base / "refused")
            self.assertFalse((base / "refused").exists())
            with self.assertRaises(ValueError):
                append(v, base / "2", base / "duplicate", ["DNA1", "CD45", "CD31"])
            with self.assertRaises(FileExistsError):
                append(v, base / "2", base / "base")
            v2 = append(v, base / "2", base / "new")
            np.testing.assert_array_equal(img, v2.read(0))
            self.assertEqual(len(v.names), 2)
            self.assertEqual(len(v2.names), 5)
            np.testing.assert_allclose(
                v2.meta["alignment"][1]["offset_yx"], [5, -7], atol=0.6
            )

            # Simulate a later panel with the shared DNA stain last.
            for tile in (base / "2/cycle02").glob("*.tif"):
                image = tf.imread(tile)
                tf.imwrite(
                    tile,
                    image[[1, 2, 0]],
                    photometric="minisblack",
                    metadata={
                        "axes": "CYX",
                        "Channel": {"Name": ["CD45", "CD31", "DNA2"]},
                        "PhysicalSizeX": 0.5,
                        "PhysicalSizeY": 0.5,
                    },
                )
            from registration_qc import anchors

            with self.assertRaisesRegex(ValueError, "matching channel"):
                append(v, base / "2", base / "bad", moving_anchor=3)
            moved = append(v, base / "2", base / "reordered", moving_anchor=2)
            self.assertEqual(anchors(moved), [0, 4])
            self.assertEqual(moved.names[4], "DNA2")
            np.testing.assert_array_equal(img, moved.read(0))
            np.testing.assert_allclose(moved.positions[1], v2.positions[1], atol=1e-6)


if __name__ == "__main__":
    unittest.main()
