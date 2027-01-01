"""Small, offline queue tests with actual TIFFs, analysis snapshots and subprocesses."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
from unittest.mock import patch

import numpy as np
import tifffile as tf

import batch
from stitched import import_stitched
from virtual import VirtualImage
from workflow import current


def quiet(*args):
    pass


class TestBatch(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.output = self.base / "batch output"
        self.source = self.base / "starting image.ome.tif"
        self.mask = self.base / "labels.tif"
        self.image = np.random.default_rng(72).integers(
            1000, 30000, (2, 240, 288), dtype=np.uint16
        )
        self.write(self.source)
        labels = np.zeros((240, 288), np.uint32)
        labels[12:50, 20:45] = 1
        labels[145:211, 95:163] = 2
        tf.imwrite(self.mask, labels)
        self.slide = {"id": "Sample_A", "kind": "stitched", "path": str(self.source)}
        self.manifest = {"slides": [self.slide]}

    def write(self, path):
        tf.imwrite(
            path,
            self.image,
            ome=True,
            photometric="minisblack",
            tile=(64, 64),
            metadata={
                "axes": "CYX",
                "Channel": {"Name": ["CD45", "Hoechst"]},
                "PhysicalSizeX": 0.325,
                "PhysicalSizeY": 0.325,
            },
        )

    def run_queue(self, manifest=None, **kwargs):
        return batch.run(manifest, self.output, log=quiet, **kwargs)

    def test_resume_v16_preserves_checkpoint_identity(self):
        self.manifest["version"] = "1.6.0"
        self.slide.update(story=dict(title="Test", scale=1, channels=[1, 0]))
        with patch.object(batch, "VERSION", "1.6.0"):
            first = self.run_queue(self.manifest, pause_after=1)
        self.assertEqual(first["status"], "paused")
        result = self.run_queue()
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["slides"][0]["skipped"], ["import"])
        self.assertEqual(self.run_queue()["slides"][0]["skipped"], ["import", "story"])

    def test_qc_stages(self):
        self.slide.update(
            options=dict(anchor=1),
            background=dict(rules=[dict(target=0, offset=100)]),
            image_qc=dict(grid=2, size=96),
        )
        item = self.run_queue(self.manifest)["slides"][0]
        self.assertEqual(item["done"], ["import", "background", "image_qc"])
        self.assertTrue(Path(item["image_qc"]).is_file())
        v = VirtualImage(item["project"])
        np.testing.assert_array_equal(v.read(0), self.image[0] - 100)
        self.assertEqual(self.run_queue()["slides"][0]["skipped"], item["done"])

    def test_pause_resume_with_analysis_exports(self):
        self.slide.update(
            options=dict(mask=self.mask.name),
            analysis=dict(mode="quant", measurement=dict(detail=False)),
            story=dict(title="Sample A", scale=1, channels=[1, 0]),
            ome=True,
        )
        self.slide["path"] = self.source.name
        manifest = self.base / "slides.json"
        manifest.write_text(json.dumps(self.manifest))
        stopped = self.run_queue(manifest, pause_after=1)
        self.assertEqual(stopped["status"], "paused")
        self.assertEqual(batch.status(self.output), stopped)
        first = stopped["slides"][0]
        self.assertEqual(first["done"], ["import"])
        first_project = VirtualImage(first["project"])
        self.assertFalse((current(first_project) / "cells.csv").exists())
        with patch(
            "stitched.import_stitched", side_effect=AssertionError("Import repeated")
        ):
            second = self.run_queue(pause_after=1)
            self.assertEqual(second["status"], "paused")
            self.assertEqual(second["slides"][0]["skipped"], ["import"])
            result = self.run_queue(manifest)
            self.assertEqual(result["status"], "complete", result)
            item = result["slides"][0]
            self.assertEqual(item["skipped"], ["import", "quant"])
            self.assertEqual(item["steps"], ["import", "quant", "story", "ome"])
            self.assertEqual(item["done"], item["steps"])
            self.assertIn("Sample A", Path(item["story"]).read_text(encoding="utf8"))
            np.testing.assert_array_equal(tf.imread(item["ome"]), self.image)
            measured = VirtualImage(item["project"])
            self.assertTrue((current(measured) / "cells.csv").exists())
            self.assertFalse((current(first_project) / "cells.csv").exists())
        final = self.run_queue()
        self.assertEqual(final["slides"][0]["skipped"], item["steps"])

    def test_relative_raw_and_independent_project(self):
        v = import_stitched(self.source, self.base / "sample", mask=self.mask)
        (v.folder / "adaptive").mkdir()
        (v.folder / "adaptive" / "report.json").write_text("{}")
        self.manifest["slides"].append(
            dict(
                id="project",
                kind="project",
                path=str(v.folder / "project.json"),
                analysis=dict(mode="quant"),
            )
        )
        self.slide["kind"] = "raw"
        result = self.run_queue(self.manifest)
        self.assertEqual(result["status"], "complete", result)
        raw, project = result["slides"]
        self.assertEqual(raw["done"], ["assemble"])
        self.assertEqual(project["done"], ["open", "quant"])
        before = Path(project["project"]).parents[1] / "open" / "project"
        self.assertTrue((before / "adaptive" / "report.json").is_file())
        self.assertFalse((Path(project["project"]) / "adaptive").exists())
        self.assertFalse((current(v) / "cells.csv").exists())
        self.assertEqual(self.run_queue()["status"], "complete")

    def test_append_dispatch(self):
        extra = self.base / "extra.ome.tif"
        self.write(extra)
        self.slide["append"] = [
            dict(
                path=str(extra),
                stitched_input=True,
                offset_yx=[0, 0],
                names=["CD45b", "Hoechst2"],
            )
        ]
        self.slide["options"] = dict(mask=str(self.mask))
        self.slide["analysis"] = dict(mode="quant", measurement=dict(detail=False))
        batch_item = self.run_queue(self.manifest)["slides"][0]
        self.assertEqual(batch_item["status"], "complete", batch_item)
        self.assertEqual(batch_item["done"], ["import", "quant", "append-001"])
        out = VirtualImage(batch_item["project"])
        self.assertEqual(out.names, ["CD45", "Hoechst", "CD45b", "Hoechst2"])
        summary = json.loads((out.folder / "adaptive" / "summary.json").read_text())
        self.assertEqual(summary["reused_channels"], 2)
        self.assertEqual(summary["measured_channels"], 2)
        self.assertEqual(summary["cycles"][0]["moving"], 3)
        with patch("adaptive.extend", side_effect=AssertionError("Append repeated")):
            self.assertEqual(self.run_queue()["status"], "complete")
        (out.folder / "adaptive" / "review_fields.csv").write_text("changed")
        self.assertEqual(self.run_queue()["status"], "failed")

    def test_segment_pause_and_quant(self):
        self.slide["analysis"] = dict(mode="both", measurement=dict(detail=False))

        def fake(v, dest, **opts):
            self.assertEqual(opts["channel"], 1)
            dest.mkdir()
            shutil.copyfile(self.mask, dest / "labels.tif")
            batch._write(
                dest / "segmentation.json",
                dict(model="nuclei", count=2, mask_sha256=batch.sha(self.mask)),
            )

        with patch("workflow.segment", side_effect=fake):
            paused = self.run_queue(self.manifest, pause_after=2)
        self.assertEqual(paused["slides"][0]["done"], ["import", "segment"], paused)
        with patch("workflow.segment", side_effect=AssertionError("Segment repeated")):
            resumed = self.run_queue()
        self.assertEqual(resumed["status"], "complete", resumed)
        item = resumed["slides"][0]
        self.assertEqual(item["skipped"], ["import", "segment"])
        self.assertTrue(
            (current(VirtualImage(item["project"])) / "cells.csv").is_file()
        )

    def test_failed_slide_isolated_and_retried(self):
        missing = self.base / "future.ome.tif"
        self.manifest["slides"].insert(
            0, dict(id="future", kind="stitched", path=str(missing))
        )
        failed = self.run_queue(self.manifest)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(
            [r["status"] for r in failed["slides"]], ["failed", "complete"]
        )
        self.assertTrue(failed["slides"][0]["error"])
        self.write(missing)
        self.assertEqual(self.run_queue(retry=False)["status"], "failed")
        recovered = self.run_queue()
        self.assertEqual(recovered["status"], "complete")
        self.assertEqual(recovered["slides"][1]["skipped"], ["import"])

    def test_parameters_and_safety(self):
        self.run_queue(self.manifest)
        self.slide["story"] = True
        with self.assertRaisesRegex(ValueError, "manifest changed"):
            self.run_queue(self.manifest)
        for name in ("../s", "a/b", "batch.json", "nul", "com1.tif", "a.", "Sample_A"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                batch.run(
                    dict(slides=[self.slide, dict(self.slide, id=name)]),
                    self.base / "out",
                )
        with self.assertRaises(FileExistsError):
            batch.run(self.manifest, self.base)
        self.assertFalse((self.base / batch.LOCK).exists())
        with self.assertRaises(FileNotFoundError):
            batch.run(None, self.base / "empty")
        file = self.output / "batch.json"
        state = json.loads(file.read_text())
        state["manifest"]["slides"][0]["story"] = True
        file.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "settings"):
            self.run_queue()

    def test_changed_input_same_size_and_time(self):
        self.run_queue(self.manifest)
        before = self.source.stat()
        with tf.TiffFile(self.source) as f:
            pos = f.pages[0].dataoffsets[0] + 12
        with self.source.open("r+b") as f:
            f.seek(pos)
            b = f.read(1)
            f.seek(pos)
            f.write(bytes([b[0] ^ 1]))
        os.utime(self.source, ns=(before.st_atime_ns, before.st_mtime_ns))
        result = self.run_queue()
        self.assertEqual(result["status"], "failed")
        self.assertIn("inputs changed", result["slides"][0]["error"])

    def test_changed_or_missing_outputs(self):
        self.slide["story"] = True
        first = self.run_queue(self.manifest)["slides"][0]
        story = Path(first["story"])
        story.write_text("manual edit")
        again = self.run_queue()
        self.assertEqual(again["status"], "failed")
        self.assertIn("Checkpoint files changed", again["slides"][0]["error"])
        self.assertEqual(story.read_text(), "manual edit")
        shutil.rmtree(story.parent)
        self.assertIn("missing", self.run_queue()["slides"][0]["error"])

    def test_interactive_artifacts_do_not_invalidate_checkpoints(self):
        source = import_stitched(self.source, self.base / "sample")
        self.slide.update(kind="project", path=str(source.folder))
        (source.folder / "Registration-1.csv").write_text("original")
        initial = self.run_queue(self.manifest)["slides"][0]
        snapshot = Path(initial["project"])
        for folder in (source.folder, snapshot):
            (folder / "Registration-2.csv").write_text("scan")
            (folder / "Review-test").mkdir()
            (folder / "Review-test" / "session.json").write_text("{}")
            (folder / "Mosaic-test.html").write_text("story")
            (folder / "Combined-test.ome.tif").write_text("export")
        (snapshot.parent / "Revision-test").mkdir()
        (snapshot.parent / "Revision-test" / "project.json").write_text("{}")
        result = self.run_queue()
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["slides"][0]["skipped"], ["open"])
        (snapshot / "analysis.json").write_text("{}")
        self.assertEqual(self.run_queue()["status"], "failed")

    def test_stop_callback_and_recovery_after_stage_commit(self):
        self.slide["story"] = True
        paused = self.run_queue(self.manifest, stop=lambda: True)
        self.assertEqual(paused["status"], "paused")
        self.assertFalse(paused["slides"][0]["done"])
        original = batch._write

        def write(path, data):
            if path.name == "batch.json" and data["slides"][0]["done"]:
                raise KeyboardInterrupt()
            original(path, data)

        with (
            patch.object(batch, "_write", side_effect=write),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.run_queue()
        with patch(
            "stitched.import_stitched", side_effect=AssertionError("Import repeated")
        ):
            resumed = self.run_queue()
        self.assertEqual(resumed["status"], "complete", resumed)
        self.assertEqual(resumed["slides"][0]["skipped"], ["import"])

    def test_process_lock_and_crash_restart(self):
        self.slide["story"] = True
        self.run_queue(self.manifest, pause_after=1)
        code = f"""import os,sys
