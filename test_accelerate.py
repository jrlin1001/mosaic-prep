"""Run identical tensor tests on CPU and, where detected, a real CUDA device."""

import os
import unittest
from unittest.mock import patch

import numpy as np
from scipy import ndimage
import torch

import accelerate as acc


class DeviceSelection(unittest.TestCase):
    def test_explicit_device(self):
        with patch.object(
            acc, "capabilities", return_value={"cuda": False, "reason": "unavailable"}
        ):
            self.assertEqual(acc.require_device("cpu"), "cpu")
            with self.assertRaisesRegex(ValueError, "unavailable"):
                acc.require_device("cuda")
            with self.assertRaisesRegex(ValueError, "cpu or cuda"):
                acc.require_device("auto")

    def test_requested_hardware(self):
        info = acc.capabilities()
        self.assertTrue(info["cuda"] or info["reason"])
        if os.environ.get("MOSAIC_REQUIRE_CUDA") == "1":
            self.assertTrue(info["cuda"], info["reason"])


class _Parity:
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def setUp(self):
        self.rng = np.random.default_rng(782)

    def test_fractional_translation(self):
        fixed = ndimage.gaussian_filter(self.rng.normal(size=(161, 254)), 1.1)
        move = [4.3, -7.6]
        moving = ndimage.shift(fixed, move)
        shift, score = acc.translation(fixed, moving, self.device)
        np.testing.assert_allclose(shift, np.negative(move), atol=0.11)
        self.assertGreater(score, 0.94)
        self.assertLessEqual(score, 1.0)
        blank = np.full(fixed.shape, 65535, np.uint16)
        shift, score = acc.translation(blank, moving, self.device)
        np.testing.assert_array_equal(shift, [0, 0])
        self.assertEqual(score, 0)
        with self.assertRaisesRegex(ValueError, "matching"):
            acc.translation(fixed, moving[1:], self.device)

    def test_tile_correction(self):
        raw = self.rng.integers(0, 65536, (67, 81), dtype=np.uint16)[:, ::-1]
        original = raw.copy()
        ff = self.rng.uniform(0.4, 1.6, raw.shape).astype(np.float32)
        dark = self.rng.uniform(500, 2000, raw.shape).astype(np.float32)
        for flat, df, frac in (
            (ff, dark, [0.33, 0.74]),
            (ff, 0.0, [0.0, 0.42]),
            (None, None, [0.51, 0.0]),
            (None, None, [0.0, 0.0]),
        ):
            expected = raw.astype(np.float32)
            if flat is not None:
                expected = np.clip((expected - df) / flat, 0, 65535)
            expected = ndimage.shift(
                expected, frac, order=1, mode="nearest", prefilter=False
            )
            actual = acc.correct_shift(raw, flat, df, frac, 65535, self.device)
            np.testing.assert_allclose(actual, expected, rtol=0, atol=0.02)
        np.testing.assert_array_equal(raw, original)

    def test_grouped_intensity(self):
        ids = np.ones((400, 320), dtype=np.int64)
        ids[:60, :] = 2
        ids[:, ::9] = 0
        ids.flags.writeable = False
        plane = np.full(ids.shape, 65535, np.uint16)
        plane[::5, ::4] = 0
        expected = np.bincount(ids.ravel(), weights=plane.ravel()).astype(np.int64)
        self.assertGreater(expected[1], 2**32)
        expected[0] = 0
        actual = acc.label_sums(ids, plane, 2, self.device)
        np.testing.assert_array_equal(actual, expected)

    def test_ashlar_pair(self):
        from ashlar import utils

        for shape in ((27, 835), (280, 373)):
            a = self.rng.integers(0, 65536, shape, dtype=np.uint16)
            b = ndimage.shift(a, [-1.2, 3.7])
            expected, error = utils.register(a, b, sigma=1)
            actual, score = acc.ashlar_pair(a, b, device=self.device)
            np.testing.assert_allclose(actual, expected, atol=0.01)
            self.assertAlmostEqual(score, error, delta=0.002)

    def test_stitched_reference(self):
        for h, w in ((87, 101), (513, 535)):
            patch = self.rng.integers(0, 65536, (h + 80, w + 70), dtype=np.uint16)
            tile = patch[27 : 27 + h, 42 : 42 + w]
            pos, score = acc.match_patch(patch, tile, h // 12, self.device)
            self.assertGreater(score, 0.99)
            np.testing.assert_allclose(pos, [27, 42], atol=0.04)
            _, score = acc.match_patch(patch, np.zeros_like(tile), h // 12, self.device)
            self.assertEqual(score, 0)

    def test_qc_full_search(self):
        import cv2
        import registration_qc as qc

        # The competing placements in the repeated image are separated by
        # 16 pixels. A small noise component makes the true maximum unique.
        radius = 38
        noise = self.rng.normal(size=(192, 224))
        pattern = np.tile(self.rng.normal(size=(16, 16)), (12, 14)) + 0.04 * noise
        for image, valid in ((noise, True), (pattern, False)):
            a = qc._structure(500 * image)
            b = qc._structure(500 * np.roll(image, (5, -7), axis=(0, 1)))
            core = b[radius:-radius, radius:-radius]
            expected = cv2.matchTemplate(a, core, cv2.TM_CCOEFF_NORMED)
            scores = acc.ncc_scores(a, core, self.device)
            np.testing.assert_allclose(scores, expected, rtol=0, atol=2e-5)
            baseline = qc._residual(a, b, radius, "cpu")
            result = (
                qc._residual(a, b, radius, "cuda")
                if self.device == "cuda"
                else qc._score_residual(scores, radius)
            )
            self.assertEqual(result[4:], baseline[4:])
            self.assertEqual(result[4], valid)
            if valid:
                np.testing.assert_allclose(result[:4], baseline[:4], rtol=0, atol=2e-4)
                np.testing.assert_allclose(result[2:4], [7, -5], atol=0.02)
            else:
                self.assertEqual(result[2:4], (None, None))
                self.assertEqual(result[5], "ambiguous match")

    def test_exemplar002_stitched_append(self):
        """Optional independent comparison using validation/v05's Extended project."""
        path = os.environ.get("MOSAIC_EXTENDED_PROJECT")
        if not path:
            self.skipTest(
                "Set MOSAIC_EXTENDED_PROJECT to the Exemplar-002 v0.5 Extended project."
            )
        from ashlar import utils
        from virtual import VirtualImage
        from pixels import plane

        v = VirtualImage(path, device="cpu")
        self.assertEqual(len(v.groups), 3)
        self.assertTrue(v.stitched)
        indices = (0, 10, 17, 27)
        diffs = []
        for j, g in enumerate(v.groups[1:], 1):
            audit = v.meta["alignment"][j]
            p = np.array(g["stage"]) / v.settings["pixel"]
            p -= p.min(axis=0)
            p += (np.array([v.h, v.w]) - p.max(axis=0) - g["size"]) / 2
            h, w = g["size"]
            r = max(24, round(max(h, w) * 0.2))
            margin = max(4, min(h, w) // 12)
            for i in indices:
                self.assertNotIn(i, audit["estimated"])
                raw = plane(g, i, 0)
                y, x = np.rint(p[i]).astype(int) - r
                x0, y0 = max(x, 0), max(y, 0)
                x1, y1 = min(v.w, x + w + 2 * r), min(v.h, y + h + 2 * r)
                padded = np.zeros((h + 2 * r, w + 2 * r), raw.dtype)
                padded[y0 - y : y1 - y, x0 - x : x1 - x] = v.read(
                    0, x0, y0, x1 - x0, y1 - y0
                )
                found, score = acc.match_patch(padded, raw, margin, self.device)
                diffs.append(
                    [
                        np.max(np.abs(found + [y, x] - audit["positions_yx"][i])),
                        abs(score - audit["ncc"][i]),
                    ]
                )
        print(self.device, "Max OpenCV differences (px, NCC)", np.max(diffs, axis=0))
        self.assertTrue((np.max(diffs, axis=0) < [0.05, 0.002]).all())
        diffs = []
        for i in indices:
            a = plane(v.groups[1], i, 0)
            b = plane(v.groups[2], i, 0)
            x, e = utils.register(a, b, sigma=1)
            y, f = acc.ashlar_pair(a, b, device=self.device)
            diffs.append([np.max(np.abs(x - y)), abs(e - f)])
        print(
            self.device, "Max ASHLAR differences (px, log error)", np.max(diffs, axis=0)
        )
        self.assertTrue((np.max(diffs, axis=0) < [0.11, 0.002]).all())


class TorchCPU(_Parity, unittest.TestCase):
    device = "cpu"


@unittest.skipUnless(acc.capabilities()["cuda"], "No usable CUDA device")
class TorchCUDA(_Parity, unittest.TestCase):
    device = "cuda"

    def test_virtual_assembly(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from project import build
        from sample import generate
        from virtual import VirtualImage

        with TemporaryDirectory() as root:
            source, dest = Path(root) / "raw", Path(root) / "project"
            generate(source)
            with patch.object(acc, "ashlar_pair", wraps=acc.ashlar_pair) as solve:
                build(
                    source,
                    dest,
                    dict(correction="none", device="cuda", workers=1),
                    log=lambda *args: None,
                )
                self.assertGreater(solve.call_count, 16)
            v = VirtualImage(dest)
            np.testing.assert_allclose(
                np.median(v.positions[1] - v.positions[0], axis=0), [5, -7], atol=0.8
            )
            cpu = VirtualImage(dest, device="cpu")
            with patch.object(acc, "correct_shift", wraps=acc.correct_shift) as render:
                image = v.read(2)
                self.assertTrue(render.called)
            np.testing.assert_allclose(image, cpu.read(2), rtol=0, atol=1)

    def test_measure(self):
        from types import SimpleNamespace
        from quant import measure
        from pandas.testing import assert_frame_equal

        data = self.rng.integers(0, 65536, (2, 1077, 81), dtype=np.uint16)
        ids = self.rng.integers(0, 20, data.shape[1:], dtype=np.uint32)
        v = SimpleNamespace(
            h=data.shape[1],
            w=data.shape[2],
            names=["DNA", "CK"],
            settings={},
            read=lambda i, x, y, w, h: data[i, y : y + h, x : x + w],
        )
        expected = measure(v, ids, detail=False, log=lambda *args: None)
        v.settings["device"] = "cuda"
        actual = measure(v, ids, detail=False, log=lambda *args: None)
        assert_frame_equal(actual, expected, check_exact=True)


if __name__ == "__main__":
    unittest.main()
