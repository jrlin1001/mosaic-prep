"""File-backed checks for seam revisions, integrated QC, and multiscale export."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tifffile as tf
import zarr

import batch
import batch_manager
import general_qc
import seams
from source import discover
from stitched import export_ome, import_stitched
from test_classical import Image
from test_registration_qc import write_project
from workflow import analyze, current


def quiet(*args):
    pass


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def raw(self, shift=4, blank=False, cycles=1, gain=1):
        root = self.root / "raw_input"
        a = np.random.default_rng(15).integers(0, 4000, (256, 456), dtype=np.uint16)
        if blank:
            a.fill(0)
        for n in range(cycles):
            folder = root / f"cycle{n + 1:02d}"
            folder.mkdir(parents=True)
            for i, x in enumerate((0, 200), 1):
                tf.imwrite(
                    folder / f"r01_c{i:02d}.ome.tif",
                    a[:, x : x + 256] * (gain if i == 2 else 1),
                    metadata={"axes": "YX"},
                )
        return write_project(
            self.root / "slide", discover(root), [[0, 0], [0, 200 + shift]]
        ), a

    def stitched(self, a):
        src = self.root / "sample.ome.tif"
        axes = "YX" if a.ndim == 2 else "CYX"
        names = ["DNA", "CD45", "<b>CD8</b>"][: 1 if a.ndim == 2 else len(a)]
        tf.imwrite(
            src,
            a,
            photometric="minisblack",
            tile=(128, 128),
            metadata={"axes": axes, "PhysicalSizeX": 0.65, "PhysicalSizeY": 0.65},
        )
        return import_stitched(src, self.root / "image", anchor=0, names=names)

    def test_reversible_correction_and_qc(self):
        v, data = self.raw(cycles=2)
        original = (v.folder / "project.json").read_bytes()
        result = general_qc.scan(v, self.root / "qc", log=quiet)
        self.assertEqual(result["proposed"], 2)
        self.assertEqual(
            json.loads((self.root / "qc/summary.json").read_bytes())["anchor"], 0
        )
        self.assertIn("seam locations", Path(result["path"]).read_text(encoding="utf8"))
        with (self.root / "qc/seams.csv").open() as f:
            self.assertEqual([int(x["dx"]) for x in csv.DictReader(f)], [-4, -4])
        w = seams.revise(v, self.root / "revised", log=quiet)
        for c in range(2):
            np.testing.assert_array_equal(w.read(c)[:, :456], data)
            self.assertEqual(w.positions[c][1, 1], 200)
        self.assertIsNone(current(w))
        self.assertEqual(original, (v.folder / "project.json").read_bytes())
        self.assertEqual(v.positions[0][1, 1], 204)
        self.assertTrue((w.folder / "seams.json").is_file())
        with self.assertRaisesRegex(ValueError, "No safe"):
            seams.revise(w, self.root / "again", log=quiet)
        self.assertFalse((self.root / "again").exists())

    def test_no_guess_on_blank_or_missing_overlap(self):
        v, _ = self.raw(blank=True)
        self.assertEqual(seams.inspect(v, quiet)[0]["rows"][0]["status"], "review")
        with self.assertRaises(ValueError):
            seams.revise(v, self.root / "bad", log=quiet)
        self.assertFalse((self.root / "bad").exists())
        v.positions[0][1, 1] = 256
        self.assertIn("gap", seams.inspect(v, quiet)[0]["rows"][0]["reason"])

    def test_only_consistent_axis_moves(self):
        rows = [(3.9, -1.2, 0.35, 0.96), (4.1, 0.3, 0.25, 0.98), (4.1, -0.4, 0.4, 0.99)]
        self.assertEqual(seams._axis_consensus(rows), (4, 0))
        self.assertEqual(
            seams._axis_consensus([(y, x, c, p) for x, y, c, p in rows]), (0, 4)
        )
        self.assertIsNone(seams._axis_consensus(rows[:2]))
        self.assertIsNone(seams._axis_consensus(rows[:2] + [(2.0, 0.2, 0.4, 0.96)]))
        self.assertIsNone(seams._axis_consensus(rows[:2] + [(4.0, 2.0, 0.4, 0.96)]))
        self.assertIsNone(seams._axis_consensus(rows[:2] + [(4.0, 0.2, 0.4, 0.8)]))

    def test_intensity_step_is_review_only(self):
        v, _ = self.raw(shift=0, gain=2)
        scan = seams.inspect(v, quiet)[0]
        self.assertIn("intensity step", scan["rows"][0]["reason"])
        self.assertEqual(scan["edits"], [])

    def test_reject_worse_cycle_registration(self):
        v, _ = self.raw(cycles=2)
        checks = [dict(rows=[dict(reliable=True, shift=x)]) for x in (0.3, 2.8)]
        with patch("seams.qc._measure", side_effect=checks):
            with self.assertRaisesRegex(ValueError, "registration deteriorated"):
                seams.revise(v, self.root / "bad", quiet)
        self.assertFalse((self.root / "bad").exists())

    def test_conflicting_loops_and_bounds(self):
        rows = [
            dict(first=i, second=j, status="shift", dx=d, dy=0)
            for i, j, d in [(1, 2, 3), (2, 3, 1), (1, 3, 2)]
        ]
        pos = np.array([[0, 0], [0, 32], [0, 64]])
        self.assertEqual(seams._solve(rows, pos, [64, 64], [64, 200]), [])
        self.assertEqual(seams._solve(rows[:1], pos, [64, 64], [64, 96]), [])

    def test_no_partial_revision(self):
        v, _ = self.raw()
        with patch("seams._confirm", side_effect=ValueError("check")):
            with self.assertRaisesRegex(ValueError, "check"):
                seams.revise(v, self.root / "bad", quiet)
        self.assertFalse((self.root / "bad").exists())
        self.assertFalse(list(self.root.glob(".seams-*")))

    def test_general_qc_and_tampered_table(self):
        a = Image().image
        v = self.stitched(np.stack([a, a, a]))
        analyze(
            v,
            dict(
                segmentation=dict(
                    model="watershed", mask_compression="compact", tile=256
                )
            ),
            quiet,
        )
        general_qc.scan(v, self.root / "qc", grid=2, log=quiet)
        info = json.loads((self.root / "qc/summary.json").read_bytes())
        self.assertEqual(info["cells"]["table"]["rows"], info["cells"]["count"])
        self.assertEqual(info["cells"]["table"]["missing"], 0)
        self.assertEqual(info["pair_count"], 0)
        html = (self.root / "qc/index.html").read_text(encoding="utf8")
        self.assertIn("Slide quality report", html)
        self.assertNotIn("<b>CD8</b>", html)
        self.assertIn("&lt;b&gt;CD8", html)
        (current(v) / "cells.csv").write_bytes(b"damaged")
        general_qc.scan(v, self.root / "bad", grid=2, log=quiet)
        info = json.loads((self.root / "bad/summary.json").read_bytes())
        self.assertIn("checksum", info["cells"]["error"])
        self.assertTrue(info["review"])

    def test_multiscale_pixels_and_axes(self):
        a = np.random.default_rng(49).integers(
            0, 65536, size=(3, 599, 2053), dtype=np.uint16
        )
        v = self.stitched(a)
        with patch.object(v, "read", wraps=v.read) as read:
            t = export_ome(
                v,
                self.root / "p.ome.tif",
                quiet,
                format="pyramid",
                compression="compact",
            )
            self.assertEqual(read.call_count, 3 * 2 * 2)
        z = export_ome(v, self.root / "p.ome.zarr", quiet, format="zarr")
        g = zarr.open_consolidated(str(z), mode="r")
        self.assertEqual(g.attrs["omero"]["channels"][1]["label"], "CD45")
        meta = g.attrs["multiscales"][0]
        self.assertEqual([x["name"] for x in meta["axes"]], list("cyx"))
        with tf.TiffFile(t) as f:
            levels = f.series[0].levels
            self.assertEqual(len(levels), 4)
            self.assertEqual(len(f.pages[0].subifds), len(levels) - 1)
            self.assertIn('Name="CD45"', f.ome_metadata)
            for n, (level, dataset) in enumerate(
                zip(levels, meta["datasets"], strict=True)
            ):
                self.assertEqual(
                    dataset["coordinateTransformations"][0]["scale"],
                    [1, 0.65 * 2**n, 0.65 * 2**n],
                )
                np.testing.assert_array_equal(level.asarray(), a)
                np.testing.assert_array_equal(g[str(n)][:], a)
                if n:
                    self.assertTrue(level.pages[0].is_reduced)
                b = np.pad(
                    a, ((0, 0), (0, a.shape[1] % 2), (0, a.shape[2] % 2)), mode="edge"
                ).astype("float64")
                a = np.rint(
                    sum(b[:, i::2, j::2] for i in (0, 1) for j in (0, 1)) / 4
                ).astype("uint16")

    def test_failed_outputs_clean_up_and_no_overwrite(self):
        v = self.stitched(np.arange(301 * 553, dtype=np.uint16).reshape(301, 553))
        for fmt, suffix in [("pyramid", "tif"), ("zarr", "zarr")]:
            target = self.root / f"test.ome.{suffix}"
            with patch.object(v, "read", side_effect=OSError("broken")):
                with self.assertRaises(OSError):
                    export_ome(v, target, quiet, format=fmt)
            self.assertFalse(target.exists())
            self.assertFalse(list(self.root.glob(".prep-export-*")))
            target.mkdir()
            with self.assertRaises(FileExistsError):
                export_ome(v, target, quiet, format=fmt)
        with self.assertRaises(ValueError):
            export_ome(
                v, self.root / "bad.ome.zarr", quiet, format="zarr", compression="lzw"
            )

    def test_queue_general_qc_and_zarr_replay(self):
        a = np.random.default_rng(6).integers(0, 255, (271, 637), dtype=np.uint8)
        self.stitched(a)
        m = batch_manager.configure(
            [
                dict(
                    id="A",
                    kind="stitched",
                    path=str(self.root / "sample.ome.tif"),
                    options={"anchor": 0},
                )
            ],
            dict(ome=True, ome_format="zarr", story=0, general_qc=True, grid=2),
        )
        out = self.root / "queue"
        run = batch.run(m, out, log=quiet)
        self.assertEqual(run["status"], "complete", run)
        row = run["slides"][0]
        np.testing.assert_array_equal(zarr.open_group(row["ome"], mode="r")["0"][0], a)
        self.assertIn(
            "Slide quality report", Path(row["image_qc"]).read_text(encoding="utf8")
        )
        self.assertEqual(
            batch.run(None, out, log=quiet)["slides"][0]["skipped"], row["done"]
        )
        with self.assertRaises(ValueError):
            batch_manager.recipe(
                dict(ome=True, ome_format="zarr", ome_compression="lzw")
            )


if __name__ == "__main__":
    unittest.main()
