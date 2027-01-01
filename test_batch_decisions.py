"""Check binding to immutable batch receipts, independent review states and exports."""

import csv
import io
import json
import unittest
from pathlib import Path

import batch
import batch_decisions
import batch_manager
import batch_report
import test_batch_histology as fixture


class Decisions(unittest.TestCase):
    setUp = fixture.HistologyBatch.setUp
    start = fixture.HistologyBatch.start

    def card(self):
        return batch_manager.cards(self.out, ["Case-01"], False)["cards"][0]

    def args(self):
        return {
            "id": "Case-01",
            "output": str(self.out),
            "revision": self.card()["review"]["revision"],
        }

    def test_paired_approval_replay_and_revoke(self):
        slide = self.start()
        stage = Path(slide["histology"])
        summary = (stage / "summary.json").read_bytes()
        query = self.args()
        crop = batch_decisions.request(
            "batchDecision", dict(query, op="crop", x=177, y=70)
        )
        self.assertEqual(crop["rect"], [0, 0, 512, 224])
        self.assertTrue(crop["aligned"].startswith("data:image/png;base64,"))
        with self.assertRaisesRegex(ValueError, "Approve"):
            batch_decisions.request("batchStory", query)
        vals = dict(query, qc="approved", he="approved", note="Private note")
        with self.assertRaisesRegex(ValueError, "native landmarks"):
            batch_decisions.request("batchDecision", vals)
        batch_decisions.request("batchDecision", dict(vals, inspected=True))
        with self.assertRaisesRegex(ValueError, "review changed"):
            batch_decisions.request("batchDecision", dict(vals, inspected=True))
        story = batch_decisions.request("batchStory", self.args())
        self.assertTrue(Path(story["story"]).is_file())
        self.assertEqual((stage / "summary.json").read_bytes(), summary)
        self.assertFalse(json.loads(summary)["reviewed"])
        second = batch.run(None, self.out, log=fixture.quiet)["slides"][0]
        self.assertEqual(second["skipped"], slide["done"])
        self.assertTrue(self.card()["he"]["reviewed"])
        table = batch_report.render(self.out, "csv").decode("utf-8-sig")
        row = next(csv.DictReader(io.StringIO(table)))
        self.assertEqual((row["slide_qc"], row["he_fit"]), ("Approved", "Approved"))
        self.assertNotIn("Private note", table)
        self.assertNotIn(b"Private note", batch_report.render(self.out, "html"))
        record = batch_decisions.request(
            "batchDecision", dict(self.args(), qc="approved", he="revisit")
        )
        self.assertEqual(record["count"], 2)
        with self.assertRaisesRegex(ValueError, "Approve"):
            batch_decisions.request("batchStory", self.args())

    def test_serial_story_and_changed_inputs(self):
        self.slide["histology"]["section"] = "serial"
        self.start()
        batch_decisions.request(
            "batchDecision",
            dict(self.args(), qc="approved", he="approved", inspected=True),
        )
        with self.assertRaisesRegex(ValueError, "Unknown"):
            batch_decisions.request("batchStory", dict(self.args(), mask="labels.tif"))
        self.assertEqual(
            batch_decisions.request("batchStory", self.args())["section"], "serial"
        )
        self.he.write_bytes(self.he.read_bytes() + b"x")
        self.assertFalse(self.card()["he"]["reviewed"])
        with self.assertRaisesRegex(ValueError, "Companion image changed"):
            batch_decisions.request("batchStory", self.args())

    def test_no_pair_or_unrecognized_slide(self):
        del self.slide["histology"]
        self.start()
        with self.assertRaisesRegex(ValueError, "completed"):
            batch_decisions.request(
                "batchDecision", dict(self.args(), id="../other", qc="approved")
            )
        with self.assertRaisesRegex(ValueError, "valid"):
            batch_decisions.request(
                "batchDecision",
                dict(self.args(), qc="approved", he="approved", inspected=True),
            )
        batch_decisions.request(
            "batchDecision", dict(self.args(), qc="revisit", note="Focus")
        )
        self.assertEqual(self.card()["review"]["note"], "Focus")
        with self.assertRaisesRegex(ValueError, "no H&E"):
            batch_decisions.request("batchStory", self.args())

    def test_corrupted_checkpoint(self):
        slide = self.start()
        (Path(slide["histology"]) / "aligned.png").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checkpoint changed"):
            batch_decisions.request(
                "batchDecision",
                dict(self.args(), qc="approved", he="approved", inspected=True),
            )
