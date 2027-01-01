"""Portable reports from cohort cards, without local paths or active content."""

import csv
import io
import unittest
from unittest.mock import patch

import batch_report as report


class BatchReport(unittest.TestCase):
    def setUp(self):
        self.slides = [
            {
                "id": "A",
                "status": "complete",
                "started_at": 1700000000,
                "elapsed_s": 70.1,
                "steps": ["histology"],
                "done": ["histology"],
                "project": "/private/slide",
            },
            {
                "id": "B",
                "status": "failed",
                "error": "Cannot read C:\\private\\image.tif",
            },
            {"id": "C", "status": "pending", "steps": ["histology"]},
        ]
        self.cards = [
            {
                "id": "A",
                "warnings": ["private warning /private/slide"],
                "cycles": 2,
                "channels": 8,
                "objects": 619,
                "flagged": 0,
                "markers": [{"marker": "=A1", "flags": "High variance"}],
                "he": {
                    "section": "same",
                    "marker": "DNA",
                    "score": 0.98,
                    "overlap_fraction": 0.973,
                    "reviewed": False,
                },
                "if_thumb": "ABC=",
                "he_thumb": "DEF=",
                "caption": "<script>bad()",
            },
            {"id": "B", "warnings": ["QC unavailable C:\\private"]},
            {"id": "C"},
        ]
        for obj, name, result in [
            (report.batch, "status", {"version": "1.9", "slides": self.slides}),
            (report.batch_manager, "cards", {"cards": self.cards[::-1]}),
        ]:
            stub = patch.object(obj, name, return_value=result)
            self.addCleanup(stub.stop)
            stub.start()

    def test_csv(self):
        text = report.render("results", "csv").decode("utf-8-sig")
        self.assertNotIn("private", text)
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual([r["slide_id"] for r in rows], ["A", "B", "C"])
        self.assertEqual(rows[0]["registration_flags"], "0")
        self.assertEqual(rows[0]["he_fit"], "Awaiting review")
        self.assertEqual(rows[0]["he_overlap_fraction"], "0.973")
        self.assertTrue(rows[0]["channel_flags"].startswith("'="))
        self.assertEqual(rows[1]["registration_flags"], "")
        self.assertEqual(rows[2]["he_fit"], "No fit yet")
        report.batch_manager.cards.assert_called_once_with(
            "results", ["A", "B", "C"], thumbs=False
        )

    def test_html(self):
        text = report.render("results", "html").decode()
        self.assertEqual(text.count("data:image/jpeg;base64,"), 2)
        self.assertEqual(text.count("<article>"), 3)
        self.assertIn("1 of 3 slides complete", text)
        self.assertIn("Awaiting review", text)
        self.assertIn("97.3%", text)
        self.assertIn("UTC", text)
        self.assertIn("&lt;script&gt;", text)
        self.assertNotIn("<script>", text)
        self.assertNotIn("private", text)
        self.assertNotIn("http", text.replace("http-equiv", ""))

    def test_unavailable(self):
        self.slides[0]["steps"] = ["histology"]
        del self.cards[0]["he"]
        self.assertIn("Unavailable", report.render(".", "html").decode())
        with self.assertRaisesRegex(ValueError, "CSV or HTML"):
            report.render(".", "xlsx")
