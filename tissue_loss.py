"""Compare repeated structural markers for candidate tissue loss on a fixed canvas."""

import argparse
import base64
import csv
import json
import math
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from tiff_storage import mask_map

from registration_qc import _pair, _structure
from segment import sha
from source import save
from virtual import VirtualImage

STEP = 4
BLOCK = 1024
HALO = 36
WINDOW = 17
STATES = ("background", "retained", "candidate", "uncovered", "uncertain")
BACKGROUND, RETAINED, CANDIDATE, UNCOVERED, UNCERTAIN = range(5)
COLORS = np.array(
    [
        [0, 0, 0, 0],
        [0, 0, 0, 0],
        [255, 82, 111, 174],
        [117, 153, 255, 160],
        [255, 190, 71, 146],
    ],
    np.uint8,
)
THRESHOLDS = dict(
    step_px=STEP,
    window_px=WINDOW,
    contrast_fraction=0.06,
    retained_ncc=0.50,
    loss_ncc=0.25,
    loss_relative_contrast=0.20,
    loss_contrast_floor=0.65,
    match_radius_px=128,
    min_match_samples=16,
    uncovered_cell_fraction=0.25,
    candidate_cell_fraction=0.50,
)


def _blocks(w, h, block=BLOCK):
    for y in range(0, h, block):
        for x in range(0, w, block):
            yield (x, y, min(w - x, block), min(h - y, block))


def _coverage(v, ch, rect):
    """Geometric support, distinct from image intensity (zero can be measured)."""
    x, y, w, h = rect
    j, _ = v.channels[ch]
    g = v.groups[j]
    th, tw = g["size"]
    warped = getattr(v, "local_warps", None)
    if warped and warped[j]:
        from local_registration import coordinates

        xs, ys = coordinates(v, j, x, y, w, h)
        inside = (xs >= 0) & (xs <= v.w - 1) & (ys >= 0) & (ys <= v.h - 1)
    else:
        xs = np.arange(x, x + w)[None, :]
        ys = np.arange(y, y + h)[:, None]
        inside = True
    if g.get("kind") == "stitched":
        dy, dx = v.positions[j][0]
        return (
            inside & (xs >= dx) & (xs <= dx + tw - 1) & (ys >= dy) & (ys <= dy + th - 1)
        )
    # Raw field placement uses integer top-lefts after the subpixel resampler.
    pos = np.floor(v.positions[j]).astype(np.int64)
    mask = np.zeros((h, w), bool)
    keep = (
        (pos[:, 0] <= ys.max())
        & (pos[:, 0] + th > ys.min())
        & (pos[:, 1] <= xs.max())
        & (pos[:, 1] + tw > xs.min())
    )
    angle = v.angles[j] if hasattr(v, "angles") else 0
    if angle:
        from virtual import _rotated_weights

        support = _rotated_weights(th, tw, angle) > 0
    for a, b in pos[keep]:
        if angle:
            # Consult the same valid footprint as the virtual mosaic renderer.
            if warped and warped[j]:
                iy, ix = np.rint(ys - a).astype(int), np.rint(xs - b).astype(int)
                hit = (ix >= 0) & (ix < tw) & (iy >= 0) & (iy < th)
                mask[hit] |= support[iy[hit], ix[hit]]
            else:
                l, r = max(x, b), min(x + w, b + tw)
                t, d = max(y, a), min(y + h, a + th)
                mask[t - y : d - y, l - x : r - x] |= support[
                    t - a : d - a, l - b : r - b
                ]
        elif warped and warped[j]:
            mask |= (xs >= b) & (xs <= b + tw - 1) & (ys >= a) & (ys <= a + th - 1)
        else:
            mask[
                max(0, a - y) : min(h, a + th - y), max(0, b - x) : min(w, b + tw - x)
            ] = True
    return mask & inside


def _interior(covered):
    return cv2.erode(covered.astype(np.uint8), np.ones((25, 25), np.uint8)).astype(bool)


