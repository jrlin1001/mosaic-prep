"""Read-only virtual mosaic. All bounds are level-zero pixel coordinates."""

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.ndimage import shift

from pixels import plane, profile
from source import stamp


@lru_cache(maxsize=3)
def _blend_weights(th, tw):
    """Feather each grid using its own tile dimensions."""

    def edge(n):
        return np.minimum(np.arange(n) + 1, n - np.arange(n)).astype("float32")

    return np.minimum(np.minimum(edge(th)[:, None], edge(tw)), 64.0)


@lru_cache(maxsize=4)
def _rotated_weights(th, tw, angle):
    from cycle_rotation import rotate

    # Exclude the invalid corners and leave room for the fractional shift.
    weights = _blend_weights(th, tw).copy()
    weights[:2] = weights[-2:] = 0
    weights[:, :2] = weights[:, -2:] = 0
    return rotate(weights, angle)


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
        self.angles = [
            rec.get("rotation", {}).get("applied_deg", 0.0)
            for rec in self.meta["alignment"]
        ]
        if self.angles[0] or any(
            not math.isfinite(a) or abs(a) >= 5 for a in self.angles
        ):
            raise ValueError("Invalid cycle rotation in the project.")
        from local_registration import compile_warps

        self.local_warps = [
            compile_warps(self.w, self.h, rec.get("local_warps", []))
            for rec in self.meta["alignment"]
        ]
        if self.local_warps[0]:
            raise ValueError("Cannot warp the reference acquisition.")
        self.verify()
        self.stitched = self.groups[0].get("kind") == "stitched"
        th, tw = max(
            (g["size"] for g in self.groups if g.get("kind") != "stitched"),
            key=math.prod,
            default=(1, 1),
        )
        self.cache = lru_cache(maxsize=max(1, min(64, 192 * 1024**2 // (4 * th * tw))))(
            self._tile
        )
        # Keep flat/dark pairs for concurrently rendered channels, capped by bytes.
        capacity = max(1, min(8, (128 << 20) // (8 * th * tw)))
        self.fields = lru_cache(maxsize=capacity)(self._fields)
        self.background = {}
        if "background" in self.settings:
            from background import normalize

            self.background = normalize(self, self.settings["background"])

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
        base = f"flat_{j + 1:02d}_{c + 1:02d}"
        flat = profile(self.folder / (base + ".tif"), 0, g["size"])
        dark = 0.0
        if g.get("fit_dark", self.settings.get("fit_dark", False)):
            name = base + "_dark.tif"
            if name not in self.meta.get("fitted_profiles", {}):
                raise ValueError(
                    "Missing calibrated dark-field profile. Rebuild the project."
                )
            dark = profile(self.folder / name, 0, g["size"])
        return flat, dark

    def _tile(self, j, c, i, corrected):
        raw = plane(self.groups[j], i, c).astype("float32")
        angle = self.angles[j]
        if self.settings.get("device") == "cuda":
            from accelerate import correct_shift

            ff, df = self.fields(j, c) if corrected else (None, None)
            if not angle:
                return correct_shift(raw, ff, df, self.positions[j][i] % 1, self.maxval)
            raw = correct_shift(raw, ff, df, (0, 0), self.maxval)
        elif corrected:
            ff, df = self.fields(j, c)
            if ff is not None:
                raw -= df
                raw /= ff
                np.clip(raw, 0, self.maxval, out=raw)
        pos = self.positions[j][i]
        frac = pos - np.floor(pos)
        if angle:
            from cycle_rotation import rotate

            # Apply illumination in sensor coordinates, then resample only once.
            return rotate(raw, angle, frac)
        if frac.any():
            raw = shift(raw, frac, order=1, mode="nearest", prefilter=False)
        return raw

    def block(self, ch, x, y, w, h, corrected=True, background=True):
        """Subtract in the registered frame before downstream area reduction."""
        pixels = self._registered(ch, x, y, w, h, corrected)
        if corrected and background and ch in self.background:
            from background import subtract

            return subtract(self, self.background[ch], pixels, x, y)
        return pixels

    def _registered(self, ch, x, y, w, h, corrected):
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
        angle = self.angles[j]
        weights = _rotated_weights(th, tw, angle) if angle else _blend_weights(th, tw)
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
            total[out] += tile[src] * weights[src]
            weight[out] += weights[src]
        np.divide(total, weight, where=weight > 0, out=total)
        return np.rint(total).clip(0, self.maxval).astype(self.dtype)

    def read(
        self, ch, x=0, y=0, w=None, h=None, scale=1, corrected=True, background=True
    ):
        """Use background=False for illumination only, corrected=False for neither."""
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
                    ch,
                    x + dx,
                    y + dy,
                    min(2048, w - dx),
                    min(2048, h - dy),
                    corrected,
                    background,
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
