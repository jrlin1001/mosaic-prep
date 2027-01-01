"""Check automatic H&E registration, immutable snapshots and checkpoint reuse."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile as tf
from PIL import Image

import batch
import batch_histology
import paired
from virtual import VirtualImage


def quiet(*args):
    pass


class HistologyBatch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.he = self.root / "stain.tif"
        self.out = self.root / "results"
        # Known contrast-inverted nuclear texture in a smaller H&E canvas.
        rng = np.random.default_rng(193)
        planes = rng.integers(0, 256, (2, 224, 800), dtype=np.uint8)
        planes[1] = cv2.GaussianBlur(planes[1], (0, 0), 1.15)
        tf.imwrite(
            self.root / "if.ome.tif",
            planes.astype(np.uint16) * 190,
            metadata={"axes": "CYX", "Channel": {"Name": ["CK", "DNA"]}},
        )
        stain = planes[1, 7:, 11:].astype(float) / 255
        color = np.rint(255 * np.exp(-stain[..., None] * [1.25, 1.42, 0.52]))
        tf.imwrite(self.he, color.astype(np.uint8), photometric="rgb")
        self.slide = {
            "id": "Case-01",
            "kind": "stitched",
            "path": "if.ome.tif",
            "options": {"pixel": 0.5, "anchor": 1},
            "histology": {"path": self.he.name},
        }

    def start(self):
        manifest = self.root / "queue.json"
        manifest.write_text(json.dumps({"slides": [self.slide]}), encoding="utf8")
        return batch.run(manifest, self.out, log=quiet)["slides"][0]

    def test_atomic_fit_reopens_without_approval(self):
        item = self.start()
        self.assertEqual(item["status"], "complete", item["error"])
        self.assertEqual(item["done"], ["import", "histology"])
        stage = Path(item["histology"])
        self.assertEqual(stage / "project", Path(item["project"]))
        prior = VirtualImage(stage.parent / "import" / "project")
        self.assertEqual(paired.history(prior), [])
        v = VirtualImage(item["project"])
        self.assertEqual(v.meta, prior.meta)
        meta = json.loads((stage / "summary.json").read_text(encoding="utf8"))
        self.assertFalse(meta["reviewed"])
        self.assertEqual(meta["marker"], "DNA")
        self.assertEqual(meta["section"], "same")
        self.assertGreater(meta["score"], 0.85)
        fit_id = meta["fit_id"]
        fit = paired.load(v, fit_id, log=quiet)
        self.assertEqual(fit["digest"], meta["digest"])
        self.assertEqual(paired.history(v), [fit_id])
        with self.assertRaisesRegex(ValueError, "Review"):
            paired.export(v, fit_id, digest=fit["digest"], image=True, log=quiet)
        self.assertFalse(list(v.folder.rglob("Export-*")))
        self.assertTrue((stage / "index.html").is_file())
        for name in ("fixed.png", "moving.png", "aligned.png", "thumb.jpg"):
            with Image.open(stage / name) as im:
                if name == "thumb.jpg":
                    self.assertLessEqual(max(im.size), 320)
                im.verify()
        second = batch.run(None, self.out, log=quiet)["slides"][0]
        self.assertEqual(second["skipped"], item["done"])
        self.he.write_bytes(self.he.read_bytes() + b"modified")
        third = batch.run(None, self.out, log=quiet)["slides"][0]
        self.assertEqual(third["status"], "failed")
        self.assertIn("inputs changed", third["error"])

    def test_serial_sections_remain_restricted(self):
        self.slide["histology"].update(section="serial", mode="similarity", channel=1)
        item = self.start()
        self.assertEqual(item["status"], "complete", item["error"])
        v = VirtualImage(item["project"])
        fit = paired.load(v, paired.history(v)[0], log=quiet)
        self.assertEqual(fit["section"], "serial")
        with self.assertRaisesRegex(ValueError, "serial sections"):
            paired.export(
                v, fit["id"], digest=fit["digest"], reviewed=True, mask=self.he
            )

    def test_bad_channel_leaves_no_fit(self):
        self.slide["histology"]["channel"] = 12
        item = self.start()
        self.assertEqual(item["status"], "failed")
        self.assertIn("DNA channel", item["error"])
        self.assertFalse((self.out / self.slide["id"] / "histology").exists())
        self.assertFalse(list(self.out.rglob("Pair-*")))

    def test_invalid_options(self):
        for opts in (
            {"reviewed": True},
            {"section": "unknown"},
            {"channel": -1},
            {"mode": "translation"},
            {"channel": True},
            {"path": " "},
        ):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                batch_histology.validate({"path": str(self.he), **opts})


if __name__ == "__main__":
    unittest.main()
