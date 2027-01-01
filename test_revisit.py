"""Operator-selected revisit planning and verified annotation carry-forward."""

import csv
import os
import unittest
from pathlib import Path

import pandas as pd

import review
import revisit
import test_adaptive
from segment import sha
from test_adaptive import read_json
from test_tissue_loss import quiet
from workflow import current


class Revisit(unittest.TestCase):
    def setUp(self):
        self.slide = test_adaptive.AdaptiveCycles()
        self.addCleanup(self.slide.doCleanups)
        self.slide.setUp()
        self.root = self.slide.root
        self.base = self.slide.base

    def test_inventory_is_read_only_and_filters_used_acquisitions(self):
        root = self.root / "inbox"
        root.mkdir()
        os.link(self.base.groups[0]["files"][0], root / "known.ome.tif")
        (root / "cycle10.tif").write_bytes(b"unfinished")
        (root / "cycle10.tif.part").touch()
        (root / "cycle2.tif").write_bytes(b"data")
        (root / ".hidden.tif").touch()
        before = sha(self.base.folder / "project.json")
        rows = revisit.scan(self.base, root)
        self.assertEqual([r["name"] for r in rows], ["cycle2.tif", "cycle10.tif"])
        self.assertEqual([r["status"] for r in rows], ["check", "writing"])
        self.assertEqual(revisit.scan(self.base, root), rows)
        (root / "cycle2.tif").write_bytes(b"longer")
        self.assertNotEqual(
            rows[0]["signature"], revisit.scan(self.base, root)[0]["signature"]
        )
        self.assertEqual(sha(self.base.folder / "project.json"), before)
        raw = root / "raw"
        raw.mkdir()
        (raw / "cycle11.ome.tiff").touch()
        self.assertEqual(revisit.scan(self.base, root)[0]["kind"], "raw")
        self.assertEqual(revisit.scan(self.base, root)[0]["status"], "writing")
        with self.assertRaises(ValueError):
            revisit.scan(self.base, self.root / "missing")

    def test_inventory_grid_states(self):
        root = self.root / "grids"
        dirs = [root / f"cycle-{n}" for n in (1, 2, 3)]
        for d in dirs:
            d.mkdir(parents=True)
            (d / "r1_c1.tif").write_bytes(b"field")
        (dirs[1] / "r1_c2.tif").write_bytes(b"field")
        os.link(self.base.groups[0]["files"][0], dirs[2] / "r1_c2.tif")
        rows = revisit.scan(self.base, root)
        self.assertEqual([r["status"] for r in rows], ["incomplete", "check", "mixed"])
        self.assertEqual(revisit.scan(self.base, dirs[1]), [rows[1]])

    def test_suggestions_are_bounded_and_require_unchanged_qc(self):
        self.assertEqual(revisit.suggestions(self.base), [])
        v = self.slide.add()
        suggestions = revisit.suggestions(v)
        self.assertTrue(suggestions)
        self.assertLessEqual(len(suggestions), 30)
        self.assertEqual(
            suggestions, sorted(suggestions, key=lambda row: -row["priority"])
        )
        for item in suggestions:
            self.assertEqual(item["cycle"], 2)
            x, y, w, h = item["box"]
            self.assertGreaterEqual(min(x, y), 0)
            self.assertGreater(min(w, h), 0)
            self.assertLessEqual(x + w, v.w)
            self.assertLessEqual(y + h, v.h)
        path = v.folder / "adaptive" / "cycle-002" / "registration.csv"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "QC changed"):
            revisit.suggestions(v)

    def test_plan_exports_native_geometry_and_marker_names(self):
        v = self.slide.add()
        boxes = [[10, 20, 32, 40], [v.w - 8, v.h - 5, 8, 5]]
        result = revisit.plan(v, boxes, [" CD4 ", "CD4", "DNA_2"], 2)
        folder = Path(result["path"])
        config = read_json(folder / "plan.json")
        self.assertEqual(config["project_sha256"], sha(v.folder / "project.json"))
        self.assertEqual(config["shape_yx"], [v.h, v.w])
        self.assertEqual(config["markers"], ["DNA_2", "CD4"])
        self.assertEqual(config["boxes"], boxes)
        features = read_json(folder / "regions.geojson")["features"]
        self.assertEqual(
            features[0]["geometry"]["coordinates"][0],
            [[10, 20], [42, 20], [42, 60], [10, 60], [10, 20]],
        )
        self.assertEqual(features[1]["properties"]["xywh"], boxes[1])
        with (folder / "positions.csv").open(encoding="utf8", newline="") as file:
            row = next(csv.DictReader(file))
        self.assertAlmostEqual(float(row["center_x_um"]), 26 * 0.65)
        self.assertAlmostEqual(float(row["center_y_um"]), 40 * 0.65)
        with self.assertRaises(FileExistsError):
            revisit.plan(v, boxes, [], 2, destination=folder)
        for b, m, c in (
            ([], [], 0),
            ([[0, 0, 0, 4]], [], 0),
            ([[-1, 0, 2, 2]], [], 0),
            ([[0, 0, v.w + 1, 2]], [], 0),
            (boxes, [" "], 0),
            (boxes, [], True),
            (boxes, [], 4),
        ):
            with self.subTest(boxes=b, channel=c), self.assertRaises(ValueError):
                revisit.plan(v, b, m, c)

    def seed(self):
        v = self.slide.add()
        folder = review.prepare(v, log=quiet)
        with review.server(folder) as server:
            session = server.session
            session.post(
                "writeback",
                dict(
                    revision=session.settings["csvRevision"],
                    columns={"Marker_2p": [None, 1, None, 0]},
                    idColumn="CellID",
                    ids=[1, 2, 3, 4],
                ),
            )
        path = folder / "cells.csv"
        with path.open(encoding="utf-8-sig", newline="") as f:
            header, *rows = list(csv.reader(f))
        with path.open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header + ["Manual"])
            for row, tag in reversed(
                list(zip(rows, ["001", "NA", "", "B-cell"], strict=True))
            ):
                writer.writerow([*row, tag])
        return v, folder, self.slide.more(v)

    def test_inherit_by_identity_preserves_qc_blank_gates_and_literal_strings(self):
        old, folder, v = self.seed()
        self.assertEqual(revisit.previous_review(v)[1], folder)
        self.assertIsNone(revisit.previous_review(self.base))
        original = [
            folder / "cells.csv",
            current(old) / "cells.csv",
            current(v) / "cells.csv",
            v.folder / "adaptive" / "cells_review.csv",
        ]
        digests = list(map(sha, original))
        default = review.prepare(v, log=quiet)
        self.assertEqual(sha(default / "cells.csv"), digests[-1])
        dest = review.prepare(v, inherit_columns=True, log=quiet)
        source = read_json(dest / "source.json")
        self.assertEqual(source["inherited_columns"], ["Marker_2p", "Manual"])
        self.assertEqual(source["prior_review_sha256"], digests[0])
        self.assertEqual(source["table_sha256"], sha(dest / "cells.csv"))
        frame = pd.read_csv(dest / "cells.csv", keep_default_na=False, dtype=str)
        self.assertEqual(frame["CellID"].tolist(), ["1", "2", "3", "4"])
        self.assertEqual(frame["Manual"].tolist(), ["001", "NA", "", "B-cell"])
        self.assertEqual(frame["Marker_2p"].tolist(), ["", "1", "", "0"])
        self.assertTrue((frame["Marker_2"] == "").equals(frame["Marker_2p"] == ""))
        expected = pd.read_csv(original[-1], float_precision="round_trip")
        got = pd.read_csv(dest / "cells.csv", float_precision="round_trip")
        pd.testing.assert_frame_equal(expected, got[expected.columns], check_exact=True)
        self.assertEqual(list(map(sha, original)), digests)

    def test_damaged_reviews_cannot_transfer(self):
        _, folder, v = self.seed()
        path = folder / "cells.csv"
        data = pd.read_csv(path, dtype=str, keep_default_na=False)
        for label, edited in [
            ("missing row", data.iloc[:-1]),
            ("duplicate id", data.assign(CellID="1")),
            ("changed marker", data.assign(Marker_1="42")),
            ("name collision", data.assign(Marker_3="new")),
            ("lost qc", data.drop(columns=["QC_cycle_002"])),
            ("lost ids", data.drop(columns=["CellID"])),
            ("duplicate headers", data.rename(columns={"Manual": "Marker_2p"})),
            ("empty header", data.rename(columns={"Manual": "  "})),
            ("gate on missing signal", data.assign(Marker_2p="0")),
            ("whitespace collision", data.rename(columns={"Manual": " Marker_3 "})),
            ("no annotations", data.drop(columns=["Manual", "Marker_2p"])),
        ]:
            edited.to_csv(path, index=False)
            with self.subTest(issue=label), self.assertRaises(ValueError):
                review.prepare(v, inherit_columns=True, log=quiet)
            self.assertFalse(list(v.folder.glob("Review-*")))
        (folder / "labels.tif").write_bytes(b"not the same mask")
        with self.assertRaisesRegex(ValueError, "mask changed"):
            review.prepare(v, inherit_columns=True, log=quiet)
        self.assertFalse(list(v.folder.glob("Review-*")))
