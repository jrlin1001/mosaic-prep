"""CPU-executable checks for segmentation scheduling and CUDA failure handling."""

import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import tifffile as tf
import torch

from segment import _eval_window, _gpu_batch, _limits, segment


class Image:
    names = ("DNA", "CK")

    def __init__(self, pixels, workers=2):
        self.h, self.w = pixels.shape
        self.pixels = pixels
        self.settings = {"workers": workers}
        self.readers = set()

    def verify(self):
        pass

    def read(self, c, x, y, w, h):
        self.readers.add(threading.get_ident())
        return self.pixels[y : y + h, x : x + w]


class SegmentTests(unittest.TestCase):
    def test_normalization_is_numpy_linear_percentile(self):
        rng = np.random.default_rng(781)
        for dtype in (np.uint8, np.uint16):
            pixels = rng.integers(0, np.iinfo(dtype).max + 1, (1581, 1601), dtype=dtype)
            pixels[0, 0] = np.iinfo(dtype).max
            expected = np.percentile(pixels[::8, ::8], [1, 99.8])
            for workers in (1, 2):
                np.testing.assert_array_equal(
                    _limits(Image(pixels), 0, workers), expected
                )
        with self.assertRaisesRegex(ValueError, "dynamic range"):
            _limits(Image(np.ones((281, 396), np.uint16)), 0, 2)

    def test_batch_limits(self):
        self.assertEqual(
            [_gpu_batch(mib * 1024**2) for mib in (20, 512, 1200, 2100, 4400, 15100)],
            [1, 2, 4, 8, 16, 32],
        )

    def test_oom_retries_until_success_or_batch_one(self):
        net = Mock(gpu=True)
        image = np.eye(32, dtype=np.float32)
        oom = torch.cuda.OutOfMemoryError
        net.eval.side_effect = [oom(), oom(), (image, None, None)]
        with patch("torch.cuda.empty_cache") as clear:
            mask, batch, retries = _eval_window(net, image, 16, {}, Mock())
        self.assertIs(mask, image)
        self.assertEqual((batch, retries, clear.call_count), (4, 2, 2))
        self.assertEqual(
            [c.kwargs["batch_size"] for c in net.eval.call_args_list], [16, 8, 4]
        )
        net.eval.side_effect = oom()
        with self.assertRaises(oom):
            _eval_window(net, image, 1, {}, Mock())
        net.eval.side_effect = RuntimeError("invalid image")
        with self.assertRaisesRegex(RuntimeError, "invalid image"):
            _eval_window(net, image, 8, {}, Mock())

    @staticmethod
    def fake_model(device):
        return SimpleNamespace(
            gpu=device.type == "cuda",
            device=device,
            net=Mock(device=device),
            pretrained_model="local_fixture",
            eval=Mock(),
        )

    @staticmethod
    def run_with_model(image, out, model, device):
        with (
            patch("cellpose.models.model_path", return_value="local_fixture"),
            patch("cellpose.models.CellposeModel", return_value=model) as constructor,
            patch(
                "segment.sha",
                return_value="89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303",
            ),
            patch("torch.set_num_threads"),
        ):
            result = segment(image, out, device=device, tile=256, log=Mock())
            constructor.assert_called_once_with(
                model_type="nuclei", gpu=device == "cuda", device=model.device
            )
            return result

    def test_ordered_readers_preserve_core_ownership(self):
        canvas = np.zeros((512, 512), dtype=np.uint16)
        canvas[200:312, 200:312] = 8192
        v = Image(canvas)
        model = self.fake_model(torch.device("cpu"))
        evaluator = threading.get_ident()

        def evaluate(pixels, **options):
            self.assertEqual(threading.get_ident(), evaluator)
            self.assertFalse(options["normalize"])
            return (pixels > 0).astype("uint32"), None, None

        model.eval.side_effect = evaluate
        with TemporaryDirectory() as root:
            dest = Path(root) / "cells"
            result = self.run_with_model(v, dest, model, "cpu")
            np.testing.assert_array_equal(tf.imread(dest / "labels.tif"), canvas > 0)
        self.assertNotIn(evaluator, v.readers)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["matched_across_windows"], 3)
        self.assertEqual(result["prefetch_workers"], 2)
        self.assertEqual(result["cuda_forward_batches"], 0)
        self.assertEqual(result["model_device"], "cpu")

    def test_cuda_cannot_silently_fall_back(self):
        v = Image(np.arange(65536, dtype=np.uint16).reshape(256, 256))
        with (
            TemporaryDirectory() as root,
            patch("torch.cuda.is_available", return_value=True),
            patch("torch.cuda.current_device", return_value=0),
            patch("torch.cuda.mem_get_info", return_value=(12 * 1024**3, 16 * 1024**3)),
        ):
            with self.assertRaisesRegex(ValueError, "requested device"):
                self.run_with_model(
                    v,
                    Path(root) / "wrong",
                    self.fake_model(torch.device("cpu")),
                    "cuda",
                )
            model = self.fake_model(torch.device("cuda:0"))
            model.eval.return_value = (np.ones((256, 256), np.uint32), None, None)
            with self.assertRaisesRegex(RuntimeError, "No CUDA network execution"):
                self.run_with_model(v, Path(root) / "noop", model, "cuda")
            model.net.register_forward_hook.return_value.remove.assert_called_once()
            self.assertFalse((Path(root) / "noop" / "segmentation.json").exists())


if __name__ == "__main__":
    unittest.main()
