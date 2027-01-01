"""Offline regressions for disposable multi-region segmentation comparisons."""

import base64
import io
import json
import unittest
from unittest.mock import patch

import numpy as np
import tifffile as tf
from PIL import Image

from comparison import compare


def quiet(*args):
    pass


class Slide:
    names = ("DNA", "CK")

    def __init__(self):
        self.settings = {"workers": 1, "pixel": 0.5}

    h, w = 640, 800

    def verify(self):
        pass

    def read(self, c, x, y, w, h):
        yy, xx = np.ogrid[y : y + h, x : x + w]
        return (xx + yy + 100 * c).astype(np.uint16)


def png(result):
    raw = base64.b64decode(result["data"], validate=True)
    with Image.open(io.BytesIO(raw)) as image:
        return np.asarray(image)


class ComparisonTests(unittest.TestCase):
    def test_crops_order_binary_dice_and_cleanup(self):
        calls = []

        def predict(v, out, model, log):
            calls.append((v, out, model))
            out.mkdir()
            mask = np.zeros((v.h, v.w), np.uint32)
            if model == "nuclei":
                mask[110:210, 100:200] = 1
            elif model == "cyto3":
                mask[110:210, 150:250] = 1
            else:
                mask[110:210, 100:150] = 1
                mask[110:210, 150:200] = 2
            tf.imwrite(out / "labels.tif", mask)

        order = ["nuclei", "cyto3", "watershed"]
        with patch("comparison.segment", predict):
            report = compare(
                Slide(), [[799, 639], [0, 0]], [{"model": n} for n in order], quiet
            )
        json.dumps(report, allow_nan=False)
        self.assertEqual([c[2] for c in calls], order * 2)
        self.assertEqual(len({c[1] for c in calls}), 6)
        self.assertTrue(all(not c[1].parent.exists() for c in calls))
        for i, region in enumerate(report["regions"]):
            self.assertEqual(
                region["rect"], [[288, 128, 512, 512], [0, 0, 512, 512]][i]
            )
            self.assertEqual(len({id(c[0]) for c in calls[3 * i : 3 * i + 3]}), 1)
            results = region["results"]
            self.assertEqual([r["objects"] for r in results], [1, 1, 2])
            self.assertTrue(all(r["seconds"] >= 0 and not r["error"] for r in results))
            self.assertAlmostEqual(results[0]["coverage"], 10000 / 512**2)
            self.assertEqual(
                region["pairs"],
                [
                    {"a": 0, "b": 1, "dice": 0.5},
                    {"a": 0, "b": 2, "dice": 1.0},
                    {"a": 1, "b": 2, "dice": 0.5},
                ],
            )
            # A split changes the internal outline but preserves binary overlap.
            first, split = png(results[0]), png(results[2])
            self.assertEqual(first.shape, (512, 512, 3))
            np.testing.assert_array_equal(first[0, 0], split[0, 0])
            self.assertFalse(np.array_equal(first[150, 150], split[150, 150]))
            np.testing.assert_array_equal(split[150, 150], [255, 240, 98])

    def test_empty_versus_failed_masks(self):
        slide = Slide()
        slide.h, slide.w = 128, 160
        written = []

        def predict(v, out, model, log):
            out.mkdir()
            written.append(out)
            if model == "custom":
                raise RuntimeError("Missing weights")
            if model == "nuclei":
                raise ValueError("Cellpose detected no objects. Check thresholds.")
            mask = np.zeros((v.h, v.w), np.uint32)
            if model == "cyto3":
                mask[20:40, 20:40] = 1
            tf.imwrite(out / "labels.tif", mask)

        names = ["custom", "nuclei", "watershed", "cyto3"]
        with patch("comparison.segment", predict):
            region = compare(slide, [[80, 64]], [{"model": n} for n in names], quiet)[
                "regions"
            ][0]
        self.assertTrue(all(not path.exists() for path in written))
        self.assertEqual(region["rect"], [0, 0, 160, 128])
        fail, empty, blank, valid = region["results"]
        self.assertEqual(fail["error"], "Missing weights")
        self.assertEqual(fail["data"], "")
        self.assertEqual(empty["error"], "")
        self.assertEqual(empty["objects"], 0)
        self.assertEqual(blank["coverage"], 0)
        np.testing.assert_array_equal(png(empty), png(blank))
        self.assertEqual(valid["objects"], 1)
        self.assertEqual(
            [p["dice"] for p in region["pairs"]], [None, None, None, None, 0, 0]
        )

    def test_invalid_inputs_rejected_before_inference(self):
        opts = [{"model": "nuclei"}, {"model": "cyto3"}]
        cases = [
            ([], opts),
            ([[1, 2]] * 7, opts),
            ([[2]], opts),
            ([[800, 2]], opts),
            ([[1, 2], [None, 2]], opts),
            ([[float("nan"), 2]], opts),
            ([[1, 2]], opts[:1]),
            ([[1, 2]], opts * 3),
        ]
        for bad in (
            None,
            {"model": "unknown"},
            {"log": 5},
            {"out": "/tmp"},
            {"diameter": float("inf")},
            {"flow": float("nan")},
            {"prob": "0"},
            {"min_size": 0},
            {"expansion": 1.5},
            {"channel": True},
            {"channel": 2},
            {"secondary": 0},
            {"device": None},
        ):
            cases.append(([[2, 3]], [opts[0], bad]))
        with patch("comparison.segment") as infer:
            for points, candidates in cases:
                with (
                    self.subTest(points=points, candidates=candidates),
                    self.assertRaises(ValueError),
                ):
                    compare(Slide(), points, candidates, quiet)
            infer.assert_not_called()

    def test_real_watershed_and_expansion(self):
        class Synthetic(Slide):
            h = w = 144

            def read(self, c, x, y, w, h):
                yy, xx = np.ogrid[y : y + h, x : x + w]
                circles = sum((xx - u) ** 2 + (yy - 72) ** 2 <= 100 for u in (36, 108))
                return (100 + circles * 3000).astype(np.uint16)

        candidates = [{"model": "watershed", "expansion": r} for r in (0, 4)]
        region = compare(Synthetic(), [[72, 72]], candidates, quiet)["regions"][0]
        first, grown = region["results"]
        self.assertEqual([first["error"], grown["error"]], ["", ""])
        self.assertEqual([first["objects"], grown["objects"]], [2, 2])
        self.assertGreater(grown["coverage"], first["coverage"])
        self.assertAlmostEqual(
            region["pairs"][0]["dice"],
            2 * first["coverage"] / (first["coverage"] + grown["coverage"]),
        )


if __name__ == "__main__":
    unittest.main()
