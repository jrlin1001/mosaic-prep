"""File-backed regression tests for alternate markers and partial acquisitions."""

import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile as tf

import adaptive
from segment import sha
from stitched import import_stitched
from test_adaptive import table
from test_orion import write_stack
from test_tissue_loss import nuclei, project, quiet
from workflow import analyze, append, current


class AdaptiveAppend(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dna = nuclei()
        self.marker = np.flip(self.dna, axis=0).copy()
        self.names = ["DNA", "Alternate"]
        self.lab = np.zeros_like(self.dna)
        self.lab[125:145, 191:211] = 1
        self.lab[15:30, 5:24] = 2
        # Only one narrow strip is outside the true ROI.
        self.lab[153:169, 138:160] = 3
        mask = self.root / "labels.tif"
        tf.imwrite(mask, self.lab)
        self.image = write_stack(
            self.root / "base.ome.tif",
            np.stack([self.dna, self.dna // 2]),
            ["DNA", "Protein"],
            pixel=0.65,
        )
        self.base = import_stitched(
            self.image,
            self.root / "base",
            anchor=0,
            mask=mask,
            kind="nuclei",
            log=quiet,
        )
        analyze(
            self.base, dict(mode="quant", measurement=dict(detail=False)), log=quiet
        )

    def previous(self):
        # The alternate marker exists only in acquisition 2, which itself
        # occupies a translated subregion of the fixed canvas.
        path = write_stack(
            self.root / "second.ome.tif",
            np.stack([self.dna, self.marker])[:, 20:, 25:],
            self.names,
            pixel=0.65,
        )
        return adaptive.extend(
            self.base,
            path,
            self.root / "second",
            stitched_input=True,
            offset_yx=[20, 25],
            log=quiet,
        )

    def grid(self, name, side, columns, marker):
        folder = self.root / name
        folder.mkdir()
        for i in range(columns):
            x = 140 + i * side * 3 // 4
            tile = marker[80 : 80 + side, x : x + side]
            write_stack(
                folder / f"r2_c{i + 5}.ome.tif",
                np.stack([tile // 2, tile]),
                ["Signal", "Repeat"],
                pixel=0.65,
            )
        return folder

    def check_review(self, old, v):
        self.assertEqual(v.meta["shape"], old.meta["shape"])
        self.assertEqual(v.settings["anchor"], 0)
        self.assertEqual(
            sha(current(v) / "labels.tif"), sha(current(old) / "labels.tif")
        )
        before, after = table(old), table(v)
        pd.testing.assert_frame_equal(before, after[before.columns], check_exact=True)
        report = adaptive.latest(v)
        self.assertEqual(report["canvas_shape_yx"], list(self.dna.shape))
        self.assertEqual(report["reused_channels"], 4)
        self.assertEqual(report["measured_channels"], 2)
        record = report["cycles"][-1]
        self.assertEqual(record["reference"], 3)
        self.assertEqual(record["moving"], 5)
        self.assertEqual(record["reference_marker"], old.names[3])
        self.assertEqual(record["reference_cycle"], 2)
        self.assertEqual(record["origin_yx"], [83, 137])
        self.assertEqual(record["coverage_mode"], "all_pixels")
        review = pd.read_csv(v.folder / "adaptive" / report["review_table"])
        self.assertEqual(
            review[record["status_column"]].tolist(),
            ["retained", "uncovered", "uncovered"],
        )
        self.assertTrue(review.loc[[1, 2], v.names[-2:]].isna().all().all())
        self.assertTrue(after.loc[[1, 2], v.names[-2:]].notna().all().all())
        self.assertIn(
            old.names[3],
            (v.folder / "adaptive" / "index.html").read_text(encoding="utf8"),
        )

    def test_alternate_reference_and_changing_raw_grid(self):
        parent = self.previous()
        v = adaptive.extend(
            parent,
            self.grid("raw", 128, 2, self.marker),
            self.root / "third",
            reference_channel=3,
            moving_anchor=1,
            origin_yx=[83, 137],
            overlap=25,
            log=quiet,
        )
        np.testing.assert_allclose(v.positions[-1], [[80, 140], [80, 236]], atol=0.06)
        self.check_review(parent, v)
        # Use larger fields in a subsequent round to exercise feathering and
        # cache sizing independently of the older grid.
        more = adaptive.extend(
            v,
            self.grid("more", 160, 3, self.marker),
            self.root / "fourth",
            reference_channel=3,
            moving_anchor=1,
            origin_yx=[79, 138],
            overlap=25,
            log=quiet,
        )
        np.testing.assert_allclose(
            more.positions[-1], [[80, 140], [80, 260], [80, 380]], atol=0.06
        )
        for c in range(len(v.names)):
            np.testing.assert_array_equal(v.read(c), more.read(c))
        self.assertEqual(adaptive.latest(more)["cycles"][-2]["reference"], 3)
        self.assertGreater(
            np.corrcoef(
                more.read(7, 150, 90, 375, 140).ravel(),
                self.marker[90:230, 150:525].ravel(),
            )[0, 1],
            0.99,
        )

    @unittest.skipUnless(
        find_spec("torch"), "Stitched automatic translation uses PyTorch"
    )
    def test_stitched_seed_is_refined_in_original_canvas(self):
        parent = self.previous()
        path = write_stack(
            self.root / "crop.ome.tif",
            np.stack([self.marker // 2, self.marker])[:, 80:290, 140:396],
            ["Signal", "Repeat"],
            pixel=0.65,
        )
        v = adaptive.extend(
            parent,
            path,
            self.root / "third",
            stitched_input=True,
            reference_channel=3,
            moving_anchor=1,
            origin_yx=[83, 137],
            log=quiet,
        )
        np.testing.assert_allclose(v.positions[-1], [[80, 140]], atol=0.11)
        self.assertFalse(v.meta["alignment"][-1]["manual"])
        self.check_review(parent, v)
        row = pd.read_csv(
            v.folder / "adaptive" / "cycle-003" / "registration.csv"
        ).iloc[0]
        self.assertEqual((row.x, row.y, row.w, row.h), (140, 80, 256, 210))

    @unittest.skipUnless(
        find_spec("torch"), "Stitched automatic translation uses PyTorch"
    )
    def test_unseeded_stitched_alignment_uses_registered_reference(self):
        parent = self.previous()
        path = write_stack(
            self.root / "unseeded.ome.tif",
            np.stack([self.marker, self.marker // 2])[:, 45:, 60:],
            ["Repeat", "Payload"],
            pixel=0.65,
        )
        v = adaptive.extend(
            parent,
            path,
            self.root / "third",
            stitched_input=True,
            reference_channel=3,
            moving_anchor=0,
            log=quiet,
        )
        np.testing.assert_allclose(v.positions[-1], [[45, 60]], atol=0.11)
        self.assertIsNone(v.meta["alignment"][-1]["origin_yx"])
        self.assertEqual(adaptive.latest(v)["cycles"][-1]["reference"], 3)

    def test_raw_reference(self):
        parent = project(self.root / "raw-base", [self.dna], stitched=False)
        v = adaptive.extend(
            parent,
            self.grid("incoming", 128, 2, self.dna),
            self.root / "second",
            origin_yx=[80, 140],
            moving_anchor=1,
            overlap=25,
            log=quiet,
        )
        np.testing.assert_allclose(v.positions[-1], [[80, 140], [80, 236]], atol=0.06)
        np.testing.assert_array_equal(parent.read(0), v.read(0))
        self.assertEqual(adaptive.latest(v)["cycles"][0]["reference"], 0)

    def test_invalid_requests_do_not_publish(self):
        target = self.root / "bad"
        source = self.grid("grid", 128, 2, self.dna)
        for options in (
            {"reference_channel": True},
            {"reference_channel": 2},
            {"reference_channel": -1},
            {"origin_yx": [23]},
            {"origin_yx": [np.inf, 12]},
            {"origin_yx": [500, 0]},
            {"origin_yx": [0, 0], "offset_yx": [0, 0], "stitched_input": True},
        ):
            with (
                self.subTest(options=options),
                self.assertRaisesRegex(ValueError, "reference|origin"),
            ):
                append(self.base, source, target, log=quiet, **options)
            self.assertFalse(target.exists())
            self.assertFalse(list(self.root.glob(".bad-building-*")))
        self.base.verify()