sys.path.insert(0,{str(Path(batch.__file__).parent)!r})
import batch
def stop_in_story(*args):
    os._exit(42)
batch._execute=stop_in_story
batch.run(None,{str(self.output)!r})
"""

        def invoke():
            return subprocess.run(
                [sys.executable, "-I", "-c", code], capture_output=True, timeout=45
            )

        with batch._locked(self.output):
            blocked = invoke()
            self.assertIn(b"Output in use", blocked.stderr)
        killed = invoke()
        self.assertEqual(killed.returncode, 42, killed.stderr)
        self.assertEqual(batch.status(self.output)["status"], "running")
        resumed = self.run_queue()
        self.assertEqual(resumed["status"], "complete", resumed)
        self.assertEqual(resumed["slides"][0]["skipped"], ["import"])


@skipUnless(
    os.environ.get("MOSAIC_BATCH_EXEMPLAR") and os.environ.get("ORION_SAMPLE"),
    "Set MOSAIC_BATCH_EXEMPLAR and ORION_SAMPLE to run the paired batch check.",
)
class PublicSlides(TestCase):
    def test_pause_real_images(self):
        manifest = {
            "slides": [
                dict(
                    id="Exemplar-002",
                    kind="project",
                    path=os.environ["MOSAIC_BATCH_EXEMPLAR"],
                    options=dict(device="cpu"),
                    story=dict(channels=[0, 36], scale=8),
                ),
                dict(
                    id="LSP19257",
                    kind="stitched",
                    path=os.environ["ORION_SAMPLE"],
                    story=dict(channels=[0, 16], scale=8),
                ),
            ]
        }
        with TemporaryDirectory() as temp:
            output = Path(temp) / "queue"
            paused = batch.run(manifest, output, pause_after=2)
            self.assertEqual(paused["status"], "paused", paused)
            first, second = paused["slides"]
            self.assertEqual(first["done"], ["open", "story"])
            self.assertEqual(second["done"], [])
            stamp = Path(first["story"]).stat().st_mtime_ns
            final = batch.run(None, output)
            self.assertEqual(final["status"], "complete", final)
            first, second = final["slides"]
            self.assertEqual(first["skipped"], ["open", "story"])
            self.assertEqual(Path(first["story"]).stat().st_mtime_ns, stamp)
            self.assertEqual(second["done"], ["import", "story"])
            for row, shape, count in [
                (first, (6225, 6192), 40),
                (second, (7670, 3885), 19),
            ]:
                v = VirtualImage(row["project"], device="cpu")
                self.assertEqual((v.h, v.w), shape)
                self.assertEqual(len(v.names), count)
                story = Path(row["story"])
                info = json.loads(story.with_suffix(".json").read_text())
                self.assertEqual(
                    (info["height"], info["width"]), tuple((n + 7) // 8 for n in shape)
                )
                self.assertEqual(story.stat().st_size, info["bytes"])
                print(
                    row["id"], info["width"], info["height"], info["bytes"], flush=True
                )


if __name__ == "__main__":
    main()
