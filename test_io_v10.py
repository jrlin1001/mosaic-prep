"""Order, memory bounds, failure isolation and pixel parity for parallel readers."""

import tempfile
import unittest
from pathlib import Path
from threading import Barrier, Event, get_ident

import numpy as np
import tifffile as tf

from prep_io import ordered_map
from stitched import export_ome, import_stitched
from story import make_story
from validate import tiles


class TestIO(unittest.TestCase):
    def test_two_readers_in_flight_order_and_backpressure(self):
        rendezvous = Barrier(2)
        ready = Event()
        seen = []
        threads = set()

        def read(i):
            threads.add(get_ident())
            if i < 2:
                rendezvous.wait(timeout=10)
                if i == 1:
                    ready.set()
                else:
                    self.assertTrue(ready.wait(10))
            return i

        def source():
            for i in range(7):
                seen.append(i)
                yield i

        it = ordered_map(read, source(), workers=2, depth=2)
        self.assertEqual(next(it), 0)
        self.assertEqual(seen, [0, 1])
        self.assertEqual(list(it), list(range(1, 7)))
        self.assertEqual(len(threads), 2)
        self.assertEqual(list(ordered_map(str, [1, 2], 1)), ["1", "2"])
        with self.assertRaises(ValueError):
            list(ordered_map(str, [1], depth=0))

    def test_export_and_failed_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            image = np.random.default_rng(55).integers(
                0, 65536, (3, 533, 731), dtype=np.uint16
            )
            src = d / "three.ome.tif"
            tf.imwrite(
                src,
                image,
                photometric="minisblack",
                tile=(64, 64),
                metadata={"axes": "CYX", "PhysicalSizeX": 0.55, "PhysicalSizeY": 0.55},
            )
            v = import_stitched(src, d / "base")
            path = export_ome(v, d / "output.ome.tif")
            np.testing.assert_array_equal(tf.imread(path), image)
            story = d / "test.html"
            meta = make_story(v, story, "Parity", [2, 0, 1], 1)
            self.assertEqual(meta["io_workers"], 2)
            self.assertEqual(tiles(v, story)["matching_level_zero_pixels"], image.size)
            read = v.read

            def fail(c, *args, **kwargs):
                if c == 1:
                    raise OSError("Failed plane")
                return read(c, *args, **kwargs)

            v.read = fail
            for op in (
                lambda: export_ome(v, d / "bad.ome.tif"),
                lambda: make_story(v, d / "bad.html", "Failed", [0, 1], 1),
            ):
                with self.assertRaisesRegex(OSError, "Failed plane"):
                    op()
            self.assertFalse(list(d.glob("bad*")))
            self.assertFalse(list(d.glob(".*.ome.tif")))
