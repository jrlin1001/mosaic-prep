"""Regression tests for append-aware portable IF and registered RGB stories."""

import base64
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tifffile as tf
from PIL import Image

from source import save
from stitched import import_stitched
from story import make_story
from validate import tiles
from virtual import VirtualImage


def _quiet(*args):
    pass


class Story16(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rng = np.random.default_rng(189)
        self.base = self._assembly("base", ["DNA", "Signal", "Marker"])
        self.cache = self.base.folder / ".story-cache"

    def _assembly(self, name, channels):
        source = self.root / f"{name}.ome.tif"
        data = self.rng.integers(0, 4096, (len(channels), 99, 517), dtype=np.uint16)
        tf.imwrite(source, data, photometric="minisblack", metadata={"axes": "CYX"})
        return import_stitched(source, self.root / name, pixel=0.5, names=channels)

    def story(self, v, name, selected, scale=1, companion=None):
        path = self.root / f"{name}.html"
        result = make_story(
            v, path, "Test", selected, scale, _quiet, companion=companion
        )
        self.assertEqual(json.loads(path.with_suffix(".json").read_text()), result)
        if companion is None:
            tiles(v, path)
        return result

    def test_incremental_append_blank_and_registration(self):
        first = self.story(self.base, "first", [1, 0, 2])
        self.assertEqual(first["reused_planes"], 0)
        with patch("story.display", side_effect=AssertionError("reread")):
            again = self.story(self.base, "reordered", [2, 0, 1])
        self.assertEqual(again["reused_planes"], 3)
        self.assertEqual(again["limits"], first["limits"])
        second = self._assembly("second", ["DNA2", "AF"])
        folder = self.root / "appended"
        folder.mkdir()
        meta = self.base.meta
        meta["appended_to"] = str(self.base.folder)
        meta["groups"].extend(second.groups)
        meta["alignment"].extend(second.meta["alignment"])
        meta["sources"].update(second.meta["sources"])
        meta["settings"]["names"] += second.names

        def appended(name):
            save(folder / "project.json", meta)
            return self.story(VirtualImage(folder), name, [0, 1, 2, 3, 4])

        self.assertEqual(appended("five")["reused_planes"], 3)
        meta["settings"]["background"] = [{"target": 1, "blank": 4, "scale": 0.15}]
        self.assertEqual(appended("subtracted")["reused_planes"], 4)
        meta["alignment"][1]["positions_yx"][0][0] = 3
        # The moving acquisition and the signal using its blank must all rerender.
        self.assertEqual(appended("moved")["reused_planes"], 2)
        meta["alignment"][1]["local_warps"] = [
            {
                "kernel": "wendland-c2",
                "radius": 60,
                "points": [{"x": 37, "y": 33, "dx": 2, "dy": 0}],
            }
        ]
        self.assertEqual(appended("warped")["reused_planes"], 2)
        self.assertEqual(appended("final")["reused_planes"], 5)
        self.assertEqual(
            self.story(VirtualImage(folder), "scale", [0, 1], 2)["reused_planes"], 0
        )

    def test_damaged_cache_and_eviction(self):
        self.story(self.base, "first", [0, 1])
        left, right = self.cache.glob("*.png")
        left.write_bytes(right.read_bytes())
        self.assertEqual(self.story(self.base, "swapped", [0, 1])["reused_planes"], 1)
        right.write_bytes(b"damaged")
        with patch("story.CACHE_BYTES", 10):
            self.assertEqual(
                self.story(self.base, "damaged", [0, 1])["reused_planes"], 1
            )
        self.assertFalse(list(self.cache.glob("*.png")))

    def test_unavailable_cache(self):
        self.cache.write_text("Reserved")
        self.assertEqual(self.story(self.base, "no-cache", [0])["reused_planes"], 0)
        self.assertEqual(self.cache.read_text(), "Reserved")

    def test_linked_color_companion(self):
        rgb = self.rng.integers(0, 256, (99, 517, 3), dtype=np.uint8)
        report = self.story(self.base, "linked", [0, 1], companion=("H&E", rgb))
        self.assertEqual(report["channels"], ["DNA", "Signal", "H&E"])
        self.assertEqual(report["companion"], "H&E")
        self.assertEqual(len(list(self.cache.glob("*.png"))), 2)
        html = (self.root / "linked.html").read_text(encoding="utf8")
        payload = json.loads(
            html.split('<script id="payload" type="application/json">')[1].split(
                "</script>"
            )[0]
        )
        exhibit = payload["exhibit"]
        self.assertEqual(
            [c["Rendered"] for c in exhibit["Channels"]], [False, False, True]
        )
        self.assertEqual(
            [g["Channels"] for g in exhibit["Groups"]], [["DNA", "Signal"], ["H&E"]]
        )
        wp = exhibit["Stories"][0]["Waypoints"]
        self.assertEqual(wp[0]["MosaicComparison"], {"Group": wp[1]["Group"]})
        blocks = re.findall('class="mosaic-block">data:image/png;base64,([^<]+)', html)
        restored = np.zeros_like(rgb)
        for (key, size), block in zip(payload["tiles"], blocks, strict=True):
            if not key.startswith("images/c2/0_"):
                continue
            raw = base64.b64decode(block)
            self.assertEqual(len(raw), size)
            tile = np.asarray(Image.open(io.BytesIO(raw)))
            _, x, y = map(int, Path(key).stem.split("_"))
            restored[512 * y : 512 * (y + 1), 512 * x : 512 * (x + 1)] = tile
        np.testing.assert_array_equal(restored, rgb)

    def test_companion_validation(self):
        rgb = np.zeros((50, 259, 3), np.uint8)
        for name, pixels in [
            ("DNA", rgb),
            ("HE", rgb[1:]),
            ("HE", rgb.astype("uint16")),
        ]:
            with self.assertRaises(ValueError):
                self.story(self.base, "invalid", [0], 2, (name, pixels))
        self.assertFalse(list(self.root.glob("invalid*")))
        self.story(self.base, "valid", [0], 2, ("HE", rgb))


if __name__ == "__main__":
    unittest.main()
