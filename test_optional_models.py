"""No model downloads. Exercise a persistent stand-in through a real child process."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tifffile as tf

import optional_models
from preview import Crop
from segment import segment, sha

MOCK = """
import json, sys
import numpy as np
for index,line in enumerate(sys.stdin,1):
    r = json.loads(line)
    assert index == r["index"]
    a = np.load("input.npy",allow_pickle=False)
    assert a.dtype == np.uint16 and list(a.shape) == r["shape_yxc"]
    assert a.shape[2] == (2 if r["model"]=="mesmer" else 1)
    assert r["pixel_size_um"] == 0.5
    # Sparse, noncompact instance IDs stress the remap before halo matching.
    labels = np.where(a[...,0]>1000,2**33,0)
    np.save("labels.npy",labels)
    print(json.dumps({"device": r["device"],"version":"mock","weights_sha256":"a"*64}),flush=True)
"""


class Image:
    names = ("DNA", "Membrane")
    h, w = 240, 512

    def __init__(self, root):
        self.settings = {"pixel": 0.5, "workers": 1}
        self.folder = root
        self.folder.mkdir()
        self.pixels = np.zeros((self.h, self.w), np.uint16)
        self.pixels[80:140, 230:282] = 5000

    def verify(self):
        pass

    def read(self, c, x, y, w, h):
        return self.pixels[y : y + h, x : x + w] + c


class OptionalModels(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.v = Image(self.root / "project")
        self.script = self.root / "mock model.py"
        self.script.write_text(MOCK, encoding="utf8")
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in list(os.environ):
            if name.startswith(
                ("MOSAIC_PREP_CUSTOM", "MOSAIC_PREP_MESMER", "MOSAIC_PREP_UNMICST")
            ):
                os.environ.pop(name)

    def test_external_segmentation_merges_and_records_adapter(self):
        for model, secondary, kind in [
            ("mesmer", 1, "cells"),
            ("unmicst", None, "nuclei"),
        ]:
            os.environ["MOSAIC_PREP_" + model.upper()] = str(self.script)
            self.assertTrue(optional_models.availability()[model])
            out = self.root / model
            result = segment(
                Crop(self.v, 256, 120),
                out,
                model=model,
                secondary=secondary,
                tile=256,
                halo=32,
            )
            self.assertEqual(result["kind"], kind)
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["matched_across_windows"], 1)
            self.assertEqual(result["adapter_sha256"], sha(self.script))
            self.assertEqual(result["mask_sha256"], sha(out / "labels.tif"))
            self.assertEqual(
                json.loads((out / "segmentation.json").read_text())["weights_sha256"],
                "a" * 64,
            )
            np.testing.assert_array_equal(
                tf.imread(out / "labels.tif"), self.v.pixels > 0
            )

    def test_rejects_missing_untrusted_or_incompatible_configuration(self):
        self.assertFalse(any(optional_models.availability().values()))
        out = self.root / "out"
        inside = self.v.folder / "danger.py"
        inside.write_text(MOCK, encoding="utf8")
        for value in ("", "local.py", str(inside)):
            os.environ["MOSAIC_PREP_UNMICST"] = value
            with self.assertRaises(ValueError):
                segment(self.v, out, model="unmicst")
        for model, secondary in [("mesmer", None), ("mesmer", 0), ("unmicst", 1)]:
            with self.assertRaises(ValueError):
                segment(self.v, out, model=model, secondary=secondary)
        with self.assertRaises(ValueError):
            segment(self.v, out, model="custom", expansion=1)
        self.assertFalse(out.exists())

    def test_rejects_incorrect_mask_and_device(self):
        path = self.root / "labels.npy"
        for labels in [
            np.zeros((4, 5)),
            np.zeros((3, 2), np.uint16),
            -np.ones((4, 5), np.int16),
        ]:
            np.save(path, labels)
            with self.assertRaises(ValueError):
                optional_models._labels(path, (4, 5))
        self.script.write_text(MOCK.replace('r["device"]', '"cuda"'), encoding="utf8")
        os.environ["MOSAIC_PREP_UNMICST"] = str(self.script)
        out = self.root / "out"
        with self.assertRaisesRegex(ValueError, "device"):
            segment(self.v, out, model="unmicst")
        self.assertFalse((out / "segmentation.json").exists())

    def test_custom_weights_require_digest_before_cellpose(self):
        os.environ["MOSAIC_PREP_CUSTOM"] = str(self.script)
        os.environ["MOSAIC_PREP_CUSTOM_SHA256"] = "0" * 64
        out = self.root / "custom"
        with patch("segment._run") as run:
            with self.assertRaisesRegex(ValueError, "SHA256"):
                segment(self.v, out, model="custom")
            run.assert_not_called()
            digest = sha(self.script)
            os.environ["MOSAIC_PREP_CUSTOM_SHA256"] = digest
            os.environ["MOSAIC_PREP_CUSTOM_KIND"] = "nuclei"
            out.mkdir()
            run.return_value = {"weights_sha256": digest}
            data = segment(self.v, out, model="custom")
            self.assertEqual(data["kind"], "nuclei")
            self.assertEqual(run.call_args.kwargs["weights"], self.script)


if __name__ == "__main__":
    unittest.main()
