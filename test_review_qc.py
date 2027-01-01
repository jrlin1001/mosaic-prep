"""QC-aware Mosaic Data export and safe gate write-back on a synthetic slide."""

import unittest

import pandas as pd
import tifffile as tf

import adaptive
import background
import review
import test_adaptive
from segment import sha
from source import save
from stitched import import_cells
from test_adaptive import read_json, table
from test_tissue_loss import quiet
from workflow import current


class ReviewQC(unittest.TestCase):
    def setUp(self):
        self.slide = test_adaptive.AdaptiveCycles()
        self.addCleanup(self.slide.doCleanups)
        self.slide.setUp()

    def test_auto_copies_qc_and_missing_calls_stay_missing(self):
        v = self.slide.add()
        master = current(v) / "cells.csv"
        qc = v.folder / "adaptive" / "cells_review.csv"
        folder = review.prepare(v, log=quiet)
        source = read_json(folder / "source.json")
        dest = folder / "cells.csv"
        self.assertEqual(source["table_mode"], "qc")
        self.assertEqual(source["status_columns"], ["QC_cycle_002"])
        self.assertEqual(source["blanked_values"], 4)
        self.assertEqual(source["valid_counts"], dict(zip(v.names, [4, 4, 2, 2])))
        self.assertEqual(source["table_sha256"], sha(qc))
        self.assertEqual(sha(dest), sha(qc))
        self.assertFalse(dest.samefile(qc))
        self.assertFalse(dest.samefile(master))
        with review.server(folder) as server:
            session = server.session
            data = {
                "revision": session.settings["csvRevision"],
                "columns": {"Marker_2p": [0, 1, 0, 0]},
                "idColumn": "CellID",
                "ids": [1, 2, 3, 4],
            }
            with self.assertRaisesRegex(ValueError, "blank gate calls"):
                session.post("writeback", data)
            data["columns"]["Marker_2p"] = [None, 1, None, 0]
            session.post("writeback", data)
        frame = pd.read_csv(dest, float_precision="round_trip")
        self.assertEqual(
            frame["QC_cycle_002"].tolist(),
            ["candidate", "retained", "uncovered", "uncertain"],
        )
        self.assertEqual(frame["Marker_2p"].dropna().tolist(), [1, 0])
        self.assertTrue(frame["Marker_2p"].isna().equals(frame["Marker_2"].isna()))
        self.assertEqual(frame.loc[3, "Marker_2"], table(v).loc[3, "Marker_2"])
        self.assertEqual(sha(master), source["measured_sha256"])
        self.assertEqual(sha(qc), source["table_sha256"])
        with review.server(review.latest(v)) as resumed:
            self.assertEqual(resumed.session.files["table"], dest)
        (folder / "labels.tif").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "mask changed"):
            review.server(folder)

    def test_measured_default_and_explicit_override(self):
        for v, mode in [(self.slide.base, "auto"), (self.slide.add(), "measured")]:
            folder = review.prepare(v, table_mode=mode, log=quiet)
            source = read_json(folder / "source.json")
            self.assertEqual(source["table_mode"], "measured")
            self.assertEqual(source["blanked_values"], 0)
            self.assertEqual(source["status_columns"], [])
            self.assertEqual(source["valid_counts"], dict.fromkeys(v.names, 4))
            self.assertEqual(sha(current(v) / "cells.csv"), sha(folder / "cells.csv"))
            self.assertFalse((folder / "cells.csv").samefile(current(v) / "cells.csv"))
        for mode in ("qc", "invalid"):
            with self.assertRaises(ValueError):
                review.prepare(self.slide.base, table_mode=mode, log=quiet)

    def test_reanalysis_never_silently_discards_qc(self):
        v = self.slide.add()
        self.slide.quantify(v)
        for mode in ("auto", "qc"):
            with self.assertRaisesRegex(ValueError, "stale"):
                review.prepare(v, table_mode=mode, log=quiet)
        self.assertIsNone(review.latest(v))
        folder = review.prepare(v, table_mode="measured", log=quiet)
        self.assertEqual(read_json(folder / "source.json")["run"], current(v).name)

    def test_refresh_recomputes_flags_for_a_new_mask_in_an_independent_project(self):
        v = self.slide.add()
        old_report = sha(v.folder / "adaptive" / "summary.json")
        labels = self.slide.labels.copy()
        labels[self.slide.labels == 1] = 2
        labels[self.slide.labels == 2] = 1
        path = self.slide.root / "swapped.tif"
        tf.imwrite(path, labels)
        import_cells(v, path, None, "nuclei", quiet)
        self.slide.quantify(v)
        self.assertIsNone(adaptive.latest(v))
        new = adaptive.refresh(v, self.slide.root / "refreshed", log=quiet)
        for name in ("labels.tif", "cells.csv"):
            self.assertFalse((current(v) / name).samefile(current(new) / name))
            self.assertEqual(sha(current(v) / name), sha(current(new) / name))
        folder = review.prepare(new, log=quiet)
        frame = pd.read_csv(folder / "cells.csv")
        self.assertEqual(
            frame["QC_cycle_002"].tolist(),
            ["retained", "candidate", "uncovered", "uncertain"],
        )
        self.assertEqual(sha(v.folder / "adaptive" / "summary.json"), old_report)
        self.assertIsNone(adaptive.latest(v))

    def test_damage_to_sources_or_qc_files_aborts_transfer(self):
        v = self.slide.add()
        root = v.folder / "adaptive"
        for path in (
            root / "cells_review.csv",
            current(v) / "cells.csv",
            current(v) / "labels.tif",
            root / "cycle-002/tissue/cells.csv",
        ):
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            with self.subTest(file=path), self.assertRaises(ValueError):
                review.prepare(v, log=quiet)
            path.write_bytes(original)
        self.assertEqual(list(v.folder.glob("Review-*")), [])

    def test_legacy_reports_still_validate_ids_status_blanks_and_values(self):
        v = self.slide.add()
        root = v.folder / "adaptive"
        summary = read_json(root / "summary.json")
        summary.pop("review_sha256")
        summary.pop("measured_sha256")
        summary["version"] = "1.0.0"
        save(root / "summary.json", summary)
        folder = review.prepare(v, table_mode="qc", log=quiet)
        self.assertEqual(read_json(folder / "source.json")["blanked_values"], 4)
        path = root / "cells_review.csv"
        original = pd.read_csv(path, float_precision="round_trip")
        for column, value in [
            ("CellID", 2),
            ("QC_cycle_002", "retained"),
            ("Marker_2", 0),
            ("Marker_1", -1),
        ]:
            changed = original.copy()
            changed.loc[0, column] = value
            changed.to_csv(path, index=False)
            with (
                self.subTest(column=column),
                self.assertRaisesRegex(ValueError, "differs"),
            ):
                review.prepare(v, log=quiet)
        original.to_csv(path, index=False)
        summary["blanked_values"] = 3
        save(root / "summary.json", summary)
        with self.assertRaisesRegex(ValueError, "counts differ"):
            review.prepare(v, log=quiet)

    def test_lost_background_blank_propagates_to_cross_cycle_target(self):
        v = self.slide.add()
        new = background.apply(
            v,
            self.slide.root / "background",
            [{"target": 1, "blank": 3, "scale": 0.2}],
            reuse=True,
            log=quiet,
        )
        folder = review.prepare(new, log=quiet)
        source = read_json(folder / "source.json")
        self.assertEqual(source["blanked_values"], 6)
        self.assertEqual(source["valid_counts"], dict(zip(v.names, [4, 2, 2, 2])))
        self.assertTrue(table(new)["Marker_1"].notna().all())


if __name__ == "__main__":
    unittest.main()
