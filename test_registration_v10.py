"""Regression tests for parallel stitched-reference input and batched NCC."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import torch

import accelerate as acc
import register_base as rb


class BatchRegistration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def check_batch(self, device):
        rng = np.random.default_rng(741)
        for h, w in ((74, 83), (513, 531)):
            crops = [(3, 22), (35, 10), (57, 61)]
            patches = rng.integers(0, 65536, (4, h + 60, w + 64), dtype=np.uint16)
            raw = [
                frame[y : y + h, x : x + w]
                for frame, (y, x) in zip(patches[:3], crops, strict=True)
            ]
            raw.append(np.full((h, w), 12345, np.uint16))
            margin = min(h, w) // 12
            got = acc.match_patches(patches, raw, margin, device)
            np.testing.assert_allclose(got[:3, :2], crops, atol=0.04)
            self.assertTrue((got[:3, 2] > 0.99).all())
            np.testing.assert_array_equal(got[-1], 0)
            for frame, tile, result in zip(patches, raw, got, strict=True):
                pos, score = acc.match_patch(frame, tile, margin, device)
                np.testing.assert_allclose(result, np.r_[pos, score], rtol=0, atol=2e-4)

    def test_batched_peak_and_blank(self):
        self.check_batch("cpu")

    @unittest.skipUnless(torch.cuda.is_available(), "CUDA hardware required")
    def test_cuda_batch(self):
        self.check_batch("cuda")

    def test_partial_refinement(self):
        scores = torch.zeros((2, 5, 5))
        scores[:, 0, 0] = 1
        scores[0, 3, 2] = 0.7
        scores[1, 2, 2] = 0.8
        # First field's candidate is interior. The second is a boundary match.
        pos, value = acc._batch_peak(scores, torch.tensor([[2, 0], [2, 1]]))
        np.testing.assert_equal(pos.numpy(), [[3, 2], [2, 2]])
        np.testing.assert_allclose(value.numpy(), [0.7, 0])

    def test_limits(self):
        v = SimpleNamespace(settings={"workers": 12})
        g = {"size": [1080, 1280]}
        with patch.object(
            torch.cuda, "mem_get_info", return_value=(15 << 30, 15 << 30)
        ):
            self.assertEqual(rb._limits(v, g, "cuda", None, None), (4, 3))
            self.assertEqual(rb._limits(v, g, "cuda", 1, 1), (1, 1))
        with patch.object(
            torch.cuda, "mem_get_info", return_value=(256 << 20, 15 << 30)
        ):
            self.assertEqual(rb._limits(v, g, "cuda", None, None), (1, 3))
        for batch, readers in ((0, None), (None, 0), (9, 4), (4, 5)):
            with self.assertRaises(ValueError):
                rb._limits(v, g, "cuda", batch, readers)

    def test_acquisition_order_and_remainder(self):
        rng = np.random.default_rng(38)
        mosaic = rng.integers(0, 65536, (144, 208), dtype=np.uint16)
        v = SimpleNamespace(
            settings={"anchor": 0, "workers": 2},
            h=144,
            w=208,
            read=lambda c, x, y, w, h: mosaic[y : y + h, x : x + w],
        )
        coords = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)]
        g = {"size": [80, 80], "names": ["DNA"], "stage": [], "rc": coords}

        def plane(g, i, c):
            y, x = [p * 64 for p in coords[i]]
            return mosaic[y : y + 80, x : x + 80]

        args = (v, g, 0, 20, lambda *_: None)
        with patch.object(rb, "plane", side_effect=plane):
            cpu = rb.register(*args, io_workers=1)
            parallel = rb.register(*args, io_workers=2)
            np.testing.assert_array_equal(cpu["positions_yx"], parallel["positions_yx"])
            self.assertEqual(parallel["io_workers"], 2)
            self.assertEqual(cpu["batch_sizes"], [])

            # Explicitly exercise dispatch on Torch CPU in CPU-only CI.
            def on_cpu(patches, raws, margin, device):
                self.assertEqual(device, "cuda")
                return acc.match_patches(patches, raws, margin, "cpu")

            with (
                patch.object(rb, "require_device"),
                patch.object(
                    torch.cuda, "mem_get_info", return_value=(8 << 30, 8 << 30)
                ),
                patch.object(rb, "match_patches", side_effect=on_cpu),
            ):
                batched = rb.register(*args, device="cuda")
                self.assertEqual(batched["batch_sizes"], [4, 2])
                np.testing.assert_allclose(
                    cpu["positions_yx"], batched["positions_yx"], atol=0.002
                )
                np.testing.assert_allclose(cpu["ncc"], batched["ncc"], atol=0.002)
                with patch.object(
                    rb, "match_patches", side_effect=RuntimeError("device error")
                ):
                    with self.assertRaisesRegex(RuntimeError, "device error"):
                        rb.register(*args, device="cuda")

    def test_no_implicit_device_change(self):
        with patch.object(
            acc, "capabilities", return_value={"cuda": False, "reason": "unavailable"}
        ):
            with self.assertRaisesRegex(ValueError, "unavailable"):
                rb.register(
                    SimpleNamespace(settings={}, h=64, w=64),
                    {"stage": [], "size": [64, 64], "rc": [[0, 0]]},
                    0,
                    20,
                    print,
                    "cuda",
                )


if __name__ == "__main__":
    unittest.main()
