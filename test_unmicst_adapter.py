"""Protocol and CLI fixtures only. No TensorFlow or external weights required."""

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from optional_models import _worker

SOLO = """
import os
from types import SimpleNamespace
import numpy as np
class UNet2D:
    Session = SimpleNamespace(list_devices=lambda: [SimpleNamespace(device_type='CPU')])
    hp = {'nClasses':3}
    @staticmethod
    def singleImageInferenceSetup(folder,gpu,mean,std):
        assert os.environ['CUDA_VISIBLE_DEVICES'] == '-1'
        assert (gpu,mean,std) == (-1,-1,-1)
        assert not hasattr(UNet2D,'opened')
        UNet2D.opened = True
        print('fixture loading')
    @staticmethod
    def singleImageInference(image,mode,index):
        assert mode == 'accumulate' and image.shape == (32,48)
        return np.full_like(image, 0.25 if index == 1 else 0.75)
    @staticmethod
    def singleImageInferenceCleanup():
        pass
"""

S3 = """
from pathlib import Path
import argparse
import tifffile as tf
import numpy as np
parser = argparse.ArgumentParser()
for i in ['imagePath','contoursClassProbPath','nucleiClassProbPath','outputPath',
          'probMapChan','crop','numWorkers']:
    parser.add_argument('--'+i, required=True)
a=parser.parse_args()
assert (a.probMapChan,a.crop,a.numWorkers) == ('1','plate','1')
src=tf.imread(a.imagePath, key=0)
assert src.shape == (64,96)
for path, val in [(a.contoursClassProbPath,63),(a.nucleiClassProbPath,191)]:
    pm=tf.imread(path)
    assert pm.shape == src.shape and abs(pm.mean()-val)<2
folder=Path(a.outputPath)/'window'
folder.mkdir()
tf.imwrite(folder/'nuclei.ome.tif', np.uint32(src>0)*12)
print('S3 fixture')
"""


class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Solo fixture ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        solo = root / "UnMicst1-5.py"
        s3 = root / "S3segmenter.py"
        solo.write_text(SOLO)
        s3.write_text(S3)
        folder = root / "models" / "nucleiDAPI1-5"
        folder.mkdir(parents=True)
        for name in (
            "hp.data",
            "datasetMean.data",
            "datasetStDev.data",
            "model.ckpt.index",
            "model.ckpt.data-00000-of-00001",
        ):
            (folder / name).write_bytes(b"q")
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "MOSAIC_PREP_SOLO_SCRIPT": str(solo),
                    "MOSAIC_PREP_S3_SCRIPT": str(s3),
                    "MOSAIC_PREP_S3_PYTHON": sys.executable,
                },
            )
        )
        self.request = {
            "protocol": 1,
            "model": "unmicst",
            "device": "cpu",
            "shape_yxc": [64, 96, 1],
            "pixel_size_um": 0.325,
        }
        self.cmd = [
            sys.executable,
            "-I",
            "-u",
            str(Path(__file__).with_name("unmicst_adapter.py")),
        ]

    def test_protocol_and_external_cli(self):
        a = np.zeros((64, 96, 1), dtype="uint16")
        with _worker(self.cmd) as predict:
            blank, identity = predict(a, self.request)
            self.assertFalse(blank.any())
            self.assertEqual(identity[1], hashlib.sha256(b"qqqqq").hexdigest())
            for x in (19, 40):
                a[:, x] = 4000
                labels, current = predict(a, self.request)
                self.assertEqual(identity, current)
                np.testing.assert_array_equal(labels, a[:, :, 0] > 0)

    def test_rejects_unconfirmed_device(self):
        with (
            self.assertRaisesRegex(ValueError, "Adapter failed"),
            _worker(self.cmd) as predict,
        ):
            predict(
                np.zeros((64, 96, 1), dtype="uint16"), dict(self.request, device="cuda")
            )


if __name__ == "__main__":
    unittest.main()
