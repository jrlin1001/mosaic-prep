"""Check the batched PyTorch path against independent pixel sums."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from pandas.testing import assert_frame_equal

import accelerate
import quant_cuda
from quant import measure


def quiet(*args):
    pass


def fixture():
    labels = np.zeros((293, 319), dtype=np.uint32)
    labels[:280, :280] = 1
    labels[117:132, 130:162] = 2
    labels[280:, :20] = 3
    labels.setflags(write=False)
    planes = np.random.default_rng(7).integers(
        0, 65536, (9, *labels.shape), dtype=np.uint16
    )[:, :, ::-1]
    planes[0] = 65535
    planes[4] = 0
    planes[5, ::3, ::2] = 0
    v = SimpleNamespace(
        h=labels.shape[0],
        w=labels.shape[1],
        names=[f"C{i}" for i in range(len(planes))],
        settings={"device": "cpu", "workers": 2},
        read=lambda ch, x, y, w, h: planes[ch, y : y + h, x : x + w],
    )
    return v, planes, labels


class _Kernels:
    def check_batch(self, compact):
        v, planes, labels = fixture()
        stats = {}
        budget = 8 if compact else quant_cuda._RESULT_BYTES
        with (
            patch.object(quant_cuda, "_SIDE", 128),
            patch.object(quant_cuda, "_RESULT_BYTES", budget),
        ):
            rows = dict(
                quant_cuda.channel_sums(
                    v, labels, 3, range(9), 2, self.device, stats, quiet
                )
            )
        self.assertEqual(stats["device"], self.device)
        self.assertEqual(stats["max_batch_channels"], 1 if compact else 4)
        self.assertEqual(stats["local_ids"], compact)
        self.assertEqual(stats["label_uploads"], 81 if compact else 9)
        self.assertEqual(stats["batches"], 81 if compact else 27)
        self.assertGreater(rows[0][1], 2**32)
        for ch, plane in enumerate(planes):
            self.assertEqual(rows[ch].dtype, np.int64)
            np.testing.assert_array_equal(
                rows[ch],
                [0] + [plane[labels == i].sum(dtype=np.int64) for i in (1, 2, 3)],
            )

    def test_batched_exact(self):
        self.check_batch(False)

    def test_local_ids(self):
        self.check_batch(True)

    def test_sparse_refresh(self):
        v, planes, labels = fixture()
        labels = labels.copy()
        labels[128:] = 0
        labels[:, 128:] = 0
        channels = [2, 6]
        stats = {}
        with (
            patch.object(quant_cuda, "_SIDE", 128),
            patch.object(v, "read", wraps=v.read) as read,
        ):
            rows = dict(
                quant_cuda.channel_sums(
                    v, labels, 1, channels, 1, self.device, stats, quiet
                )
            )
        self.assertEqual(stats["label_uploads"], 1)
        self.assertEqual([r.args[0] for r in read.call_args_list], channels)
        for i in channels:
            self.assertEqual(rows[i][1], planes[i, :128, :128].sum())

    def test_io_failure(self):
        v, _, labels = fixture()
        with (
            patch.object(v, "read", side_effect=OSError("bad tile")),
            self.assertRaisesRegex(OSError, "bad tile"),
        ):
            list(
                quant_cuda.channel_sums(v, labels, 3, [0, 2], 2, self.device, {}, quiet)
            )


class TorchCPU(_Kernels, unittest.TestCase):
    device = "cpu"


@unittest.skipUnless(accelerate.capabilities()["cuda"], "No usable CUDA device")
class TorchCUDA(_Kernels, unittest.TestCase):
    device = "cuda"

    def test_table_refresh_and_append(self):
        v, planes, labels = fixture()
        opts = {"detail": False, "rounding": 3, "log": quiet}
        ref = measure(v, labels, **opts)
        stats = {}
        v.settings["device"] = "cuda"
        actual = measure(v, labels, workers=4, stats=stats, **opts)
        assert_frame_equal(actual, ref, check_exact=True)
        self.assertEqual(stats["device"], "cuda")
        self.assertEqual(stats["max_batch_channels"], 4)
        self.assertEqual(stats["label_uploads"], 1)
        self.assertEqual(stats["io_workers"], 2)
        prior = ref.drop(columns=v.names[3:])
        appended = measure(v, labels, first=3, previous=prior, **opts)
        assert_frame_equal(appended, ref, check_exact=True)
        planes[6] = 12
        refreshed = measure(
            v, labels, first=len(v.names), previous=appended, refresh=[6], **opts
        )
        ref["C6"] = 12.0
        assert_frame_equal(refreshed, ref, check_exact=True)


if __name__ == "__main__":
    unittest.main()
