"""Batch Manager scheduling tests. Tiny real TIFFs, no GPU or network required."""

import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import tifffile as tf

import batch


def quiet(*args):
    pass


class Resources(unittest.TestCase):
    def test_budget(self):
        auto = {"max_parallel": 0, "memory_gb": 3}
        with patch.object(batch, "_capacity", return_value=(12, 10.0)):
            self.assertEqual(batch.resources(auto)["slots"], 3)
            self.assertEqual(batch.resources()["slots"], 1)
            self.assertEqual(batch.resources({"max_parallel": 2})["slots"], 2)
            raw = {"kind": "raw", "options": {"workers": 7}}
            self.assertEqual(batch.resources(auto, [raw] * 3)["slots"], 1)
            gpu = {"kind": "stitched", "options": {"device": "cuda"}}
            also = {"kind": "raw", "analysis": {"segmentation": {"device": "cuda"}}}
            self.assertEqual(batch.resources(auto, [gpu, also])["slots"], 1)
            cpu = {"kind": "stitched"}
            self.assertEqual(batch.resources(auto, [gpu, also, cpu])["slots"], 2)
        for capacity in ((2, 22.0), (32, 0.1), (32, None)):
            with patch.object(batch, "_capacity", return_value=capacity):
                self.assertEqual(batch.resources(auto)["slots"], 1)

    def test_invalid_schedule(self):
        for option in (
            {"max_parallel": True},
            {"max_parallel": 9},
            {"max_parallel": -1},
            {"memory_gb": 0},
            {"memory_gb": float("nan")},
            {"memory_gb": "12"},
            {"devices": [1]},
            [],
        ):
            with self.subTest(option=option), self.assertRaises(ValueError):
                batch.resources(option)


