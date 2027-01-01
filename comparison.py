"""Compare disposable native-resolution segmentation previews on shared crops.

Foreground Dice measures overlap, not instance matching or biological accuracy.
A failed run has no valid mask. Two empty masks have undefined Dice.
"""

import base64
import io
import itertools
import tempfile
import time
from pathlib import Path

import numpy as np
import tifffile as tf
from PIL import Image
from scipy.ndimage import maximum_filter, minimum_filter

from preview import Crop
from segment import segment
from virtual import display

_MODELS = ("nuclei", "cyto3", "watershed", "custom", "mesmer", "unmicst")
_BOUNDS = {
    "diameter": (5, 100),
    "tile": (256, 2048),
    "halo": (16, 256),
    "flow": (0, 2),
    "prob": (-10, 10),
    "min_size": (1, 2000),
    "expansion": (0, 100),
}


def _validate(v, points, candidates):
    if not isinstance(points, list) or not 1 <= len(points) <= 6:
        raise ValueError("Select one to six preview centers.")
    for point in points:
        if (
            not isinstance(point, (list, tuple))
            or len(point) != 2
            or any(
                type(p) not in (int, float) or not 0 <= p < n
                for p, n in zip(point, (v.w, v.h))
            )
        ):
            raise ValueError("Use finite x, y preview centers inside the image.")
    if not isinstance(candidates, list) or not 2 <= len(candidates) <= 4:
        raise ValueError("Compare two to four segmentation settings.")
    allowed = {"model", "channel", "secondary", "device", *_BOUNDS}
    for i, opts in enumerate(candidates, 1):
        if not isinstance(opts, dict) or set(opts) - allowed:
            raise ValueError(f"Invalid segmentation settings for candidate {i}.")
        model = opts.get("model", "nuclei")
        if model not in _MODELS or opts.get("device", "cpu") not in ("cpu", "cuda"):
            raise ValueError(f"Invalid model or device for candidate {i}.")
        channel, secondary = opts.get("channel", 0), opts.get("secondary")
        channels = [channel] if secondary is None else [channel, secondary]
        if (
            any(type(c) is not int or not 0 <= c < len(v.names) for c in channels)
            or channel == secondary
        ):
            raise ValueError(f"Invalid input markers for candidate {i}.")
        for key, (lo, hi) in _BOUNDS.items():
            if key not in opts:
                continue
            value = opts[key]
            types = (int, float) if key in ("diameter", "flow", "prob") else (int,)
            if type(value) not in types or not lo <= value <= hi:
                raise ValueError(f"Invalid {key} for candidate {i}. Use {lo}–{hi}.")


def _overlay(gray, labels):
    # One display range per input marker and crop, independent of model
    # normalization. Include boundaries between touching labels.
    rgb = np.stack((gray // 2, gray * 0.8, gray), axis=-1).astype(np.uint8)
    outline = (labels > 0) & (
        minimum_filter(labels, 3, mode="constant")
        != maximum_filter(labels, 3, mode="constant")
    )
    rgb[outline] = (255, 240, 98)
    stream = io.BytesIO()
    Image.fromarray(rgb).save(stream, format="PNG")
    return base64.b64encode(stream.getvalue()).decode("ascii")


def _predict(crop, folder, options, log):
    shape = (crop.h, crop.w)
    try:
        segment(crop, folder, log=log, **options)
    except ValueError as exc:
        if "no objects" not in str(exc).casefold():
            raise
        return np.zeros(shape, dtype=np.uint32)
    labels = tf.imread(folder / "labels.tif")
    if labels.shape != shape or labels.dtype.kind not in "iu" or labels.min() < 0:
        raise ValueError("Invalid segmentation mask for this crop.")
    return labels


def _pairs(masks):
    results = []
    for a, b in itertools.combinations(range(len(masks)), 2):
        left, right = masks[a], masks[b]
        dice = None
        if left is not None and right is not None:
            denominator = np.count_nonzero(left) + np.count_nonzero(right)
            if denominator:
                dice = 2 * np.count_nonzero(left & right) / denominator
        results.append({"a": a, "b": b, "dice": dice})
    return results


def compare(v, points, candidates, log=print):
    """Return ordered previews, timings and pairwise binary foreground agreements."""
    _validate(v, points, candidates)
    v.verify()
    regions = []
    with tempfile.TemporaryDirectory(prefix="mosaic-compare-") as tmp:
        for i, (x, y) in enumerate(points):
            crop = Crop(v, x, y)
            rect = [crop.x, crop.y, crop.w, crop.h]
            images, masks, results = {}, [], []
            for j, options in enumerate(candidates):
                log(
                    "segment",
                    f"Region {i + 1}/{len(points)} · candidate {j + 1}/{len(candidates)}",
                )
                channel = options.get("channel", 0)
                start = time.perf_counter()
                try:
                    labels = _predict(crop, Path(tmp) / f"{i}-{j}", options, log)
                    elapsed = time.perf_counter() - start
                    if channel not in images:
                        image = crop.read(channel, 0, 0, crop.w, crop.h)
                        images[channel] = display(image)[0]
                    foreground = labels > 0
                    result = {
                        "data": _overlay(images[channel], labels),
                        "objects": int(np.count_nonzero(np.unique(labels))),
                        "coverage": float(foreground.mean()),
                        "seconds": elapsed,
                        "error": "",
                    }
                except Exception as exc:  # noqa: BLE001 - isolate optional model failures
                    # Keep the comparison useful if e.g. optional weights
                    # are absent. Failed runs must never score as empty masks.
                    foreground = None
                    result = {
                        "data": "",
                        "objects": 0,
                        "coverage": 0.0,
                        "seconds": time.perf_counter() - start,
                        "error": str(exc) or type(exc).__name__,
                    }
                masks.append(foreground)
                results.append(result)
            regions.append({"rect": rect, "results": results, "pairs": _pairs(masks)})
    v.verify()
    return {"regions": regions}
