"""Bounded rotation check inspired by Yu-An Chen's ASHLAR orion align_cycles.

Angles here are corrections in degrees, positive counterclockwise in the image.
Use existing thumbnails for candidate selection, then track sparse features
instead of building polar FFTs for every overlap.
"""

import math
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

MAX_TILES = 7
CORNER_PX = 0.1
MAX_ANGLE = 5.0


def rotate(image, angle, frac=(0, 0), *, border=cv2.BORDER_CONSTANT):
    h, w = image.shape
    matrix = cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), angle, 1)
    matrix[:, 2] += frac[::-1]
    return cv2.warpAffine(image, matrix, (w, h), borderMode=border)


def centers(layer, angle, offset):
    """Rotate field centers around the same pivot as the moving thumbnail."""
    reader = layer.reader
    scale = layer.reference_aligner.reader.thumbnail_scale
    pivot = reader.metadata.origin + (np.array(reader.thumbnail.shape) - 1) / (
        2 * scale
    )
    half = (layer.metadata.size - 1) / 2
    c = layer.metadata.positions + half - pivot
    co, si = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    return c @ np.array([[co, si], [-si, co]]) + pivot - half + offset


def _gray(a):
    sample = a[::4, ::4]
    lo, hi = np.percentile(sample, (1, 99.8))
    if hi <= lo:
        return None
    # Match Yu-An's fixed, light pre-smoothing independently of shift filtering.
    x = cv2.GaussianBlur(a, (5, 5), 1)
    return np.clip((x.astype("f") - lo) * (255 / (hi - lo)), 0, 255).astype("u1")


def estimate(fixed, moving, initial_yx=(0, 0)):
    """Robust moving-to-fixed rigid angle from spatially distributed tracks."""
    h, w = moving.shape
    if min(h, w) < 96 or fixed.shape != moving.shape:
        return None
    scale = min(1.0, 1024 / max(h, w))
    if min(h, w) * scale < 32:
        return None
    if scale < 1:

        def small(a):
            return cv2.resize(a, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

        fixed, moving = small(fixed), small(moving)
    a, b = _gray(fixed), _gray(moving)
    if a is None or b is None:
        return None
    points = cv2.goodFeaturesToTrack(b, 240, 0.015, max(6, min(b.shape) / 32))
    if points is None or len(points) < 12:
        return None
    guess = points + np.asarray(initial_yx[::-1], np.float32) * scale
    tracks, valid, err = cv2.calcOpticalFlowPyrLK(
        b,
        a,
        points,
        guess,
        flags=cv2.OPTFLOW_USE_INITIAL_FLOW,
        maxLevel=3,
        winSize=(21, 21),
    )
    keep = (valid.ravel() != 0) & (err.ravel() < 32)
    p, q = points[keep, 0], tracks[keep, 0]
    if len(p) < 12:
        return None
    mat, inliers = cv2.estimateAffinePartial2D(p, q, ransacReprojThreshold=1.5)
    if mat is None or not np.isfinite(mat).all():
        return None
    good = p[inliers.ravel().astype(bool)]
    if len(good) < max(12, len(p) * 0.5) or np.linalg.norm(
        np.ptp(good, axis=0)
    ) < 0.35 * max(b.shape):
        return None
    if abs(np.linalg.norm(mat[0, :2]) - 1) > 0.015:
        return None
    return math.degrees(math.atan2(mat[0, 1], mat[0, 0]))


def candidates(layer):
    """Rank thumbnail footprints by mean Laplacian energy without rereading tiles."""
    r = layer.reader
    scale = layer.reference_aligner.reader.thumbnail_scale
    image = r.thumbnail
    if max(image.shape) > 2048 and min(image.shape) * 2048 / max(image.shape) >= 1:
        ratio = 2048 / max(image.shape)
        image = cv2.resize(
            image, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA
        )
        scale *= ratio
    energy = cv2.Laplacian(image.astype("f"), cv2.CV_32F) ** 2
    sums = cv2.integral(energy)
    h, w = np.maximum(1, np.rint(r.metadata.size * scale).astype(int))
    y, x = np.rint((r.metadata.positions - r.metadata.origin) * scale).astype(int).T
    y = np.clip(y, 0, energy.shape[0] - 1)
    x = np.clip(x, 0, energy.shape[1] - 1)
    bottom, right = (
        np.minimum(y + h, energy.shape[0]),
        np.minimum(x + w, energy.shape[1]),
    )
    score = sums[bottom, right] - sums[y, right] - sums[bottom, x] + sums[y, x]
    return np.argsort(-score, kind="stable")[:MAX_TILES]


def check(layer):
    """Measure before resampling. Keep the original geometry on uncertain evidence."""
    ref = layer.reference_aligner.reader
    mov = layer.reader
    shift = (
        layer.cycle_offset + mov.metadata.origin - ref.metadata.origin
    ) * ref.thumbnail_scale
    coarse = estimate(ref.thumbnail, mov.thumbnail, shift)
    result = {
        "coarse_deg": coarse,
        "angle_deg": None,
        "applied_deg": 0.0,
        "sampled": 0,
        "valid": 0,
        "status": "inconclusive",
    }
    # Seed pairing for refinement only. The caller restores the nominal pairs.
    if coarse is not None and abs(coarse) < MAX_ANGLE:
        layer.pair(centers(layer, coarse, layer.cycle_offset))
    ids = candidates(layer)
    result["sampled"] = len(ids)

    def refine(i):
        _, a, b = layer.overlap(int(i))
        return estimate(a, b)

    with ThreadPoolExecutor(min(layer.workers, 2)) as pool:
        angles = [a for a in pool.map(refine, ids) if a is not None]
    result.update(valid=len(angles), estimates_deg=angles)
    if len(angles) < 3:
        return result
    angle = float(np.median(angles))
    mad = float(np.median(np.abs(np.asarray(angles) - angle)))
    radius = 0.5 * float(np.hypot(*layer.metadata.size))
    displacement = radius * abs(math.radians(angle))
    result.update(angle_deg=angle, mad_deg=mad, corner_px=displacement)
    if abs(angle) >= MAX_ANGLE or (coarse is not None and abs(coarse - angle) > 0.2):
        return result
    if mad > max(0.03, 0.15 * abs(angle)):
        return result
    if displacement < CORNER_PX:
        result["status"] = "negligible"
    elif (
        abs(angle) > 2 * mad
        and sum(abs(a - angle) < max(0.02, 0.2 * abs(angle)) for a in angles) >= 3
    ):
        result["status"] = "detected"
    return result
