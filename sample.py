"""Create a two-cycle synthetic fluorescence field with a known tile grid and shift."""

import numpy as np
import tifffile as tf
from scipy.ndimage import gaussian_filter


def generate(root):
    rng = np.random.default_rng(327)
    N = 896
    y, x = np.mgrid[:N, :N]
    dna = np.zeros((N, N), np.float32)
    ep = dna.copy()
    imm = dna.copy()
    vessel = dna.copy()
    rings = np.full((N, N), 1e6)
    for j in range(4):
        for i in range(5):
            a = i * 215 + 50 + rng.integers(-42, 43)
            b = j * 245 + 55 + rng.integers(-53, 53)
            r = np.hypot(x - a, 1.18 * (y - b)) * (
                1 + 0.13 * np.cos(3 * np.arctan2(y - b, x - a) + i)
            )
            rings = np.minimum(rings, r - rng.uniform(32, 64))
    center = 435 + 120 * np.sin(y / 140) + 18 * np.sin(y / 34)
    vessel[:] = np.exp(-(((np.abs(x - center) - 14) / 3) ** 2))
    yy, xx = np.mgrid[-15:16, -15:16]
    for a, b in rng.integers(17, N - 17, (8500, 2)):
        d = rings[b, a]
        if (
            d < 0
            or abs(a - center[b, 0]) < 11
            or dna[b - 5 : b + 6, a - 5 : a + 6].max() > 0.19
        ):
            continue
        if d > 37 and rng.random() < 0.67:
            continue
        region = np.s_[b - 15 : b + 16, a - 15 : a + 16]
        angle = rng.uniform(0, 3.14)
        u, v = (
            np.cos(angle) * xx + np.sin(angle) * yy,
            np.cos(angle) * yy - np.sin(angle) * xx,
        )
        dist = np.hypot(u / rng.uniform(5, 8), v / rng.uniform(4, 6))
        dna[region] += (
            np.exp(-(dist**3))
            * rng.uniform(0.52, 1.0)
            * rng.uniform(0.65, 1.25, dist.shape)
        )
        if d < 37:
            ep[region] += np.exp(-(((dist - 1.39) / 0.41) ** 2)) * rng.uniform(
                0.22, 0.79
            )
        elif rng.random() < 0.44:
            imm[region] += np.exp(-(((dist - 1.2) / 0.48) ** 2)) * rng.uniform(
                0.43, 1.0
            )
    channels = np.array([gaussian_filter(c, 0.85) for c in [dna, ep, imm, vessel]])
    channels *= rng.uniform(0.78, 1.2, channels.shape)
    channels = channels * 26000 + 500
    size = 256
    Y, X = np.mgrid[-1 : 1 : complex(size), -1 : 1 : complex(size)]
    flat = 1 - 0.215 * (X**2 + Y**2)
    for cycle, (names, inds, dy, dx) in enumerate(
        [
            (["DNA1", "ECAD"], [0, 1], 0, 0),
            (["DNA2", "CD45", "CD31"], [0, 2, 3], 5, -7),
        ],
        1,
    ):
        folder = root / f"cycle{cycle:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        for row, col in np.ndindex(4, 4):
            top, left = 16 + 192 * row + dy, 16 + 192 * col + dx
            a = channels[inds, top : top + size, left : left + size] * flat
            a += rng.normal(0, 85, a.shape)
            tf.imwrite(
                folder / f"r{row:02d}_c{col:02d}.ome.tif",
                np.clip(a, 0, 65535).astype("uint16"),
                photometric="minisblack",
                metadata={
                    "axes": "CYX",
                    "Channel": {"Name": names},
                    "PhysicalSizeX": 0.5,
                    "PhysicalSizeY": 0.5,
                },
            )