class Scheduler(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.output = self.folder / "batch output"
        self.image = self.folder / "example β.ome.tif"
        self.planes = np.random.default_rng(47).integers(
            0, 6500, (2, 208, 256), dtype=np.uint16
        )
        tf.imwrite(
            self.image,
            self.planes,
            ome=True,
            tile=(64, 64),
            photometric="minisblack",
            metadata={
                "axes": "CYX",
                "Channel": {"Name": ["DNA", "CK"]},
                "PhysicalSizeX": 0.325,
                "PhysicalSizeY": 0.325,
            },
        )
        self.slides = [
            {"kind": "stitched", "id": label, "path": str(self.image), "ome": True}
            for label in ("SlideA", "SlideB", "SlideC")
        ]
        self.manifest = {"slides": self.slides}
        # Assert the same concurrency on small CI hosts without loading large images.
        cap = patch.object(batch, "_capacity", return_value=(12, 12.0))
        cap.start()
        self.addCleanup(cap.stop)
        self.schedule = {"max_parallel": 2, "memory_gb": 2}

    def test_live_parallel_pause_restart_and_verify(self):
        stop = threading.Event()
        both = threading.Event()

        def observe(stage, message):
            # Request pause once both slots are busy. Both in-flight stages
            # should commit, but no new stage may start until resume.
            if stage == "batch" and message.endswith(" · import"):
                statuses = batch.status(self.output)["slides"]
                if sum(s.get("current") == "import" for s in statuses) == 2:
                    both.set()
                    stop.set()

        partial = batch.run(
            self.manifest,
            self.output,
            log=observe,
            stop=stop.is_set,
            schedule=self.schedule,
        )
        self.assertTrue(both.is_set())
        self.assertEqual(partial["status"], "paused", partial)
        self.assertEqual(partial["peak_parallel"], 2)
        self.assertEqual(
            [s["status"] for s in partial["slides"]], ["paused", "paused", "pending"]
        )
        for item in partial["slides"][:2]:
            self.assertEqual(item["done"], ["import"])
            self.assertTrue((Path(item["project"]) / "project.json").is_file())
            self.assertGreater(item["elapsed_s"], 0)
        resumed = batch.run(None, self.output, log=quiet)
        self.assertEqual(resumed["status"], "complete", resumed)
        self.assertEqual(resumed["schedule"]["slots"], 2)
        self.assertEqual(batch.status(self.output), resumed)
        self.assertEqual(
            [row["id"] for row in resumed["slides"]], [s["id"] for s in self.slides]
        )
        for i, item in enumerate(resumed["slides"]):
            self.assertEqual(item["skipped"], ["import"] if i < 2 else [])
            self.assertEqual(set(item["timings"]), {"import", "ome"})
            if i < 2:
                self.assertEqual(
                    item["timings"]["import"], partial["slides"][i]["timings"]["import"]
                )
            np.testing.assert_array_equal(tf.imread(item["ome"]), self.planes)
        # Reconfigure the scheduler without changing checkpoint identities.
        verified = batch.run(None, self.output, log=quiet, schedule={"max_parallel": 1})
        self.assertEqual(verified["schedule"]["slots"], 1)
        self.assertTrue(all(s["skipped"] == s["steps"] for s in verified["slides"]))

    def test_worker_error_and_restart(self):
        other = self.folder / "missing.ome.tif"
        self.slides[0]["path"] = str(other)
        r = batch.run(self.manifest, self.output, log=quiet, schedule=self.schedule)
        self.assertEqual(
            [s["status"] for s in r["slides"]], ["failed", "complete", "complete"]
        )
        self.assertEqual(r["slides"][0]["current"], "import")
        self.assertTrue(r["slides"][0]["error"])
        other.write_bytes(self.image.read_bytes())
        r = batch.run(None, self.output, log=quiet, schedule={"max_parallel": 1})
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["slides"][0]["skipped"], [])
        self.assertEqual(r["slides"][1]["skipped"], ["import", "ome"])

    def test_resume_batch_manager_preview(self):
        with patch.object(batch, "VERSION", "1.9.0-dev"):
            initial = batch.run(self.manifest, self.output, log=quiet, pause_after=1)
        self.assertEqual(initial["status"], "paused")
        resumed = batch.run(None, self.output, log=quiet)
        self.assertEqual(resumed["status"], "complete")
        self.assertEqual(resumed["slides"][0]["skipped"], ["import"])

    def test_resume_gpu_beta_queue(self):
        with patch.object(batch, "VERSION", "2.0.0-beta.1"):
            initial = batch.run(self.manifest, self.output, log=quiet, pause_after=1)
        self.assertEqual(initial["status"], "paused")
        resumed = batch.run(None, self.output, log=quiet)
        self.assertEqual(resumed["status"], "complete")
        self.assertEqual(resumed["slides"][0]["skipped"], ["import"])

    def test_exact_pause_and_legacy_version(self):
        with patch.object(batch, "VERSION", "1.8.0"):
            r = batch.run(
                self.manifest,
                self.output,
                log=quiet,
                schedule=self.schedule,
                pause_after=1,
            )
            self.assertEqual(r["status"], "paused")
            self.assertEqual(sum(len(s["done"]) for s in r["slides"]), 1)
        state_path = self.output / "batch.json"
        state = json.loads(state_path.read_text())
        # Simulate the older metadata schema, where timings were not recorded.
        state.pop("schedule")
        for item in state["slides"]:
            item.pop("timings", None)
        state_path.write_text(json.dumps(state))
        r = batch.run(None, self.output, log=quiet)
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["slides"][0]["skipped"], ["import"])
        self.assertNotIn("import", r["slides"][0]["timings"])

    def test_cuda_exclusivity_and_cpu_overlap(self):
        # Simulate resource admission only, without requesting a real GPU.
        for slide in self.slides[:2]:
            slide["options"] = {"device": "cuda"}
        ready = threading.Barrier(2, timeout=10)
        started = []
        active = set()
        seen = []
        lock = threading.Lock()

        def simulate(coordinator, slide, item):
            with lock:
                active.add(slide["id"])
                started.append(slide["id"])
                initial = len(started) <= 2
                seen.append(active.copy())
            if initial:
                ready.wait()
            with lock:
                active.remove(slide["id"])
                item["status"] = "complete"

        with patch.object(batch._Coordinator, "process", simulate):
            r = batch.run(self.manifest, self.output, log=quiet, schedule=self.schedule)
        self.assertEqual(r["status"], "complete")
        self.assertIn({"SlideA", "SlideC"}, seen)
        self.assertTrue(all(not {"SlideA", "SlideB"}.issubset(group) for group in seen))


if __name__ == "__main__":
    unittest.main()
