"""Read-only detection tests. The import actions still go through the real engine."""

import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import tifffile as tf
from PIL import Image

import batch
from importdesk import detect
from stitched import import_stitched


class TestImportDesk(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.stack = np.ones((2, 64, 80), dtype=np.uint16)
        self.meta = {
            "axes": "CYX",
            "PhysicalSizeX": 0.325,
            "PhysicalSizeY": 0.325,
            "Channel": {"Name": ["CD45", "DNA_1"]},
        }

    def write(self, filename):
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        tf.imwrite(path, self.stack, photometric="minisblack", metadata=self.meta)
        return path

    def test_stitched_and_project(self):
        path = self.write("Example slide.ome.tif")
        with patch.object(tf.TiffPage, "asarray", side_effect=AssertionError):
            result = detect(f'"{path}"')
        self.assertEqual(result["kind"], "stitched")
        self.assertEqual(result["reference"], "DNA_1")
        self.assertEqual(result["size"], [64, 80])
        self.assertEqual(result["pixel"], 0.325)
        self.assertEqual(result, detect(self.root))
        v = import_stitched(path, self.root / "slide")
        expected = detect(v.folder)
        self.assertEqual(detect(v.folder / "project.json"), expected)
        self.assertEqual(expected["kind"], "project")
        self.assertEqual(expected["channels"], 2)

    def test_grids(self):
        for c in range(2):
            for col in range(2):
                self.write(f"cycle0{c + 1}/r01_c0{col + 1}.ome.tif")
        item = detect(self.root)
        self.assertEqual(item["kind"], "raw")
        self.assertTrue(item["grid"])
        self.assertEqual(item["cycles"], 2)
        self.assertEqual(item["fields"], 4)
        self.assertEqual(detect(self.root / "cycle01")["fields"], 2)

    def test_multifield_input(self):
        raw = self.root / "raw"
        raw.mkdir()
        path = raw / "cycle.ome.tif"
        with tf.TiffWriter(path, ome=True) as writer:
            for x in (0.0, 20.0):
                meta = dict(
                    self.meta,
                    Plane={"PositionX": [x, x], "PositionY": [0.0, 0.0]},
                )
                writer.write(self.stack, photometric="minisblack", metadata=meta)
        (self.root / "markers.csv").write_text("marker_name\nCD45\nDNA\n")
        for p in (self.root, raw, path):
            item = detect(p)
            self.assertEqual(item["kind"], "raw")
            self.assertEqual(item["fields"], 2)
            self.assertFalse(item["grid"])

    def test_no_silent_multiscene_choice(self):
        path = self.root / "series.ome.tif"
        with tf.TiffWriter(path, ome=True) as writer:
            for _ in range(2):
                writer.write(self.stack, photometric="minisblack", metadata=self.meta)
        with self.assertRaisesRegex(ValueError, "series index"):
            detect(path)

    def test_channels_and_companions(self):
        for i in (1, 2):
            tf.imwrite(self.root / f"channel{i}.tif", self.stack[0])
        item = detect(self.root)
        self.assertEqual(item["kind"], "stitched")
        self.assertEqual(item["channels"], 2)
        rgb = np.ones((64, 80, 3), dtype=np.uint8)
        for ext in (".tif", ".png", ".jpg"):
            he = self.root / ("HE" + ext)
            Image.fromarray(rgb).save(he)
            self.assertEqual(detect(he)["kind"], "pair")

    def test_thumbnail_is_not_the_slide(self):
        rgb = np.ones((80, 96, 3), np.uint8)
        tiny = np.ones((24, 32), np.uint8)
        he = self.root / "brightfield.tif"
        with tf.TiffWriter(he) as writer:
            writer.write(tiny, photometric="minisblack")
            writer.write(rgb, photometric="rgb")
        self.assertEqual(detect(he)["kind"], "pair")
        fluorescence = self.root / "if.ome.tif"
        with tf.TiffWriter(fluorescence, ome=True) as writer:
            writer.write(rgb[:24, :32], photometric="rgb")
            writer.write(self.stack, photometric="minisblack", metadata=self.meta)
        self.assertEqual(detect(fluorescence)["kind"], "stitched")

    def test_batch_input_and_saved_run(self):
        data = {
            "slides": [
                {"id": "S1", "kind": "stitched", "path": "S1.ome.tif", "options": {}}
            ]
        }
        path = self.root / "batch.json"
        path.write_text(json.dumps(data))
        self.assertEqual(detect(path)["kind"], "batch")
        self.assertEqual(detect(self.root)["path"], str(path))
        path.write_text(json.dumps(batch._new(data, self.root)))
        self.assertEqual(detect(self.root)["kind"], "resume")

    def test_invalid(self):
        unrelated = self.root / "other.json"
        unrelated.write_text('{"type":"FeatureCollection"}')
        for p in (unrelated, self.root / "missing", "", None, self.root):
            with self.assertRaises(ValueError):
                detect(p)
