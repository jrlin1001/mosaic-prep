"""Offline integration tests for selective reruns on real TIFF checkpoints."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import tifffile as tf

import batch
import batch_revision as rev


def quiet(*args):
    pass


class RevisionTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.src = self.base / "parent"
        self.dest = self.base / "revision"
        self.path = self.base / "slide.ome.tif"
        image = np.random.default_rng(15).integers(
            300, 8000, (2, 160, 192), dtype=np.uint16
        )
        image[1, 15:90] = 65535
        tf.imwrite(
            self.path,
            image,
            ome=True,
            photometric="minisblack",
            metadata={
                "axes": "CYX",
                "Channel": {"Name": ["DNA", "CD45"]},
                "PhysicalSizeX": 0.325,
                "PhysicalSizeY": 0.325,
            },
        )
        self.row = {
            "id": "A",
            "kind": "stitched",
            "path": str(self.path),
            "image_qc": {"size": 64, "grid": 2},
            "story": {"scale": 2},
        }

    def original(self, *more):
        return batch.run({"slides": [self.row, *more]}, self.src, log=quiet)

    def revise(self, manifest, **kwargs):
        return rev.run(manifest, self.dest, source=self.src, log=quiet, **kwargs)

    def test_change_qc_and_preserve_other_completed_slide(self):
        original = self.original(dict(self.row, id="B"))
        self.assertEqual(original["status"], "complete")
        before = (self.src / "batch.json").read_bytes()
        manifest = rev.select(self.src, ["A"])
        manifest["slides"][0]["image_qc"]["grid"] = 3
        # Unsealed user artifacts should stay private to the parent.
        (self.src / "A/import/project/note.txt").write_text("review")
        with patch(
            "stitched.import_stitched", side_effect=AssertionError("import repeated")
        ):
            result = self.revise(manifest, keep_complete=True)
        self.assertEqual(result["status"], "complete", result)
        a, b = result["slides"]
        self.assertEqual(a["skipped"], ["import"])
        self.assertEqual(b["skipped"], b["steps"])
        self.assertEqual(result["revision"]["selected"], ["A"])
        self.assertEqual(
            result["revision"]["reused"], {"A": ["import"], "B": b["steps"]}
        )
        self.assertEqual(before, (self.src / "batch.json").read_bytes())
        self.assertFalse((Path(a["project"]) / "note.txt").exists())
        self.assertEqual(
            batch._read(Path(a["image_qc"]).with_name("summary.json"))[
                "sampled_windows"
            ],
            9,
        )
        replay = batch.run(None, self.dest, log=quiet)
        self.assertEqual(replay["status"], "complete")
        self.assertTrue(all(s["steps"] == s["skipped"] for s in replay["slides"]))
        Path(b["story"]).write_text("independent edit")
        self.assertNotEqual(
            Path(original["slides"][1]["story"]).read_text(encoding="utf8"),
            "independent edit",
        )
        self.assertEqual(batch.run(None, self.dest, log=quiet)["status"], "failed")
        self.assertEqual(batch.run(None, self.src, log=quiet)["status"], "complete")

    def test_retry_failed_only_and_select_flagged(self):
        parent = self.original(
            dict(self.row, id="B", path=str(self.base / "missing.tif"))
        )
        self.assertEqual(parent["status"], "failed")
        self.assertEqual(
            [s["id"] for s in rev.select(self.src, "flagged")["slides"]], ["A"]
        )
        plan = rev.select(self.src, "failed")
        plan["slides"][0]["path"] = str(self.path)
        result = self.revise(plan)
        self.assertEqual(result["status"], "complete")
        self.assertEqual([s["id"] for s in result["slides"]], ["B"])
        self.assertEqual(batch.status(self.src)["status"], "failed")

    def test_force_after_change_uses_earlier_difference_and_resume(self):
        self.original()
        plan = rev.select(self.src, ["A"])
        plan["slides"][0]["options"]["anchor"] = 1
        stopped = self.revise(plan, restart="story", pause_after=1)
        self.assertEqual(stopped["status"], "paused")
        self.assertEqual(stopped["revision"]["reused"]["A"], [])
        self.assertEqual(stopped["slides"][0]["done"], ["import"])
        resumed = batch.run(None, self.dest, log=quiet)
        self.assertEqual(resumed["slides"][0]["skipped"], ["import"])
        self.assertEqual(resumed["status"], "complete")

    def test_quant_only_reuses_mask_and_import(self):
        self.row["analysis"] = {
            "mode": "both",
            "segmentation": {"model": "watershed", "diameter": 15},
            "measurement": {"detail": False},
        }
        parent = self.original()
        self.assertEqual(parent["status"], "complete", parent)
        plan = rev.select(self.src, ["A"])
        with patch("batch.analyze", side_effect=AssertionError("segment repeated")):
            result = self.revise(plan, restart="quant")
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["slides"][0]["skipped"], ["import", "segment"])

    def test_changed_checkpoint_is_rejected_unless_forced_before_it(self):
        self.original()
        plan = rev.select(self.src, ["A"])
        file = self.src / "A/image_qc/report/index.html"
        file.write_text("changed")
        with self.assertRaisesRegex(ValueError, "Checkpoint files changed"):
            self.revise(plan, restart="story")
        self.assertFalse(self.dest.exists())
        result = self.revise(plan, restart="image_qc")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["slides"][0]["skipped"], ["import"])
        self.assertEqual(file.read_text(), "changed")

    def test_reject_changed_inputs_and_wrong_output(self):
        self.original()
        plan = rev.select(self.src, ["A"])
        for ids in ([], ["X"], ["A", "A"]):
            with self.assertRaises(ValueError):
                rev.select(self.src, ids)
        with self.assertRaisesRegex(ValueError, "no segment"):
            self.revise(plan, restart="segment")
        with self.assertRaises(ValueError):
            rev.run(plan, self.src / "new", source=self.src)
        with batch._locked(self.src), self.assertRaisesRegex(RuntimeError, "in use"):
            self.revise(plan)
        with self.path.open("ab") as f:
            f.write(b"!")
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            self.revise(plan)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.revise(plan, restart="all")["status"], "complete")
        with self.assertRaises(FileExistsError):
            self.revise(plan)
