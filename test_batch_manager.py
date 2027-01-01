"""Exercise the same planning, presets and cohort summary as the local GUI."""

import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import tifffile as tf

import batch
import batch_manager as bm


class Manager(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.file = self.dir / "specimen.ome.tif"
        data = np.random.default_rng(71).integers(0, 500, (2, 128, 192), dtype="uint16")
        tf.imwrite(
            self.file,
            data,
            photometric="minisblack",
            metadata={
                "axes": "CYX",
                "PhysicalSizeX": 0.5,
                "PhysicalSizeY": 0.5,
                "Channel": {"Name": ["DNA", "SMA"]},
            },
        )
        self.slide = {
            "id": "Trial",
            "kind": "stitched",
            "path": str(self.file),
            "options": {"anchor": 0},
        }
        self.root = self.dir / "result"

    def test_reusable_templates(self):
        target = self.dir / "presets"
        opt = {
            "action": "save",
            "name": "Cohort A",
            "settings": {"analysis": "quant", "story": 2},
        }
        bm.templates(opt, target)
        self.assertEqual(bm.templates({}, target)["items"][0]["settings"]["story"], 2)
        with self.assertRaises(ValueError):
            bm.templates(opt, target)
        with self.assertRaises(ValueError):
            bm.templates(
                dict(opt, settings={"path": str(self.file)}, replace=True), target
            )
        self.assertNotIn(str(self.file), (target / "batch-templates.json").read_text())
        self.assertEqual(bm.templates(dict(opt, action="delete"), target)["items"], [])
        for bad in ({"story": 3}, {"grid": 13}, {"image_qc": 1}, {"diameter": 0}):
            with self.assertRaises(ValueError):
                bm.recipe(bad)

    def test_slide_plan(self):
        slide = dict(
            self.slide,
            story={"scale": 16, "channels": [0]},
            histology={"path": "other.tif", "section": "serial"},
        )
        before = copy.deepcopy(slide)
        self.assertEqual(bm.configure([slide])["slides"][0]["story"], slide["story"])
        output = bm.configure(
            [slide], {"analysis": "watershed", "fit": "rigid", "story": 0}
        )["slides"][0]
        self.assertEqual(output["histology"]["section"], "serial")
        self.assertEqual(output["histology"]["mode"], "rigid")
        self.assertEqual(output["analysis"]["segmentation"]["model"], "watershed")
        self.assertNotIn("story", output)
        self.assertEqual(slide, before)

    def test_raw_calibration_and_sheet_route(self):
        import importdesk
        import batch_inputs

        raw = dict(self.slide, kind="raw")
        with patch("project.overview", return_value={"pixel": None, "counts": [2]}):
            with self.assertRaisesRegex(ValueError, "raw pixel size"):
                bm.check_inputs(bm.configure([raw]))
            bm.check_inputs(bm.configure([dict(raw, options={"pixel": 0.4})]))
        for fmt in ("xlsx", "csv"):
            path = self.dir / ("inputs." + fmt)
            path.write_bytes(batch_inputs.sheet_bytes([self.slide], fmt))
            det = importdesk.detect(path)
            self.assertEqual((det["kind"], det["slides"]), ("sheet", 1))

    def test_bad_settings_early(self):
        with self.assertRaisesRegex(ValueError, "label mask"):
            bm.check_inputs(bm.configure([self.slide], {"analysis": "quant"}))
        broken = dict(
            self.slide,
            append=[
                {"path": str(self.file), "stitched_input": True, "moving_anchor": 4}
            ],
        )
        with self.assertRaisesRegex(ValueError, "DNA index"):
            bm.check_inputs(bm.configure([broken]))
        with self.assertRaisesRegex(ValueError, "DNA index"):
            bm.check_inputs(bm.configure([dict(self.slide, options={"anchor": 2})]))

    def test_read_only_cards_and_flags(self):
        m = bm.configure([self.slide], {"grid": 2, "size": 64, "story": 0})
        bm.check_inputs(m)
        response = batch.run(m, self.root, log=lambda *a: None)
        self.assertEqual(response["status"], "complete", response)
        card = bm.cards(self.root, ["Trial"])["cards"][0]
        self.assertEqual((card["channels"], card["windows"]), (2, 4))
        self.assertIsNone(card.get("objects"))
        self.assertGreater(len(card["if_thumb"]), 50)
        self.assertNotIn("if_thumb", bm.cards(self.root, ["Trial"], False)["cards"][0])
        second = batch.run(None, self.root, log=lambda *a: None)
        self.assertEqual(second["slides"][0]["skipped"], ["import", "image_qc"])
        with self.assertRaises(ValueError):
            bm.card(self.root, dict(id="Trial", project=str(self.dir)))
