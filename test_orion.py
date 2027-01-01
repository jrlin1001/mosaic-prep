"""Small synthetic fixtures and an opt-in full public Orion validation."""

import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
import tifffile as tf

from orion import inspect_base, region
from stitched import import_stitched
from workflow import append


def write_stack(path, array, names, pixel=0.325):
    tf.imwrite(
        path,
        array,
        ome=True,
        photometric="minisblack",
        tile=(128, 128),
        metadata={
            "axes": "CYX",
            "PhysicalSizeX": pixel,
            "PhysicalSizeY": pixel,
            "Channel": {"Name": names},
        },
    )
    return path


@unittest.skipUnless(
    os.environ.get("ORION_SAMPLE"), "set ORION_SAMPLE to LSP19257.ome.tiff"
)
class PublicOrion(unittest.TestCase):
    def test_lsp19257(self):
        source = Path(os.environ["ORION_SAMPLE"])
        with tempfile.TemporaryDirectory() as tmp, tf.TiffFile(source) as f:
            root = Path(tmp)
            v = import_stitched(source, root / "slide")
            self.assertEqual((len(v.names), v.h, v.w), (19, 7670, 3885))
            self.assertEqual(v.settings["pixel"], 0.325)
            self.assertEqual(len(v.groups[0]["levels"]), 4)
            self.assertEqual(v.names[0], "01_Nucleus_Hoechst")
            self.assertEqual(v.groups[0]["marker_names"][16], "Pan-CK")
            self.assertEqual(v.settings["anchor"], 0)
            # Independent full-plane decode versus native virtual block reads.
            count = 0
            for c in range(len(v.names)):
                full = f.pages[c].asarray(maxworkers=2)
                for y in range(0, v.h, 1024):
                    ref = full[y : y + 1024]
                    self.assertTrue(np.array_equal(v.read(c, 0, y, v.w, len(ref)), ref))
                    count += ref.size
                print("Verified", v.names[c], flush=True)
            print("Native pixels checked:", count, flush=True)
            # A known-shift control using the real Hoechst and Pan-CK channels.
            shifted = np.zeros((2, v.h, v.w), dtype=np.uint16)
            for i, c in enumerate([0, 16]):
                shifted[i, :-13, 21:] = f.pages[c].asarray(maxworkers=2)[13:, :-21]
            incoming = write_stack(root / "control.ome.tif", shifted, ["DNA2", "CK2"])
            del shifted
            added = append(v, incoming, root / "revision", stitched_input=True)
            print("Registration:", added.meta["alignment"][-1], flush=True)
            np.testing.assert_array_equal(added.positions[-1], [[13, -21]])
            for i, c in enumerate([0, 16]):
                full = f.pages[c].asarray(maxworkers=2)
                full[:13] = 0
                full[:, -21:] = 0
                for y in range(0, v.h, 1024):
                    ref = full[y : y + 1024]
                    self.assertTrue(
                        np.array_equal(added.read(19 + i, 0, y, v.w, len(ref)), ref)
                    )
            print("Translated pixels checked:", v.h * v.w * 2, flush=True)


class OrionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rng = np.random.default_rng(7834)
        self.img = self.rng.integers(10, 60000, (2, 154, 238), dtype=np.uint16)
        self.names = ["02_CD31_ArgoFluor515", "01_Nucleus_Hoechst"]
        self.base = write_stack(self.root / "base.ome.tif", self.img, self.names)

    def test_series_and_pyramid(self):
        src = self.root / "multi.ome.tiff"
        meta = {
            "axes": "CYX",
            "PhysicalSizeX": 325,
            "PhysicalSizeY": 325,
            "PhysicalSizeXUnit": "nm",
            "PhysicalSizeYUnit": "nm",
            "Channel": {"Name": self.names},
        }
        with tf.TiffWriter(src, ome=True) as w:
            w.write(np.zeros((64, 64, 3), np.uint8), photometric="rgb")
            w.write(
                self.img, metadata=meta, tile=(32, 32), subifds=1, compression="deflate"
            )
            w.write(self.img[:, ::2, ::2], tile=(32, 32), subfiletype=1)
            w.write(np.ones((57, 75), np.uint16))
        g = inspect_base(src)
        self.assertEqual(g["series"], 1)
        self.assertEqual(len(g["levels"]), 2)
        self.assertEqual(g["marker_names"], ["CD31", "Hoechst"])
        self.assertEqual(g["original_names"], self.names)
        self.assertEqual(g["anchor"], 1)
        v = import_stitched(src, self.root / "slide")
        self.assertEqual(v.settings["pixel"], 0.325)
        self.assertEqual(v.settings["anchor"], 1)
        self.assertEqual(v.names, self.names)
        from app import layer
        from virtual import display

        a, _ = layer(v, 1, 0, 0, v.w, v.h, 2, True)
        np.testing.assert_array_equal(a, display(self.img[1, ::2, ::2])[0])
        layer.cache_clear()
        np.testing.assert_array_equal(
            v.read(1, 1, 5, 126, 106), self.img[1, 5:111, 1:127]
        )
        self.assertEqual(inspect_base(src, 2)["size"], [57, 75])
        with self.assertRaises(ValueError):
            inspect_base(src, 0)

    def test_ambiguous_series(self):
        src = self.root / "duplicate.ome.tif"
        with tf.TiffWriter(src, ome=True) as w:
            for im in self.img:
                w.write(im)
        with self.assertRaisesRegex(ValueError, "zero-based"):
            inspect_base(src)
        np.testing.assert_array_equal(
            region(inspect_base(src, series=1), 0, 0, 0, 238, 154), self.img[1]
        )

    def test_folder(self):
        folder = self.root / "channels"
        folder.mkdir()
        files = [folder / "channel_2.tiff", folder / "channel_10.tif"]
        for p, plane in zip(files, self.img):
            tf.imwrite(p, plane)
        self.assertEqual(inspect_base(folder)["names"], ["channel_2", "channel_10"])
        self.assertEqual(
            inspect_base(files[::-1])["names"], ["channel_10", "channel_2"]
        )
        with self.assertRaisesRegex(ValueError, "pixel size"):
            import_stitched(folder, self.root / "slide")
        marker = folder / "markers.csv"
        marker.write_text(
            "filename,marker_name\nchannel_2.tiff,CD31\nchannel_10.tif,DAPI\n"
        )
        v = import_stitched(folder, self.root / "slide", pixel=0.325)
        self.assertEqual(v.names, ["CD31", "DAPI"])
        self.assertEqual(v.settings["anchor"], 1)
        np.testing.assert_array_equal(v.read(1), self.img[1])
        marker.write_text("filename,marker_name\nA,DAPI\nB,CD31\n")
        with self.assertRaisesRegex(ValueError, "filenames"):
            inspect_base(folder)
        with self.assertRaisesRegex(ValueError, "same image"):
            inspect_base([files[0], files[0]])
        tf.imwrite(files[0], self.img[0, :100])
        with self.assertRaisesRegex(ValueError, "dimensions"):
            inspect_base(files)

    def test_auto_append(self):
        v = import_stitched(self.base, self.root / "slide")
        ctrl = np.zeros_like(self.img)
        ctrl[:, 6:, :-11] = self.img[:, :-6, 11:]
        src = write_stack(self.root / "first.ome.tif", ctrl, self.names)
        new = append(v, src, self.root / "first", stitched_input=True)
        np.testing.assert_array_equal(new.positions[1], [[-6, 11]])
        self.assertGreater(new.meta["alignment"][-1]["ncc"][0], 0.999)
        self.assertEqual(len(set(new.names)), 4)
        expected = self.img[0].copy()
        expected[-6:] = 0
        expected[:, :11] = 0
        np.testing.assert_array_equal(new.read(2), expected)
        more = write_stack(
            self.root / "second.ome.tif", self.img[::-1], self.names[::-1]
        )
        last = append(new, more, self.root / "second", stitched_input=True)
        self.assertEqual(len(set(last.names)), 6)
        np.testing.assert_array_equal(last.read(2), expected)
        np.testing.assert_array_equal(last.read(4), self.img[1])
        np.testing.assert_array_equal(v.read(0), self.img[0])
        self.assertEqual(len(v.names), 2)
        with self.assertRaisesRegex(ValueError, "already included"):
            append(last, src, self.root / "fail", stitched_input=True)

    def test_mixed_append_mask_quantification(self):
        import pandas as pd

        from workflow import analyze, current

        lab = np.zeros_like(self.img[0])
        lab[22:41, 12:86] = 1
        lab[40:92, 142:155] = 2
        mask = self.root / "cells.tif"
        tf.imwrite(mask, lab)
        v = import_stitched(self.base, self.root / "slide", mask=mask)
        analyze(v, {"mode": "quant", "measurement": {"detail": False}})
        before = pd.read_csv(current(v) / "cells.csv")
        src = write_stack(
            self.root / "first.ome.tif", self.img[::-1], ["DNA_2", "CD31_2"]
        )
        first = append(v, src, self.root / "first", stitched_input=True)
        raw = self.root / "raw-cycle"
        raw.mkdir()
        # Two 136-pixel fields at 25% overlap give an exact 238-pixel canvas.
        for i, x in enumerate([0, 102]):
            write_stack(
                raw / f"r1_c{i + 1}.ome.tif",
                self.img[:, :, x : x + 136],
                ["CD31_3", "DNA_3"],
            )
        added = append(
            first,
            raw,
            self.root / "mixed",
            moving_anchor=1,
            overlap=25,
            correction="none",
        )
        np.testing.assert_allclose(added.positions[-1], [[0, 0], [0, 102]], atol=0.05)
        more = write_stack(
            self.root / "second.ome.tif", self.img[::-1], ["DNA_4", "CD31_4"]
        )
        last = append(added, more, self.root / "final", stitched_input=True)
        after = pd.read_csv(current(last) / "cells.csv")
        pd.testing.assert_frame_equal(before, after[before.columns])
        np.testing.assert_array_equal(tf.imread(current(last) / "labels.tif"), lab)
        for name in ["DNA_2", "DNA_4"]:
            np.testing.assert_array_equal(after[name], before[self.names[1]])

    def test_sparse_subpixel(self):
        from scipy.ndimage import gaussian_filter, shift

        img = np.zeros((1, 1710, 2210), np.uint16)
        img[0, 290:444, 686:924] = gaussian_filter(self.img[1], 1)
        src = write_stack(self.root / "ref.ome.tif", img, ["DNA"])
        v = import_stitched(src, self.root / "slide")
        shifted = shift(img[0], (-5.5, 10.25), order=3)[None]
        moving = write_stack(self.root / "incoming.ome.tif", shifted, ["DNA_2"])
        new = append(v, moving, self.root / "out", stitched_input=True)
        np.testing.assert_allclose(new.positions[-1], [[5.5, -10.25]], atol=0.15)

    def test_manual_shift_and_clip(self):
        v = import_stitched(self.base, self.root / "slide")
        small = self.img[:, :82, :110].copy()
        src = write_stack(self.root / "manual.ome.tif", small, self.names)
        x = append(
            v,
            src,
            self.root / "x",
            stitched_input=True,
            offset_yx=[2.5, -1.5],
            moving_anchor=1,
        )
        self.assertTrue(x.meta["alignment"][-1]["manual"])
        self.assertTrue(x.meta["warnings"])
        a = small[0].astype(float)
        ref = np.rint((a[:-1, 1:-1] + a[1:, 1:-1] + a[:-1, 2:] + a[1:, 2:]) / 4)
        full = x.read(2)
        np.testing.assert_array_equal(full[3:84, :108], ref)
        np.testing.assert_array_equal(x.read(2, 26, 7, 22, 24), full[7:31, 26:48])
        self.assertFalse(full[:2].any())
        self.assertFalse(full[:, 109:].any())
        for shift in ([9], [float("inf"), 1], [-82, 0]):
            with self.assertRaisesRegex(ValueError, "offset"):
                append(v, src, self.root / "fail", stitched_input=True, offset_yx=shift)

    def test_rejections(self):
        v = import_stitched(self.base, self.root / "slide")
        for i, im in enumerate(
            [np.zeros_like(self.img), self.img[::-1], 65535 - self.img]
        ):
            src = write_stack(self.root / f"bad{i}.ome.tif", im, self.names)
            with self.assertRaisesRegex(ValueError, "signal|Weak"):
                append(v, src, self.root / "fail", stitched_input=True, moving_anchor=1)
            self.assertFalse((self.root / "fail").exists())
        src = write_stack(self.root / "calibration.ome.tif", self.img, self.names, 0.65)
        with self.assertRaisesRegex(ValueError, "pixel size"):
            append(v, src, self.root / "fail", stitched_input=True)
        rgb = self.root / "rgb.tif"
        tf.imwrite(rgb, np.zeros((42, 42, 3), np.uint8), photometric="rgb")
        with self.assertRaisesRegex(ValueError, "RGB"):
            inspect_base(rgb)


if __name__ == "__main__":
    unittest.main()
