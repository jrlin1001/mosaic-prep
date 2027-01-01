"""Deterministic tests of virtual background subtraction and snapshot integrity."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tifffile as tf

import adaptive
import background as bg
import test_adaptive
from segment import sha
from source import discover, save
from stitched import import_stitched
from test_orion import write_stack
from test_registration_qc import quiet, write_project
from virtual import VirtualImage
from workflow import analyze, current


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Alternate over-subtraction with known positive signal. Adjacent pixels
        # distinguish clipping on the native grid from subtracting after reduction.
        y, x = np.indices((128, 2240), dtype=np.uint16)
        self.blank = 50 + y
        self.signal = np.where(x % 2, x + 5000, 0).astype(np.uint16)
        self.target = np.where(x % 2, self.signal + 3 * self.blank + 10, 5).astype(
            np.uint16
        )
        self.names = ["DNA", "AF", "Signal"]
        self.data = np.stack([x + y, self.blank, self.target])
        self.image = write_stack(self.root / "base.ome.tif", self.data, self.names)
        self.mask = np.zeros_like(x)
        self.mask[30:60, 30:60] = 1
        self.mask[10:30, 2057:2158] = 2
        path = self.root / "labels.tif"
        tf.imwrite(path, self.mask)
        self.base = import_stitched(
            self.image, self.root / "base", anchor=0, mask=path, log=quiet
        )
        self.rule = {
            "target": 2,
            "blank": 1,
            "offset": 10,
            "scale": 2,
            "exposure": 15,
            "blank_exposure": 10,
        }

    def test_preview_native_subtraction_and_reset(self):
        info = bg.preview(self.base, self.rule, 1800, 0, 440, 128)
        self.assertTrue(info["before"].startswith("data:image/png;base64,"))
        self.assertNotEqual(info["before"], info["after"])
        self.assertEqual(info["effective_scale"], 3.0)
        self.assertEqual(info["below_zero_fraction"], 0.5)
        self.assertEqual(info["missing_blank_fraction"], 0.0)
        self.assertAlmostEqual(info["mean_after"], self.signal[:, 1800:].mean())
        before = sha(self.base.folder / "project.json")
        v = bg.apply(self.base, self.root / "corrected", [self.rule])
        self.assertIsNone(current(v))
        self.assertEqual(sha(self.base.folder / "project.json"), before)
        self.assertEqual(v.meta["background_edits"][-1]["parent_sha256"], before)
        np.testing.assert_array_equal(v.read(2), self.signal)
        np.testing.assert_array_equal(
            v.read(2, 1800, 0, 440, 128), self.signal[:, 1800:]
        )
        np.testing.assert_array_equal(
            v.read(2, scale=4), np.rint(self.signal.reshape(32, 4, 560, 4).mean((1, 3)))
        )
        np.testing.assert_array_equal(v.read(2, corrected=False), self.target)
        np.testing.assert_array_equal(v.read(2, background=False), self.target)
        np.testing.assert_array_equal(self.base.read(2), self.target)
        np.testing.assert_array_equal(v.read(1), self.blank)
        cleared = bg.apply(v, self.root / "reset", [])
        np.testing.assert_array_equal(cleared.read(2), self.target)
        self.assertFalse(cleared.background)

    def test_fixed_mask_refresh_and_tamper_detection(self):
        analyze(
            self.base, {"mode": "quant", "measurement": {"detail": False}}, log=quiet
        )
        old = test_adaptive.table(self.base)
        v = bg.apply(
            self.base, self.root / "corrected", [self.rule], reuse=True, log=quiet
        )
        table = test_adaptive.table(v)
        np.testing.assert_array_equal(
            table.drop(columns=["Signal"]), old.drop(columns=["Signal"])
        )
        np.testing.assert_allclose(
            table.Signal, [self.signal[self.mask == i].mean() for i in (1, 2)]
        )
        self.assertEqual(
            sha(current(v) / "labels.tif"), sha(current(self.base) / "labels.tif")
        )
        self.assertEqual(
            test_adaptive.read_json(current(v) / "measurements.json")[
                "measured_indices"
            ],
            [2],
        )
        (current(self.base) / "cells.csv").write_text("invalid", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "table changed"):
            bg.apply(
                self.base, self.root / "invalid", [self.rule], reuse=True, log=quiet
            )
        self.assertFalse((self.root / "invalid").exists())
        self.assertFalse(list(self.root.glob(".invalid-building-*")))

    def test_reject_dependent_mask_and_bad_rules(self):
        file = current(self.base) / "segmentation.json"
        saved = test_adaptive.read_json(file)
        saved.update(model="cyto3", channels=["Signal", "DNA"])
        save(file, saved)
        with self.assertRaisesRegex(ValueError, "repeat segmentation"):
            bg.apply(self.base, self.root / "invalid", [self.rule], reuse=True)
        self.assertFalse((self.root / "invalid").exists())
        for invalid in (
            {"target": 0, "offset": 5},
            {"target": True, "offset": 2},
            {"target": 1, "offset": -1},
            {"target": 1, "offset": float("nan")},
            {"target": 2, "blank": 2},
            {"target": 2, "blank": 4},
            {"target": 2, "offset": 0},
            {"target": 2, "blank": 1, "blank_exposure": 0},
            {"target": 2, "blank": 1, "exposur": 5},
        ):
            with self.subTest(rule=invalid), self.assertRaises(ValueError):
                bg.normalize(self.base, [invalid])
        for more in (self.rule, {"target": 1, "offset": 10}):
            with self.assertRaises(ValueError):
                bg.normalize(self.base, [self.rule, more])
        with self.assertRaises(FileExistsError):
            bg.apply(self.base, self.base.folder, [self.rule])

    def test_raw_fields_after_flat_field_correction(self):
        src = self.root / "source"
        src.mkdir()
        for i, piece in enumerate(np.split(self.data, 2, axis=2)):
            write_stack(src / f"r01_c0{i + 1}.ome.tif", piece, self.names)
        raw = write_project(self.root / "raw", discover(src), [[0, 0], [0, 1120]])
        raw.meta["settings"]["correction"] = "fit"
        profiles = {}
        for i in range(3):
            path = raw.folder / f"flat_01_0{i + 1}.tif"
            tf.imwrite(path, np.full((128, 1120), 2, dtype=np.float32))
            profiles[path.name] = [path.stat().st_size, path.stat().st_mtime_ns]
        raw.meta["fitted_profiles"] = profiles
        save(raw.folder / "project.json", raw.meta)
        v = bg.apply(
            VirtualImage(raw.folder),
            self.root / "corrected",
            [{"target": 2, "offset": 10}],
        )
        expected = np.rint(self.target / 2)
        np.testing.assert_array_equal(v.read(2, corrected=False), self.target)
        np.testing.assert_array_equal(v.read(2, background=False), expected)
        np.testing.assert_array_equal(v.read(2), np.maximum(0, expected - 10))
        for name in profiles:
            self.assertEqual(sha(raw.folder / name), sha(v.folder / name))

        # Dark fields are optional in existing projects and are applied before
        # division by the flat, unlike a marker-specific constant baseline.
        raw.meta["settings"]["fit_dark"] = True
        for i in range(3):
            path = raw.folder / f"flat_01_0{i + 1}_dark.tif"
            tf.imwrite(path, np.full((128, 1120), 20, dtype=np.float32))
            profiles[path.name] = [path.stat().st_size, path.stat().st_mtime_ns]
        save(raw.folder / "project.json", raw.meta)
        child = bg.apply(
            VirtualImage(raw.folder), self.root / "dark", [{"target": 2, "offset": 10}]
        )
        expected = np.rint(np.maximum(0, self.target.astype(float) - 20) / 2)
        np.testing.assert_array_equal(child.read(2, corrected=False), self.target)
        np.testing.assert_array_equal(child.read(2, background=False), expected)
        np.testing.assert_array_equal(child.read(2), np.maximum(0, expected - 10))
        (child.folder / path.name).write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "profile changed"):
            child.verify()

    def test_joint_fit_is_opt_in(self):
        from unittest.mock import patch

        from basicpy import BaSiC
        from project import DEFAULT, build
        from stitch import fit_profile

        self.assertFalse(DEFAULT["fit_dark"])
        src = self.root / "tiles"
        src.mkdir()
        for i, piece in enumerate(np.split(self.data, 4, axis=2)):
            write_stack(src / f"r01_c0{i + 1}.ome.tif", piece, self.names)
        with self.assertRaisesRegex(ValueError, "requires BaSiCPy"):
            build(
                src,
                self.root / "invalid",
                {"correction": "none", "fit_dark": True},
                log=quiet,
            )
        group = discover(src)[0]
        modes = []

        def fake_fit(model, images):
            modes.append(model.get_darkfield)
            model.flatfield = np.ones(images.shape[1:], dtype=np.float32)
            model.darkfield = np.full(images.shape[1:], 12, dtype=np.float32)
            model._converge_flag = True

        dark = self.root / "flat_01_01_dark.tif"
        with patch.object(BaSiC, "fit", fake_fit):
            fit_profile(group, 0, 4, "cpu")
            self.assertFalse(dark.exists())
            fit_profile(group, 0, 4, "cpu", dark_path=dark)
        self.assertEqual(modes, [False, True])
        np.testing.assert_array_equal(tf.imread(dark), np.full(group["size"], 12))

    def test_adaptive_append_and_cross_cycle_blank(self):
        case = test_adaptive.AdaptiveCycles()
        case.setUp()
        self.addCleanup(case.doCleanups)
        pair = case.add()
        with self.assertRaisesRegex(ValueError, "anchor"):
            bg.normalize(pair, [{"target": 2, "offset": 1}])
        rule = {"target": 1, "blank": 3, "scale": 0.5}
        info = bg.preview(pair, rule, 0, 0, 128, 128)
        self.assertEqual(info["missing_blank_fraction"], 0.5)
        revised = bg.apply(pair, self.root / "revised", [rule], reuse=True, log=quiet)
        self.assertEqual(bg.affected(revised, [2, 3]), [1, 2, 3])
        self.assertTrue(json.dumps(bg.dependencies(revised, [1]), allow_nan=False))
        expected = np.rint(
            np.maximum(pair.read(1).astype(float) - 0.5 * pair.read(3), 0)
        )
        np.testing.assert_array_equal(revised.read(1), expected)
        self.assertEqual(adaptive.latest(revised)["measured_channels"], 1)
        actual = test_adaptive.table(revised)[pair.names[1]]
        np.testing.assert_allclose(
            actual, [expected[case.labels == i].mean() for i in range(1, 5)]
        )
        more = case.more(revised)
        np.testing.assert_array_equal(more.read(1), expected)
        np.testing.assert_array_equal(test_adaptive.table(more)[pair.names[1]], actual)

        # Moving the blank changes a marker from another acquisition. Its mask
        # stays fixed and only the dependent and moved channels are remeasured.
        warped = adaptive.correct(
            revised,
            self.root / "warped",
            0,
            2,
            reuse=True,
            points=[{"x": 180, "y": 160, "dx": 6, "dy": 0}],
            radius=100,
            log=quiet,
        )
        self.assertEqual(warped.read(3)[160, 180], pair.read(3)[160, 174])
        measured = test_adaptive.read_json(current(warped) / "measurements.json")
        self.assertEqual(measured["measured_indices"], [1, 2, 3])
        corrected = np.rint(
            np.maximum(pair.read(1).astype(float) - 0.5 * warped.read(3), 0)
        )
        np.testing.assert_array_equal(warped.read(1), corrected)
        self.assertNotEqual(expected[160, 180], corrected[160, 180])
        np.testing.assert_allclose(
            test_adaptive.table(warped)[pair.names[1]],
            [corrected[case.labels == i].mean() for i in range(1, 5)],
        )


if __name__ == "__main__":
    unittest.main()
