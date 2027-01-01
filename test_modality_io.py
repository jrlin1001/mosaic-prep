"""Offline native-coordinate regressions for multimodal transfers."""

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tifffile as tf
from PIL import Image

from modality_io import (
    Slide,
    export_bundle,
    export_image,
    transform_points,
    warp_region,
)


def quiet(*args):
    pass


def record(h, w):
    return {
        "fixed_shape": [h, w],
        "moving_shape": [h, w],
        "fixed_thumb_shape": [h, w],
        "moving_thumb_shape": [h, w],
        "fixed_pixel": 0.325,
        "moving_pixel": 0.65,
        "transform": {
            "fixed_shape": [h, w],
            "moving_shape": [h, w],
            "matrix": np.eye(3).tolist(),
            "displacement": None,
        },
    }


class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rng = np.random.default_rng(20)

    def test_pyramid_and_planar(self):
        base = self.rng.integers(0, 65536, (512, 768, 3), dtype="uint16")
        small = np.full((256, 384, 3), 239, dtype="uint16")
        path = self.root / "slide.ome.tiff"
        with tf.TiffWriter(path, ome=True) as out:
            kw = {"tile": (64, 64), "photometric": "rgb", "compression": "deflate"}
            out.write(
                base,
                subifds=1,
                metadata={
                    "axes": "YXS",
                    "PhysicalSizeX": 0.325,
                    "PhysicalSizeY": 0.325,
                },
                **kw,
            )
            out.write(small, subfiletype=1, **kw)
        s = Slide(path)
        self.assertAlmostEqual(s.pixel, 0.325)
        self.assertEqual(s.levels, [(512, 768), (256, 384)])
        np.testing.assert_array_equal(s.read(32, 65, 119, 242), base[65:307, 32:151])
        np.testing.assert_array_equal(s.thumbnail(384), small)
        self.assertGreater(s.thumbnail(512).mean(), 20000)
        path = self.root / "planar.tif"
        tf.imwrite(path, np.moveaxis(base, 2, 0), photometric="rgb")
        np.testing.assert_array_equal(Slide(path).thumbnail(768), base)

    def test_grayscale_rgba_and_stale(self):
        path = self.root / "mono.tif"
        pixels = self.rng.integers(0, 256, (50, 71), dtype="uint8")
        tf.imwrite(path, pixels, photometric="miniswhite")
        s = Slide(path)
        np.testing.assert_array_equal(s.thumbnail(100), 255 - pixels)
        with self.assertRaises(ValueError):
            s.read(0, 0, 72, 50)
        tf.imwrite(path, np.zeros((51, 71), dtype="uint8"))
        with self.assertRaises(ValueError):
            s.read(0, 0, 10, 10)
        color = self.root / "rgba.png"
        rgba = np.zeros((60, 101, 4), dtype="uint8")
        rgba[:, 30:, 3] = 255
        Image.fromarray(rgba).save(color)
        slide = Slide(color)
        self.assertTrue(slide.rgb)
        self.assertTrue((slide.read(0, 0, 30, 60) == 255).all())
        self.assertTrue((slide.read(30, 0, 71, 60) == 0).all())
        jpeg = self.root / "input.jpg"
        Image.fromarray(rgba[:, :, :3]).save(jpeg)
        self.assertEqual(Slide(jpeg).thumbnail(50).shape, (30, 50, 3))
        tf.imwrite(path, np.zeros((5, 50, 71), dtype="uint8"), photometric="minisblack")
        with self.assertRaises(ValueError):
            Slide(path)

    def test_native_scale_and_preserved_ids(self):
        r = record(250, 350)
        r["fixed_shape"] = [500, 700]
        native = np.array([[2, 9], [301, 181], [0, 0]])
        mapped = transform_points(r, native)
        np.testing.assert_allclose(mapped, 2 * native + 0.5)
        np.testing.assert_allclose(transform_points(r, mapped, True), native)
        ids = np.zeros((250, 350), dtype="uint32")
        ids[19:22, 27:30] = 2**30 + 3
        ids[210:215, 235:270] = 2**32 - 1
        mask = self.root / "cells.tif"
        tf.imwrite(mask, ids, compression="deflate", tile=(64, 64))
        a = self.root / "toIF"
        b = self.root / "toHE"
        export_bundle(r, a, mask=mask, log=quiet)
        grown = tf.imread(a / "labels.tif")
        self.assertEqual(grown.dtype, np.dtype("uint32"))
        np.testing.assert_array_equal(grown, np.repeat(np.repeat(ids, 2, 0), 2, 1))
        export_bundle(r, b, mask=a / "labels.tif", inverse=True, log=quiet)
        np.testing.assert_array_equal(tf.imread(b / "labels.tif"), ids)

    def test_tiled_registered_raster_translation_and_rotation(self):
        shape = (540, 737, 3)
        pixels = self.rng.integers(0, 255, shape, dtype="uint8")
        image = self.root / "histo.tif"
        tf.imwrite(
            image, pixels, photometric="rgb", tile=(128, 128), compression="deflate"
        )
        slide = Slide(image)
        r = record(*shape[:2])
        r["transform"]["matrix"] = [[1, 0, 19], [0, 1, -14], [0, 0, 1]]
        expected = np.full_like(pixels, 255)
        expected[:-14, 19:] = pixels[14:, :-19]
        np.testing.assert_array_equal(warp_region(slide, r, 0, 0, 737, 540), expected)
        np.testing.assert_array_equal(
            warp_region(slide, r, 32, 40, 501, 300, 3), expected[41:340:3, 33:533:3]
        )
        target = export_image(slide, r, self.root / "registered.ome.tif", quiet)
        self.assertAlmostEqual(Slide(target).pixel, 0.325)
        np.testing.assert_array_equal(tf.imread(target), expected)
        with self.assertRaises(FileExistsError):
            export_image(slide, r, target, quiet)
        r["fixed_thumb_shape"] = r["fixed_shape"] = r["transform"]["fixed_shape"] = [
            737,
            540,
        ]
        r["transform"]["matrix"] = [[0, -1, 539], [1, 0, 0], [0, 0, 1]]
        np.testing.assert_array_equal(
            warp_region(slide, r, 0, 0, 540, 737), np.rot90(pixels, -1)
        )

    def test_csv_and_deformable_geojson(self):
        r = record(200, 200)
        r["transform"]["matrix"] = [[1, 0, 2], [0, 1, -5], [0, 0, 1]]
        grid = np.zeros((3, 3, 2))
        grid[1, 1, 1] = 6
        r["transform"]["displacement"] = grid.tolist()
        csv_file = self.root / "cells.csv"
        csv_file.write_text(
            "CellID,X_centroid,Y_centroid,Signal\n00123,100,100,\n05010,190,0,319.80\n",
            encoding="utf8",
        )
        roi_file = self.root / "geo.json"
        region = {
            "type": "FeatureCollection",
            "bbox": [0, 0, 200, 200],
            "features": [
                {
                    "type": "Feature",
                    "properties": {"class": "tumor"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[10, 100], [190, 100], [100, 160], [10, 100]]],
                    },
                }
            ],
        }
        roi_file.write_text(json.dumps(region), encoding="utf8")
        folder = self.root / "output"
        result = export_bundle(r, folder, points=csv_file, rois=roi_file, log=quiet)
        self.assertEqual(result["counts"]["points_outside"], 1)
        self.assertGreater(result["counts"]["vertices"], 4)
        with (folder / "points.csv").open(encoding="utf8") as f:
            data = list(csv.DictReader(f))
        self.assertEqual([row["Signal"] for row in data], ["", "319.80"])
        self.assertEqual(data[0]["CellID"], "00123")
        coordinates = [
            [float(row["X_centroid"]), float(row["Y_centroid"])] for row in data
        ]
        np.testing.assert_allclose(
            transform_points(r, coordinates, True), [[100, 100], [190, 0]], atol=1e-5
        )
        obj = json.loads((folder / "rois.geojson").read_text(encoding="utf8"))
        self.assertNotIn("bbox", obj)
        self.assertEqual(obj["features"][0]["properties"], {"class": "tumor"})
        ring = obj["features"][0]["geometry"]["coordinates"][0]
        self.assertEqual(ring[0], ring[-1])
        self.assertLess(min(y for x, y in ring), 91)

    def test_reject_invalid_mask_coordinates_and_destination(self):
        r = record(35, 50)
        out = self.root / "out"
        csv_file = self.root / "points.csv"
        csv_file.write_text("x,y\n2,nan\n", encoding="utf8")
        with self.assertRaises(ValueError):
            export_bundle(r, out, points=csv_file, log=quiet)
        self.assertFalse(out.exists())
        labels = self.root / "mask.tiff"
        for invalid in [
            np.zeros((50, 35), dtype="uint8"),
            -np.ones((35, 50), dtype="int32"),
        ]:
            tf.imwrite(labels, invalid)
            with self.assertRaises(ValueError):
                export_bundle(r, out, mask=labels, log=quiet)
            self.assertFalse(out.exists())
        out.mkdir()
        with self.assertRaises(FileExistsError):
            export_bundle(r, out, points=csv_file, log=quiet)


if __name__ == "__main__":
    unittest.main()
