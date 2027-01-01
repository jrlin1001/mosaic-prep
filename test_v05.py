"""Stitched reference, recovery, review isolation and registration safety."""

from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase, main
import numpy as np
import tifffile as tf
import pandas as pd
from stitched import import_stitched, export_ome
from workflow import append, current, analyze
from review import prepare, server
from virtual import VirtualImage


class TestBase(TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.img = np.random.default_rng(22).integers(
            10, 2500, (2, 128, 224), dtype=np.uint16
        )
        self.path = self.d / "slide.ome.tiff"
        meta = dict(
            axes="CYX",
            PhysicalSizeX=0.65,
            PhysicalSizeY=0.65,
            Channel=dict(Name=["AF", "DNA"]),
        )
        with tf.TiffWriter(self.path, ome=True) as writer:
            writer.write(
                self.img, metadata=meta, tile=(32, 32), subifds=1, compression="deflate"
            )
            writer.write(self.img[:, ::2, ::2], tile=(32, 32), subfiletype=1)
        self.mask = self.d / "mask.tif"
        lab = np.zeros((128, 224), dtype=np.uint16)
        lab[10:23, 100:134] = 1
        lab[28:68, 134:208] = 2
        tf.imwrite(self.mask, lab, compression="deflate")

    def tiles(self, folder, blank=False):
        d = self.d / folder
        d.mkdir()
        for i in range(2):
            x = 96 * i
            a = self.img[:, :, x : x + 128]
            tf.imwrite(
                d / f"r1_c{i + 1}.ome.tif",
                a * 0 if blank else a,
                metadata={"axes": "CYX", "PhysicalSizeX": 0.65, "PhysicalSizeY": 0.65},
            )
        return d

    def test_chain(self):
        v = import_stitched(
            self.path, self.d / "base", anchor=1, mask=self.mask, kind="cells"
        )
        np.testing.assert_array_equal(self.img[0], v.read(0))
        analyze(v, {"mode": "quant", "measurement": dict(detail=False)})
        raw = self.tiles("new")
        x = append(
            v,
            raw,
            self.d / "first",
            ["A", "B"],
            moving_anchor=1,
            overlap=25,
            correction="none",
        )
        np.testing.assert_allclose(x.positions[1], [[0, 0], [0, 96]], atol=0.05)
        y = append(
            x,
            self.tiles("more"),
            self.d / "second",
            ["C", "D"],
            moving_anchor=1,
            overlap=25,
        )
        data = pd.read_csv(current(y) / "cells.csv")
        self.assertEqual(len(data), 2)
        self.assertTrue(set("ABCD") <= set(data))
        z = export_ome(y, self.d / "all.ome.tif")
        v2 = import_stitched(
            z,
            self.d / "again",
            kind="cells",
            mask=current(y) / "labels.tif",
            table=current(y) / "cells.csv",
        )
        np.testing.assert_array_equal(v2.read(4), y.read(4))
        directory = prepare(v2, scale=1)
        with server(directory) as s:
            self.assertEqual(s.session.files["mask"], directory / "labels.tif")
            self.assertEqual(s.session.settings["bounds"], [0, 0, 224, 128])
            self.assertTrue(s.session.settings["writableCsv"])
        (directory / "cells.csv").write_text("review edit")
        self.assertTrue((current(v2) / "cells.csv").read_text().startswith("CellID,"))
        with self.assertRaises(ValueError):
            append(y, raw, self.d / "duplicate", names=["E", "F"])

    def test_failures(self):
        v = import_stitched(self.path, self.d / "base", anchor=1, mask=self.mask)
        with self.assertRaises(ValueError):
            append(v, self.tiles("blank", True), self.d / "failed", overlap=25)
        self.assertFalse((self.d / "failed").exists())
        analyze(v, dict(mode="quant"))
        df = pd.read_csv(current(v) / "cells.csv")
        df.X_centroid += 1
        df.to_csv(self.d / "bad.csv", index=False)
        with self.assertRaisesRegex(ValueError, "centroid"):
            import_stitched(
                self.path, self.d / "bad", mask=self.mask, table=self.d / "bad.csv"
            )
        self.assertFalse((self.d / "bad").exists())
        with self.assertRaisesRegex(ValueError, "Pixel size"):
            import_stitched(self.path, self.d / "mismatch", pixel=0.25)
        self.path.touch()
        with self.assertRaises(ValueError):
            VirtualImage(v.folder)

    def test_single(self):
        p = self.d / "one.ome.tif"
        tf.imwrite(p, self.img[0], metadata={"axes": "YX"})
        v = import_stitched(p, self.d / "base", pixel=0.65)
        np.testing.assert_array_equal(v.read(0), self.img[0])
        tf.imwrite(self.mask, np.array([[1, 2]], np.uint8))
        with self.assertRaises(ValueError):
            import_stitched(self.path, self.d / "bad", mask=self.mask)


if __name__ == "__main__":
    main()
