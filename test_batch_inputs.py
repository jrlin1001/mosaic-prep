"""Read-only discovery, local sample sheets and interoperable literal XLSX cells."""

import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tifffile as tf

import batch_inputs as inputs


class BatchInputs(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        self.stack = np.ones((2, 24, 32), dtype=np.uint16)
        self.meta = {
            "axes": "CYX",
            "PhysicalSizeX": 0.325,
            "PhysicalSizeY": 0.325,
            "Channel": {"Name": ["CD45", "DNA"]},
        }

    def write(self, name, swapped=False):
        p = self.root / name
        p.parent.mkdir(exist_ok=True, parents=True)
        meta = self.meta.copy()
        if swapped:
            meta["Channel"] = {"Name": ["DAPI", "CD45"]}
        tf.imwrite(p, self.stack, metadata=meta, photometric="minisblack")
        return p

    def test_tree_no_pixels(self):
        for tag in ("Slide-B", "Slide-A"):
            self.write(f"{tag}/cycle10.ome.tiff", swapped=True)
            self.write(f"{tag}/cycle02.ome.tiff")
            (self.root / tag / "labels.tif").touch()
            (self.root / tag / "HE.ome.tif").touch()
        (self.root / "batch.json").write_text('{"slides":[]}')
        with patch.object(tf.TiffPage, "asarray", side_effect=AssertionError):
            result = inputs.discover(self.root)
        self.assertEqual(result["warnings"], [])
        self.assertEqual([s["id"] for s in result["slides"]], ["Slide-A", "Slide-B"])
        for slide in result["slides"]:
            self.assertEqual(slide["options"]["anchor"], 1)
            self.assertEqual(slide["histology"]["channel"], 1)
            self.assertTrue(slide["options"]["mask"].endswith("labels.tif"))
            self.assertEqual(slide["append"][0]["moving_anchor"], 0)
            self.assertTrue(slide["append"][0]["path"].endswith("cycle10.ome.tiff"))

    def test_flat_files_and_ambiguity(self):
        for name in ("A", "B"):
            self.write(f"{name}_round-2.ome.tif")
            self.write(f"{name}_round-1.ome.tif")
        (self.root / "A_H&E.tiff").touch()
        (self.root / "HE.tif").touch()
        (self.root / "B_mask.tif").touch()
        (self.root / "B_labels.tif").touch()
        result = inputs.discover(self.root)
        a, b = result["slides"]
        self.assertTrue(a["histology"]["path"].endswith("A_H&E.tiff"))
        self.assertNotIn("histology", b)
        self.assertNotIn("mask", b["options"])
        self.assertIn("ambiguous", str(result["warnings"]))
        self.assertIn("Several mask", str(result["warnings"]))

    def test_duplicated_cycles_are_skipped(self):
        self.write("A_Cyc01.ome.tif")
        self.write("A_Cycle1.ome.tiff")
        result = inputs.discover(self.root)
        self.assertEqual(result["slides"], [])
        self.assertIn("Duplicate acquisition", str(result["warnings"]))

    def test_separate_cycle_directories(self):
        self.write("cycle1/012.ome.tif")
        self.write("cycle2/012.ome.tif")
        he = self.root / "Histology"
        he.mkdir()
        (he / "012.tif").touch()
        result = inputs.discover(self.root)
        self.assertEqual(result["warnings"], [])
        (slide,) = result["slides"]
        self.assertEqual(slide["id"], "012")
        self.assertEqual(len(slide["append"]), 1)
        self.assertEqual(slide["histology"]["path"], str(he / "012.tif"))

    def test_atomic_project_and_saved_batch(self):
        self.write("Processed/Cells/unwanted.ome.tif")
        self.write("Saved/Slide/cycle1.ome.tif")
        (self.root / "Saved" / "batch.json").write_text('{"manifest_sha256":"a"}')
        data = {"groups": [], "alignment": [], "shape": [], "settings": {"anchor": 1}}
        (self.root / "Processed" / "project.json").write_text(json.dumps(data))
        result = inputs.discover(self.root)
        (slide,) = result["slides"]
        self.assertEqual(slide["kind"], "project")
        self.assertEqual(slide["options"], {})
        self.assertIn("Resume", str(result["warnings"]))

    def test_channel_folder(self):
        (self.root / "markers.csv").write_text("marker_name\nCD45\nDNA\n")
        for i in (1, 2):
            tf.imwrite(self.root / f"channel{i}.tif", self.stack[0])
        (slide,) = inputs.discover(self.root)["slides"]
        self.assertEqual(slide["kind"], "stitched")
        self.assertEqual(slide["path"], str(self.root))
        self.assertEqual(slide["options"]["anchor"], 1)

    def test_multifield_sample_with_profiles(self):
        raw = self.root / "raw"
        illum = self.root / "illumination"
        raw.mkdir()
        illum.mkdir()
        with tf.TiffWriter(raw / "cycle1.ome.tif", ome=True) as f:
            for x in [0, 9]:
                meta = dict(
                    self.meta, Plane={"PositionX": [x, x], "PositionY": [0.0, 0.0]}
                )
                f.write(self.stack, metadata=meta, photometric="minisblack")
        (self.root / "markers.csv").write_text("marker_name\nCD45\nDNA\n")
        for suffix in ("ffp", "dfp"):
            (illum / f"cycle1-{suffix}.tif").touch()
        (slide,) = inputs.discover(raw)["slides"]
        self.assertEqual(slide["kind"], "raw")
        self.assertEqual(slide["path"], str(self.root))
        self.assertEqual(slide["options"], {"anchor": 1, "correction": "supplied"})

    def test_csv_and_excel(self):
        for filename in (
            "one,α.ome.tif",
            "two.ome.tif",
            "H&E.tif",
            "labels.tif",
            "cells.csv",
        ):
            (self.root / filename).touch()
        p = self.root / "sample.csv"
        p.write_text(
            "slide id,type,path,cycle,DNA channel,H&E,section,mask,table\n"
            "007,stitched,two.ome.tif,2,0,,,,\n"
            '007,stitched,"one,α.ome.tif",1,1,H&E.tif,serial,labels.tif,cells.csv\n'
            "Prj,project,.,,,,,,\n",
            encoding="utf-8-sig",
        )
        expected = inputs.read_sheet(p)
        self.assertEqual(expected["slides"][0]["histology"]["section"], "serial")
        self.assertEqual(expected["slides"][0]["id"], "007")
        self.assertEqual(
            expected["slides"][0]["options"]["table"], str(self.root / "cells.csv")
        )
        for ext in ("xlsx", "csv"):
            path = self.root / f"export.{ext}"
            path.write_bytes(inputs.sheet_bytes(expected["slides"], ext))
            self.assertEqual(expected, inputs.read_sheet(path))

    def test_xlsx_shared_string_number_and_formula(self):
        p = self.write("Case.ome.tif")
        slides = inputs.discover(self.root)["slides"]
        buf = inputs.sheet_bytes(slides, "xlsx")
        with zipfile.ZipFile(io.BytesIO(buf)) as f:
            files = {n: f.read(n) for n in f.namelist()}
        name = "xl/worksheets/sheet1.xml"
        files["xl/sharedStrings.xml"] = b"<sst><si><t>Sample</t></si></sst>"
        files[name] = (
            files[name]
            .replace(
                b'<c r="A2" t="inlineStr"><is><t>Case</t></is></c>',
                b'<c r="A2" t="s"><v>0</v></c>',
            )
            .replace(
                b'<c r="D2" t="inlineStr"><is><t>1</t></is></c>',
                b'<c r="D2"><v>1.0</v></c>',
            )
        )
        for with_formula in (False, True):
            if with_formula:
                files[name] = files[name].replace(b"<v>1.0", b"<f>1+0</f><v>1.0")
            dest = self.root / "check.xlsx"
            with zipfile.ZipFile(dest, "w") as out:
                for filename, data in files.items():
                    out.writestr(filename, data)
            if with_formula:
                with self.assertRaisesRegex(ValueError, "formula"):
                    inputs.read_sheet(dest)
            else:
                (slide,) = inputs.read_sheet(dest)["slides"]
                self.assertEqual(slide["id"], "Sample")
                self.assertEqual(slide["path"], str(p))

    def test_invalid_sheet(self):
        path = self.root / "sample.csv"
        for text in (
            "id,kind,path,anchor\nA,raw,.,-1",
            "id,kind,path\nA,raw,.\nA,raw,.",
            "id,kind,path\nA,stitched,missing",
            "id,kind,path\n../A,stitched,.",
            "id,kind,path,table\nA,stitched,.,table.csv",
            "id,kind,path,path\nA,raw,.,.",
            "id,kind,path\nA,raw,=HYPERLINK()",
        ):
            path.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                inputs.read_sheet(path)
        empty = inputs.sheet_bytes([], "csv")
        self.assertEqual(
            next(csv.reader(io.StringIO(empty.decode("utf-8-sig")))),
            list(inputs.COLUMNS),
        )
        with self.assertRaises(ValueError):
            inputs.sheet_bytes([{"id": "A", "kind": "stitched", "path": "=SUM()"}])