def _rms(a):
    return np.sqrt(np.maximum(cv2.blur(a * a, (WINDOW, WINDOW)), 0))


def _partial(v, ch):
    """Detect cropped or incomplete acquisitions even without an explicit seed."""
    j = v.channels[ch][0]
    if v.meta["alignment"][j].get("origin_yx") is not None:
        return True
    g = v.groups[j]
    canvas = np.array([v.h, v.w])
    if g.get("kind") == "stitched":
        return bool(np.any(g["size"] < canvas))
    if g.get("rc") and np.prod(np.ptp(g["rc"], axis=0) + 1) > len(g["rc"]):
        return True
    # A full nominal grid can differ slightly after subpixel tile refinement.
    extent = np.ptp(v.positions[j], axis=0) + g["size"]
    return bool(np.any(extent + STEP < canvas))


def _calibrate(v, ch):
    """Independent gain and noise estimates using at most 100 stratified patches."""
    size = 224

    def locations(n):
        count = min(10, math.ceil(n / size))
        return [
            max(0, min(n - size, round((i + 0.5) * n / count - size / 2)))
            for i in range(count)
        ]

    patches = []
    noises = []
    # Sample small incoming crops within their acquisition footprint. Full-canvas
    # stratification could miss a valid ROI completely on a whole slide.
    j = v.channels[ch][0]
    top, left, bottom, right = 0, 0, v.h, v.w
    if _partial(v, ch) and not v.local_warps[j]:
        top, left = np.maximum(0, np.floor(v.positions[j].min(axis=0))).astype(int)
        bottom, right = np.minimum(
            [v.h, v.w], np.ceil(v.positions[j].max(axis=0) + v.groups[j]["size"])
        ).astype(int)
    for yy in locations(bottom - top):
        y = max(0, min(top + yy, v.h - size))
        for xx in locations(right - left):
            x = max(0, min(left + xx, v.w - size))
            rect = (x, y, min(v.w, size), min(v.h, size))
            valid = _interior(_coverage(v, ch, rect))
            if not valid.any():
                continue
            a = v.read(ch, *rect).astype(np.float32)
            s = _rms(_structure(a))[::STEP, ::STEP]
            patches.append(s[valid[::STEP, ::STEP]])
            # Diagonal Haar detail attenuates smooth structure. Median absolute
            # deviation estimates native noise for a roughly Gaussian background.
            z = (a[1:, 1:] + a[:-1, :-1] - a[:-1, 1:] - a[1:, :-1]) * 0.5
            noises.append(np.abs(z[::STEP, ::STEP])[valid[1::STEP, 1::STEP]])
    scale = (
        float(np.percentile(np.concatenate(patches), 99))
        if patches and any(p.size for p in patches)
        else 0.0
    )
    noise = (
        float(np.median(np.concatenate(noises)) / 0.67449)
        if noises and any(p.size for p in noises)
        else 0.0
    )
    threshold = max(1.0, noise * 0.85, scale * THRESHOLDS["contrast_fraction"])
    return dict(
        scale=scale, noise=noise, threshold=threshold, usable=scale >= threshold * 1.5
    )


