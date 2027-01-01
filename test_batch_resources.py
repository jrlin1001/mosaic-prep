"""The run monitor uses committed outputs and read-only system metrics."""

import unittest
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import batch
import batch_resources as resources


class Estimates(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.run = batch._new(
            {
                "slides": [
                    {
                        "id": tag,
                        "path": "a.tif",
                        "kind": "stitched",
                        "options": {},
                        "story": True,
                    }
                    for tag in ("A", "B", "C")
                ]
            },
            self.root,
        )
        self.run.update(status="running", peak_parallel=2)
        self.first, self.second, self.third = self.run["slides"]
        self.first.update(
            status="complete",
            done=["import", "story"],
            timings={"import": 3, "story": 7},
        )
        self.sizes = {}
        for step, n in [("import", 2048), ("story", 4096)]:
            path = self.root / "A" / step
            path.mkdir(parents=True)
            data = {"files": ["x.bin"]}
            batch._write(path / batch.RECEIPT, data)
            (path / "x.bin").write_bytes(bytes(n))
            self.sizes[step] = n + (path / batch.RECEIPT).stat().st_size
            self.first["seals"][step] = batch._digest(data)
        self.addCleanup(resources._size.cache_clear)

    def estimate(self):
        return resources._estimate(self.run, self.root)

    def test_current_stage_parallel_timing_and_size(self):
        self.assertEqual(self.estimate()["seconds"], 10)
        self.run["peak_parallel"] = 1
        self.assertEqual(self.estimate()["seconds"], 20)
        self.second.update(
            status="running", done=["import"], current="story", stage_started_at=95.0
        )
        with patch.object(resources.time, "time", return_value=100.0):
            self.assertEqual(self.estimate()["seconds"], 12)
        self.assertEqual(
            self.estimate()["output_bytes"],
            sum(self.sizes.values()) + self.sizes["story"],
        )
        self.assertEqual(resources._size.cache_info().misses, 2)
        self.run["status"] = "paused"
        self.assertIsNone(self.estimate()["seconds"])

    def test_resume_recheck_and_errors_are_excluded(self):
        self.third.update(status="failed")
        self.second["seals"]["import"] = "verifying"
        self.assertEqual(self.estimate()["output_bytes"], self.sizes["story"])
        self.assertEqual(self.estimate()["seconds"], 7)
        self.first["skipped"].append("story")
        self.assertIsNone(self.estimate()["output_bytes"])
        self.assertIsNone(self.estimate()["seconds"])

    def test_unseen_stage_and_missing_data(self):
        self.second["steps"].append("ome")
        self.assertIsNone(self.estimate()["output_bytes"])
        self.assertIsNone(self.estimate()["seconds"])
        self.second.update(status="failed")
        self.first["seals"]["import"] = "invalid"
        self.assertIsNone(self.estimate()["output_bytes"])
        self.assertEqual(self.estimate()["seconds"], 10)

    def test_no_unverified_files_or_directory_traversal(self):
        # The optional report can never make its parent stage appear larger.
        (self.root / "A" / "story" / "later.html").write_bytes(bytes(200))
        self.assertEqual(self.estimate()["output_bytes"], sum(self.sizes.values()) * 2)
        for tag, step in [("..", "story"), ("A", "../import")]:
            self.assertIsNone(resources._size(self.root, tag, step, "x"))
        for name in ("../import/x.bin", "/other", "C:/other", r"..\other"):
            data = {"files": [name]}
            batch._write(self.root / "A" / "story" / batch.RECEIPT, data)
            self.first["seals"]["story"] = batch._digest(data)
            self.assertIsNone(self.estimate()["output_bytes"])

    def test_metrics_do_not_modify_queue(self):
        path = self.root / "batch.json"
        batch._write(path, self.run)
        before = path.read_bytes()
        with patch.object(resources, "_nvidia_smi", return_value=None):
            metrics = resources.snapshot(self.root)
        self.assertEqual(metrics["gpus"], [])
        self.assertGreater(metrics["disk_total"], 0)
        self.assertGreaterEqual(metrics["disk_free"], 0)
        self.assertEqual(metrics["estimate"]["sample"], 1)
        self.assertEqual(before, path.read_bytes())

    @patch.object(resources, "_nvidia_smi", return_value="nvidia-smi")
    def test_gpus_and_missing_counters(self, _):
        report = SimpleNamespace(
            stdout="0, 12, 340, 4096\n1, [N/A], 35, 2048\ninvalid\n"
        )
        with patch.object(resources.subprocess, "run", return_value=report):
            cards = resources._gpus()
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0]["percent"], 12)
        self.assertEqual(cards[0]["total_mib"], 4096)
        self.assertIsNone(cards[1]["percent"])
        self.assertEqual(cards[1]["used_mib"], 35)
        for error in (OSError(), TimeoutExpired("nvidia-smi", 2)):
            with patch.object(resources.subprocess, "run", side_effect=error):
                self.assertEqual(resources._gpus(), [])


if __name__ == "__main__":
    unittest.main()
