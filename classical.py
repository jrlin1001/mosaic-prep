"""Training-free nuclear segmentation and seam-safe, geometric cell proxies."""

from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile as tf
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu
from skimage.segmentation import watershed

from prep_io import ordered_map


def calibrate(v, channel, tile, workers, diameter):
    """Use one clipped Otsu threshold for the entire image, including sparse fields."""

    def histogram(point):
        x, y = point
        a = v.read(channel, x, y, min(tile, v.w - x), min(tile, v.h - y))
        return np.bincount(a.ravel())

    hist = np.zeros(65536, dtype=np.int64)
    points = ((x, y) for y in range(0, v.h, tile) for x in range(0, v.w, tile))
    for counts in ordered_map(histogram, points, workers=workers, depth=2):
        hist[: len(counts)] += counts
    occupied = np.flatnonzero(hist)
    if len(occupied) < 2:
        raise ValueError("Insufficient dynamic range on " + v.names[channel])
    lo, hi = np.searchsorted(hist.cumsum(), hist.sum() * np.array([0.01, 0.998]))
    if hi == lo:
        # A nearly blank field may still have a handful of bright nuclei.
        lo, hi = occupied[0], occupied[-1]
    clipped = hist[lo : hi + 1].copy()
    clipped[0] += hist[:lo].sum()
    clipped[-1] += hist[hi + 1 :].sum()
    cut = int(threshold_otsu(hist=clipped))
    # Place the threshold midway across empty histogram bins. On a two-level
    # image this keeps a Gaussian-smoothed boundary near the original edge.
    upper = cut + 1 + int(np.argmax(clipped[cut + 1 :] > 0))
    return [int(lo), int(hi)], {
        "threshold_native": float(lo + 0.5 * (cut + upper)),
        "smoothing_sigma_px": min(3.5, max(0.65, diameter / 14)),
        "seed_radius_px": max(2, round(diameter * 0.35)),
    }


def nuclei(image, limits, settings):
    """Split bright foreground at local maxima of the smoothed distance field."""
    low, high = limits
    threshold = (settings["threshold_native"] - low) / (high - low)
    foreground = (
        cv2.GaussianBlur(image, (0, 0), settings["smoothing_sigma_px"]) > threshold
    )
    if not foreground.any():
        return np.zeros(image.shape, dtype=np.int32)
    # Pad so a completely foreground window still has a finite distance field.
    distance = cv2.distanceTransform(
        np.pad(foreground.astype("uint8"), 1), cv2.DIST_L2, 5
    )[1:-1, 1:-1]
    smooth = cv2.GaussianBlur(distance, (0, 0), settings["smoothing_sigma_px"])
    span = 2 * settings["seed_radius_px"] + 1
    maxima = foreground & (smooth == ndi.maximum_filter(smooth, size=span))
    # Ensure every disconnected foreground object has a seed, even if a larger
    # neighbor suppressed its peak. Do not discard fragments before merging.
    connected = np.ones((3, 3), dtype=bool)
    components, n = ndi.label(foreground, structure=connected)
    unseeded = np.ones(n + 1, dtype=bool)
    unseeded[0] = False
    unseeded[components[maxima]] = False
    markers, _ = ndi.label(maxima | unseeded[components], structure=connected)
    return watershed(-smooth, markers, mask=foreground, connectivity=connected)


def _expand_to(source, output, radius, tile, log):
    """Write each core once. A radius-wide halo contains every eligible seed."""
    height, width = source.shape
    dest = tf.memmap(
        output,
        shape=source.shape,
        dtype="uint32",
        photometric="minisblack",
        bigtiff=height * width >= 10**9,
    )
    try:
        for y in range(0, height, tile):
            log("segment", f"Expanding by {radius} px · row {y + 1:,}/{height:,}")
            for x in range(0, width, tile):
                top, left = max(0, y - radius), max(0, x - radius)
                block = source[top : y + tile + radius, left : x + tile + radius]
                target = dest[y : y + tile, x : x + tile]
                if not block.any():
                    target[:] = 0
                    continue
                # EDT ties are resolved by SciPy's feature transform. Reading
                # only the original mask prevents propagation from grown areas.
                distance, nearest = ndi.distance_transform_edt(
                    block == 0, return_indices=True
                )
                core = np.s_[y - top : y - top + tile, x - left : x - left + tile]
                ids = block[nearest[0][core], nearest[1][core]]
                ids[distance[core] > radius] = 0
                target[:] = ids
                del distance, nearest
        dest.flush()
    finally:
        # Release views as well as the memory map before replacing on Windows.
        target = None
        dest._mmap.close()


def expand_labels(path, expansion, log=print, *, tile=768):
    """Replace the nuclear TIFF atomically with a non-overlapping cell proxy."""
    if type(expansion) is not int or not 1 <= expansion <= 100:
        raise ValueError("Choose a whole-number expansion of 1–100 pixels.")
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as tmp:
        output = Path(tmp) / "expanded.tif"
        source = tf.memmap(path, mode="r")
        try:
            _expand_to(source, output, expansion, tile, log)
        finally:
            source._mmap.close()
        output.replace(path)