def _classify(v, ref, mov, rect, cal):
    x, y, w, h = rect
    xx, yy = max(0, x - HALO), max(0, y - HALO)
    ext = (xx, yy, min(v.w, x + w + HALO) - xx, min(v.h, y + h + HALO) - yy)
    # One centre sample per bin, clamped for partial bins on the last row/column.
    ix = np.minimum(np.arange(0, w, STEP) + STEP // 2, w - 1) + x - xx
    iy = np.minimum(np.arange(0, h, STEP) + STEP // 2, h - 1) + y - yy
    at = np.ix_(iy, ix)
    ca, cb = cal
    cover = _coverage(v, ref, ext)
    valid = _interior(cover)[at]
    a = _structure(v.read(ref, *ext))
    sa = _rms(a)[at]
    active = valid & (sa >= ca["threshold"])
    result = np.zeros(active.shape, np.uint8)
    if not active.any():
        return result
    cover = _coverage(v, mov, ext)
    result[active] = UNCOVERED
    result[active & cover[at]] = UNCERTAIN
    valid = active & _interior(cover)[at]
    if not valid.any() or not (ca["usable"] and cb["usable"]):
        return result
    b = _structure(v.read(mov, *ext))
    strength = _rms(b)
    sb = strength[at]
    cross = cv2.blur(a * b, (WINDOW, WINDOW))[at]
    # Round-off from Gaussian filtering can leave a small DC residue on
    # constant patches. Avoid assigning that residue a correlation score.
    ncc = np.zeros_like(cross)
    np.divide(cross, sa * sb, out=ncc, where=(sa >= 0.125) & (sb >= 0.125))
    matched = valid & (sb >= cb["threshold"]) & (ncc >= THRESHOLDS["retained_ncc"])
    result[matched] = RETAINED
    # Require weak moving texture even within four pixels. A small shift,
    # a dim but correlated nucleus, or a poor match alone cannot imply loss.
    nearby = cv2.dilate(strength, np.ones((9, 9), np.uint8))[at]
    missing = (
        valid
        & (ncc < THRESHOLDS["loss_ncc"])
        & (nearby < cb["threshold"] * THRESHOLDS["loss_contrast_floor"])
        & (
            nearby * ca["scale"]
            < sa * cb["scale"] * THRESHOLDS["loss_relative_contrast"]
        )
    )
    result[missing] = CANDIDATE
    return result


def _summarize(grid, stage, v):
    # Retained support never changes in this pass. A large blank or badly
    # aligned area without nearby matches remains indeterminate.
    margin = THRESHOLDS["match_radius_px"] // STEP
    total = np.zeros(len(STATES), np.int64)
    rows = 0
    with (stage / "regions.csv").open("x", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["x", "y", "w", "h", *STATES])
        h, w = grid.shape
        for x, y, width, height in _blocks(w, h, 128):
            block = grid[y : y + height, x : x + width]
            if np.any(block == CANDIDATE):
                xx, yy = max(0, x - margin), max(0, y - margin)
                area = grid[yy : y + height + margin, xx : x + width + margin]
                near = cv2.boxFilter(
                    (area == RETAINED).astype(np.uint8),
                    cv2.CV_32S,
                    (margin * 2 + 1, margin * 2 + 1),
                    normalize=False,
                    borderType=cv2.BORDER_CONSTANT,
                )
                local = near[y - yy : y - yy + height, x - xx : x - xx + width]
                block[
                    (block == CANDIDATE) & (local < THRESHOLDS["min_match_samples"])
                ] = UNCERTAIN
            counts = np.bincount(block.ravel(), minlength=len(STATES))
            total += counts
            rows += 1
            writer.writerow(
                [
                    x * STEP,
                    y * STEP,
                    min(width * STEP, v.w - x * STEP),
                    min(height * STEP, v.h - y * STEP),
                    *counts,
                ]
            )
    return dict(zip(STATES, total.tolist())), rows


def _cells(labels, grid, stage, v, strict_channel=None):
    mask = mask_map(labels)
    try:
        if mask.shape != (v.h, v.w) or mask.dtype.kind != "u":
            raise ValueError("Use an unsigned native-size label TIFF.")
        n = int(mask.max())
        if not 0 < n <= np.count_nonzero(mask):
            raise ValueError("Expected nonempty consecutive cell IDs.")
        # Account for every labeled pixel, including IDs crossing block boundaries.
        counts = np.zeros((n + 1, len(STATES)), dtype=np.int64)
        for x, y, w, h in _blocks(v.w, v.h):
            a = mask[y : y + h, x : x + w]
            positive = a > 0
            if not positive.any():
                continue
            codes = grid[
                (np.arange(y, y + h) // STEP)[:, None],
                (np.arange(x, x + w) // STEP)[None, :],
            ]
            if strict_channel is not None:
                # Geometry is computed at native resolution, independently of
                # marker intensity and the sampling stride of the loss map.
                covered = _coverage(v, strict_channel, (x, y, w, h))
                codes[~covered] = UNCOVERED
                codes[covered & (codes == UNCOVERED)] = UNCERTAIN
            labels_in_block = a[positive].astype(np.int64)
            ids, frequencies = np.unique(
                labels_in_block * len(STATES) + codes[positive], return_counts=True
            )
            counts.reshape(-1)[ids] += frequencies
    finally:
        mask._mmap.close()
    overall = dict.fromkeys(STATES, 0)
    with (stage / "cells.csv").open("x", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "CellID",
                "status",
                "candidate_fraction",
                "uncovered_fraction",
                "uncertain_fraction",
                "retained_fraction",
            ]
        )
        for i, values in enumerate(counts[1:], 1):
            if not values.any():
                raise ValueError("Expected consecutive positive CellIDs in the mask.")
            bg, keep, loss, absent, unsure = values / values.sum()
            if bg == 1:
                status = "background"
            elif (strict_channel is not None and absent > 0) or absent >= THRESHOLDS[
                "uncovered_cell_fraction"
            ]:
                status = "uncovered"
            elif loss >= THRESHOLDS["candidate_cell_fraction"]:
                status = "candidate"
            elif keep >= 0.5 and absent + loss + unsure < 0.25:
                status = "retained"
            else:
                status = "uncertain"
            overall[status] += 1
            writer.writerow(
                [i, status, *[round(z, 6) for z in [loss, absent, unsure, keep]]]
            )
    return overall


def detect(v, reference, moving, output, labels=None, log=print):
    """Atomically publish paired-marker QC in a new folder. Never edit images or data."""
    _pair(v, reference, moving)
    if min(v.h, v.w) < 32:
        raise ValueError(
            "Tissue review requires images at least 32 pixels on both axes."
        )
    v.verify()
    target = Path(output).expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new output folder for tissue loss review.")
    project_sha = sha(v.folder / "project.json")
    if json.loads((v.folder / "project.json").read_text(encoding="utf8")) != v.meta:
        raise ValueError("The assembly changed. Reopen the project.")
    labels = Path(labels) if labels is not None else None
    mask_sha = sha(labels) if labels else None
    target.parent.mkdir(exist_ok=True, parents=True)
    stage = Path(tempfile.mkdtemp(dir=target.parent, prefix="." + target.name + "-"))
    try:
        strict = _partial(v, moving) or v.channels[reference][0] != 0
        log("loss", "Calibrating repeated structural markers")
        cal = [_calibrate(v, ch) for ch in (reference, moving)]
        warnings = []
        if not cal[0]["usable"]:
            warnings.append(
                "Insufficient reference contrast. Review the selected marker."
            )
        if not cal[1]["usable"] or cal[1]["scale"] < 0.01 * cal[0]["scale"]:
            warnings.append(
                "Very weak moving contrast. Loss and retention are indeterminate."
            )
            cal[1]["usable"] = False
        shape = (math.ceil(v.h / STEP), math.ceil(v.w / STEP))
        grid = np.lib.format.open_memmap(
            stage / "loss.npy", mode="w+", dtype=np.uint8, shape=shape
        )
        try:
            total = math.ceil(v.h / BLOCK) * math.ceil(v.w / BLOCK)
            for i, rect in enumerate(_blocks(v.w, v.h), 1):
                log("loss", f"Comparing marker regions {i}/{total}")
                x, y, _, _ = rect
                block = _classify(v, reference, moving, rect, cal)
                row, col = y // STEP, x // STEP
                grid[row : row + block.shape[0], col : col + block.shape[1]] = block
            counts, num_regions = _summarize(grid, stage, v)
            cells = {}
            if labels:
                log("loss", "Mapping tissue support to the label mask")
                cells = _cells(
                    labels, grid, stage, v, strict_channel=moving if strict else None
                )
                if strict and cells.get("uncovered"):
                    warnings.append(
                        f"{v.names[moving]} · cells with any pixels outside the acquisition are flagged as uncovered."
                    )
            grid.flush()
        finally:
            grid._mmap.close()
        tissue = sum(counts.values()) - counts["background"]
        fractions = {k: counts[k] / max(1, tissue) for k in STATES[1:]}
        if not tissue:
            warnings.append(
                "No supported reference tissue. No fraction can be interpreted."
            )
        elif fractions["uncertain"] > 0.5:
            warnings.append(
                "Over half of reference support is uncertain. Check registration and marker signal."
            )
        data = dict(
            version="1.6.0",
            coverage_mode="all_pixels" if strict else "reference_samples",
            reference=reference,
            moving=moving,
            reference_name=v.names[reference],
            moving_name=v.names[moving],
            shape_yx=[v.h, v.w],
            step=STEP,
            project_sha256=project_sha,
            labels_sha256=mask_sha,
            counts=counts,
            fractions=fractions,
            cell_counts=cells,
            reference_samples=tissue,
            calibration=cal,
            thresholds={
                **THRESHOLDS,
                "uncovered_cell_fraction": 0.0,
                "uncovered_comparison": "greater_than",
            }
            if strict
            else THRESHOLDS,
            warnings=warnings,
            region_count=num_regions,
            map="loss.npy",
            regions="regions.csv",
            cells="cells.csv" if labels else None,
        )
        v.verify()
        if (
            project_sha != sha(v.folder / "project.json")
            or labels
            and sha(labels) != mask_sha
        ):
            raise ValueError("Project or labels changed while checking tissue.")
        save(stage / "loss.json", data)
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)
        return data
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def overlay(folder, rect, width, height):
    """Base64 PNG for a native rectangle, nearest-neighbour bins and transparent background."""
    path = Path(folder)
    info = json.loads((path / "loss.json").read_text(encoding="utf8"))
    h, w = info["shape_yx"]
    if (
        not isinstance(rect, (tuple, list))
        or len(rect) != 4
        or any(type(x) != int for x in (width, height, *rect))
        or min(width, height, *rect[2:]) < 1
        or width * height > 18_000_000
    ):
        raise ValueError("Use a finite, positive overlay size.")
    x, y, rw, rh = rect
    if x < 0 or y < 0 or x + rw > w or y + rh > h:
        raise ValueError("Overlay lies outside the slide.")
    grid = np.load(path / "loss.npy", allow_pickle=False, mmap_mode="r")
    try:
        if (
            info["step"] != STEP
            or grid.dtype != np.uint8
            or grid.shape != (math.ceil(h / STEP), math.ceil(w / STEP))
        ):
            raise ValueError("Unexpected tissue loss map.")
        xs = (x + np.floor((np.arange(width) + 0.5) * rw / width).astype(int)) // STEP
        ys = (y + np.floor((np.arange(height) + 0.5) * rh / height).astype(int)) // STEP
        codes = grid[ys[:, None], xs[None, :]]
        image = cv2.cvtColor(COLORS[codes], cv2.COLOR_RGBA2BGRA)
        ok, buf = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("Could not encode tissue loss overlay.")
        return base64.b64encode(buf).decode("ascii")
    finally:
        grid._mmap.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("reference", type=int)
    parser.add_argument("moving", type=int)
    parser.add_argument("output")
    parser.add_argument("--labels")
    parser.add_argument("--device", choices=["cpu", "cuda"])
    args = parser.parse_args()
    v = VirtualImage(args.project, device=args.device)
    print(
        json.dumps(
            detect(v, args.reference, args.moving, args.output, args.labels), indent=2
        )
    )
