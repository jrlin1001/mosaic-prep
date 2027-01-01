"""Read-only virtual mosaic. All bounds are level-zero pixel coordinates."""

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.ndimage import shift

from pixels import plane, profile
from source import stamp


class VirtualImage:
    def __init__(self, folder, device=None):
        self.folder = Path(folder)
        self.meta = json.loads(
            (self.folder / "project.json").read_text(encoding="utf8")
        )
        self.groups = self.meta["groups"]
        self.settings = dict(self.meta["settings"])
        if device is not None:
            self.settings["device"] = device
        if self.settings.get("device", "cpu") != "cpu":
            from accelerate import require_device

            require_device(self.settings["device"])
        self.h, self.w = self.meta["shape"]
        self.channels = [
            (j, c) for j, g in enumerate(self.groups) for c in range(len(g["names"]))
        ]
        self.names = self.settings["names"]
        self.dtype = np.dtype(self.groups[0]["dtype"])
        self.maxval = np.iinfo(self.dtype).max
        self.positions = [
            np.array(a["positions_yx"], dtype=np.float64)
            for a in self.meta["alignment"]
        ]
        from local_registration import compile_warps

        self.local_warps = [
            compile_warps(self.w, self.h, rec.get("local_warps", []))
            for rec in self.meta["alignment"]
        ]
        if self.local_warps[0]:
            raise ValueError("Cannot warp the reference acquisition.")
        self.verify()
        self.stitched = self.groups[0].get("kind") == "stitched"
        th, tw = next(
            (g["size"] for g in self.groups if g.get("kind") != "stitched"), (1, 1)
        )
        self.cache = lru_cache(maxsize=max(1, min(64, 192 * 1024**2 // (4 * th * tw))))(
            self._tile
        )
        # Keep flat/dark pairs for concurrently rendered channels, capped by bytes.
        capacity = max(1, min(8, (128 << 20) // (8 * th * tw)))
        self.fields = lru_cache(maxsize=capacity)(self._fields)
        edge = lambda n: np.minimum(np.arange(n) + 1, n - np.arange(n)).astype(
            "float32"
        )
        self.weights = np.minimum(np.minimum(edge(th)[:, None], edge(tw)), 64.0)

    def verify(self):
        for name, record in self.meta.get("fitted_profiles", {}).items():
            info = (self.folder / name).stat()
            if [info.st_size, info.st_mtime_ns] != record:
                raise ValueError("Fitted profile changed. Rebuild the project.")
        if stamp(self.groups) != self.meta["sources"]:
            raise ValueError(
                "An input changed size or modification time. Build a new assembly."
            )

    def _fields(self, j, c):
        g = self.groups[j]
        mode = g.get("correction", self.settings["correction"])
        if mode == "none":
            return None, None
        if mode == "supplied":
            return profile(g["ffp"], c, g["size"]), profile(g["dfp"], c, g["size"])
        return profile(
            self.folder / f"flat_{j + 1:02d}_{c + 1:02d}.tif", 0, g["size"]
        ), 0.0

    def _tile(self, j, c, i, corrected):
        raw = plane(self.groups[j], i, c).astype("float32")
        if self.settings.get("device") == "cuda":
            from accelerate import correct_shift

            ff, df = self.fields(j, c) if corrected else (None, None)
            return correct_shift(raw, ff, df, self.positions[j][i] % 1, self.maxval)
        if corrected:
            ff, df = self.fields(j, c)
            if ff is not None:
                raw -= df
                raw /= ff
                np.clip(raw, 0, self.maxval, out=raw)
        pos = self.positions[j][i]
        frac = pos - np.floor(pos)
        if frac.any():
            raw = shift(raw, frac, order=1, mode="nearest", prefilter=False)
        return raw

    def block(self, ch, x, y, w, h, corrected=True):
        j, _ = self.channels[ch]
        if self.local_warps[j]:
            from local_registration import render

            return render(self, j, ch, x, y, w, h, corrected)
        return self._unwarped(ch, x, y, w, h, corrected)

    def _unwarped(self, ch, x, y, w, h, corrected=True):
        """Bilinear resampling and normalized linear edge feathering in stage order."""
        j, c = self.channels[ch]
        if self.groups[j].get("kind") == "stitched":
            from orion import region

            return region(self.groups[j], c, x, y, w, h, origin_yx=self.positions[j][0])
        th, tw = self.groups[j]["size"]
        pos = self.positions[j]
        at = np.floor(pos).astype(int)
        keep = np.flatnonzero(
            (at[:, 0] < y + h)
            & (at[:, 0] + th > y)
            & (at[:, 1] < x + w)
            & (at[:, 1] + tw > x)
        )
        total = np.zeros((h, w), np.float32)
        weight = np.zeros_like(total)
        for i in keep:
            a, b = at[i]
            l, t = max(b, x), max(a, y)
            r, d = min(b + tw, x + w), min(a + th, y + h)
            out = np.s_[t - y : d - y, l - x : r - x]
            src = np.s_[t - a : d - a, l - b : r - b]
            tile = self.cache(j, c, i, corrected)
            total[out] += tile[src] * self.weights[src]
            weight[out] += self.weights[src]
        np.divide(total, weight, where=weight > 0, out=total)
        return np.rint(total).clip(0, self.maxval).astype(self.dtype)

    def read(self, ch, x=0, y=0, w=None, h=None, scale=1, corrected=True):
        w = self.w - x if w is None else w
        h = self.h - y if h is None else h
        if not (
            0 <= ch < len(self.channels)
            and min(x, y) >= 0
            and w > 0
            and h > 0
            and x + w <= self.w
            and y + h <= self.h
            and scale in [1, 2, 4, 8, 16, 32, 64, 128]
        ):
            raise ValueError("Invalid region, channel or scale.")
        oh, ow = math.ceil(h / scale), math.ceil(w / scale)
        if oh * ow > 18_000_000:
            raise ValueError(
                "Use a smaller region or increase the downsampling factor."
            )
        result = np.empty((oh, ow), self.dtype)
        for dy in range(0, h, 2048):
            for dx in range(0, w, 2048):
                a = self.block(
                    ch, x + dx, y + dy, min(2048, w - dx), min(2048, h - dy), corrected
                )
                if scale > 1:
                    a = np.pad(
                        a,
                        ((0, -a.shape[0] % scale), (0, -a.shape[1] % scale)),
                        mode="edge",
                    )
                    a = np.rint(
                        a.reshape(a.shape[0] // scale, scale, -1, scale).mean((1, 3))
                    )
                oy, ox = dy // scale, dx // scale
                result[oy : oy + a.shape[0], ox : ox + a.shape[1]] = a
        return result


def display(array, limits=None):
    if limits is None:
        lo, hi = np.percentile(array, [1, 99.85])
        if hi <= lo:
            lo, hi = 0, array.max()
    else:
        lo, hi = limits
    hi = max(float(lo) + 1, float(hi))
    return np.clip((array.astype(np.float32) - lo) * (255 / (hi - lo)), 0, 255).astype(
        "uint8"
    ), [float(lo), hi]
