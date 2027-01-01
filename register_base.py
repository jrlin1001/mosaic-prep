"""Match incoming raw anchor fields against a registered virtual marker."""

import shutil
import time
from contextlib import closing
from itertools import islice

import cv2
import numpy as np
import tifffile as tf

from accelerate import match_patch, match_patches, require_device
from pixels import plane, profile
from prep_io import ordered_map, read_workers
from source import save, stamp
from stitched import check_names


def highpass(a):
    f = a.astype(np.float32)
    return cv2.GaussianBlur(f, (0, 0), 1) - cv2.GaussianBlur(f, (0, 0), 5)


def peak(a, b):
    scores = cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)
    _, s, _, (x, y) = cv2.minMaxLoc(scores)
    p = np.array([y, x], float)
    if y == 0 or x == 0 or y == len(scores) - 1 or x == scores.shape[1] - 1:
        return p, 0.0
    for k, row in enumerate((scores[:, x], scores[y])):
        i = int(p[k])
        lo, mid, hi = map(float, row[i - 1 : i + 2])
        den = 2 * mid - lo - hi
        if den > 0:
            p[k] += 0.5 * (hi - lo) / den
    return p, s


def _prepare(v, g, i, center, anchor, reference_channel=None):
    # Discard the outer margin to avoid seams and uncovered border pixels.
    raw = plane(g, i, anchor)
    h, w = raw.shape
    margin = max(4, min(h, w) // 12)
    if min(h, w) < 48:
        raise ValueError(
            "Registration requires fields at least 48 pixels wide and high."
        )
    r = max(24, round(max(h, w) * 0.20))
    y, x = np.rint(center).astype(int) - r
    l, t = max(x, 0), max(y, 0)
    right, bottom = min(v.w, x + w + 2 * r), min(v.h, y + h + 2 * r)
    if right <= l or bottom <= t:
        return None
    patch = np.zeros((h + 2 * r, w + 2 * r), raw.dtype)
    for py in range(t, bottom, 2048):
        for px in range(l, right, 2048):
            block = v.read(
                v.settings["anchor"]
                if reference_channel is None
                else reference_channel,
                px,
                py,
                min(2048, right - px),
                min(2048, bottom - py),
            )
            patch[py - y : py - y + len(block), px - x : px - x + block.shape[1]] = (
                block
            )
    return patch, raw, margin, y, x


def match(v, g, i, center, anchor, device="cpu", reference_channel=None):
    pair = _prepare(v, g, i, center, anchor, reference_channel)
    if pair is None:
        return center, 0.0
    patch, raw, margin, y, x = pair
    h, w = raw.shape
    if device == "cuda":
        p, score = match_patch(patch, raw, margin, device)
        return (p + [y, x], score) if score > 0 else (center, 0.0)
    a = highpass(patch)
    b = highpass(raw)[margin:-margin, margin:-margin]
    if b.std() < 0.01:
        return center, 0.0
    step = 4 if min(h, w) >= 512 else 1
    if step > 1:

        def small(z):
            return cv2.blur(z, (step, step))[::step, ::step]

        coarse, _ = peak(small(a), small(b))
        iy, ix = np.maximum(0, np.rint(coarse * step).astype(int) - 8)
        a = a[iy : iy + len(b) + 16, ix : ix + b.shape[1] + 16]
        y += iy
        x += ix
    if np.any(np.array(a.shape) < np.array(b.shape)):
        return center, 0.0
    p, score = peak(a, b)
    return p + [y, x] - margin, score


def _limits(v, g, device, batch_size, io_workers):
    """Limit simultaneous fields both before reads and during device processing."""
    if batch_size is not None and (
        type(batch_size) is not int or not 1 <= batch_size <= 8
    ):
        raise ValueError("Use 1–8 fields per CUDA batch.")
    if io_workers is not None and (
        type(io_workers) is not int or not 1 <= io_workers <= 4
    ):
        raise ValueError("Use 1–4 registration readers.")
    h, w = g["size"]
    r = max(24, round(max(h, w) * 0.2))
    pixels = h * w + (h + 2 * r) * (w + 2 * r)
    readers = min(
        io_workers or read_workers(v.settings), max(1, (256 << 20) // (pixels * 16))
    )
    batch = 1
    if device == "cuda":
        import torch

        # Estimate bandpass, FFT and workspace storage, leave space for other
        # tensors. Never retry a failed device operation on CPU.
        free, _ = torch.cuda.mem_get_info()
        budget = min(768 << 20, free // 3)
        batch = min(batch_size or 4, max(1, budget // (40 * pixels)))
    return batch, readers


def _batch_matches(pairs, centers, sizes, device="cuda"):
    """Restore acquisition order including fields outside the reference."""
    result = [(p, 0.0) for p in centers]
    keep = [i for i, pair in enumerate(pairs) if pair is not None]
    if keep:
        patches, raws, margins, ys, xs = zip(*(pairs[i] for i in keep))
        values = match_patches(patches, raws, margins[0], device)
        sizes.append(len(keep))
        for i, row, y, x in zip(keep, values, ys, xs, strict=True):
            if row[2] > 0:
                result[i] = (row[:2] + [y, x], float(row[2]))
    return result


def register(
    v,
    g,
    anchor,
    overlap,
    log,
    device="cpu",
    *,
    batch_size=None,
    io_workers=None,
    reference_channel=None,
    origin_yx=None,
):
    nominal = (
        np.array(g["stage"]) / v.settings["pixel"]
        if g["stage"]
        else np.array(g["rc"]) * np.rint(np.array(g["size"]) * (1 - overlap / 100))
    )
    nominal -= nominal.min(axis=0)
    from registration_qc import estimate_origin

    extent = nominal.max(axis=0) + g["size"]
    seed = estimate_origin(v, origin_yx, extent) if origin_yx is not None else None
    center = nominal + ((np.array([v.h, v.w]) - extent) / 2 if seed is None else seed)
    positions = []
    scores = []
    require_device(device)
    batch, readers = _limits(v, g, device, batch_size, io_workers)
    readers = min(readers, len(center))
    batch = min(batch, len(center))
    sizes = []

    def process(i):
        # Each worker opens independent raw and stitched TIFF handles. CUDA
        # processing stays on the consumer thread.
        if device == "cuda":
            return _prepare(v, g, i, center[i], anchor, reference_channel)
        return match(v, g, i, center[i], anchor, device, reference_channel)

    with closing(
        ordered_map(process, range(len(center)), workers=readers, depth=readers)
    ) as items:
        for start in range(0, len(center), batch):
            log(
                "align",
                f"{g['names'][anchor]} · field {min(start + batch, len(center))}/{len(center)}",
            )
            group = list(islice(items, batch))
            if device == "cuda":
                group = _batch_matches(group, center[start : start + batch], sizes)
            for q, s in group:
                positions.append(q)
                scores.append(s)
    pos = np.array(positions)
    good = np.array(scores) >= 0.20
    if good.sum() < max(1, np.ceil(0.5 * len(good))):
        raise ValueError(
            f"Only {good.sum()}/{len(good)} fields matched. Check the common marker, stage orientation, coverage and calibration."
        )
    X = np.c_[nominal, np.ones(len(center))]
    for _ in range(3):
        pred = X @ np.linalg.lstsq(X[good], pos[good], rcond=None)[0]
        residual = np.linalg.norm(pred - pos, axis=1)
        ok = good & (residual <= max(12, 4 * np.median(residual[good])))
        if np.array_equal(ok, good):
            break
        good = ok
    if not good.all():
        if good.sum() < max(3, np.ceil(0.5 * len(good))) or np.linalg.matrix_rank(
            X[good]
        ) != np.linalg.matrix_rank(X):
            raise ValueError("Too few reliable matches to estimate missing positions.")
        pred = X @ np.linalg.lstsq(X[good], pos[good], rcond=None)[0]
        pos[~good] = pred[~good]
        log(
            "warning",
            f"{g['names'][anchor]} · {(~good).sum()} field(s) estimated from stage geometry. Inspect before analysis.",
        )
    if (np.abs(pos - center) > np.maximum(np.array(g["size"]) * 0.28, 32)).any():
        raise ValueError("Large stage discrepancy. Check coverage and calibration.")
    return dict(
        positions_yx=pos.tolist(),
        anchor=anchor,
        ncc=scores,
        reference_channel=v.settings["anchor"]
        if reference_channel is None
        else reference_channel,
        origin_yx=seed.tolist() if seed is not None else None,
        estimated=np.flatnonzero(~good).tolist(),
        method="stitched-ncc",
        batch_size=batch,
        batch_sizes=sizes,
        io_workers=readers,
        device=device,
    )


def extend(
    v,
    src,
    folder,
    names,
    log,
    moving_anchor=0,
    correction="auto",
    overlap=10,
    device=None,
    fit_dark=False,
    reference_channel=None,
    origin_yx=None,
):
    from project import overview, new_groups

    v.verify()
    device = require_device(
        v.settings.get("device", "cpu") if device is None else device
    )
    t = time.perf_counter()
    added = new_groups(src, v)
    if names is None:
        names = overview(src, v)["names"]
    check_names(v.names + names, len(v.names) + sum(len(g["names"]) for g in added))
    if correction not in ("auto", "supplied", "fit", "none") or not 1 <= overlap <= 45:
        raise ValueError("Invalid correction or overlap.")
    if type(fit_dark) is not bool or (fit_dark and correction != "fit"):
        raise ValueError("Dark-field fitting requires BaSiCPy fit mode on raw tiles.")
    allgroups = v.groups + added
    files = stamp(allgroups)
    used = set()
    from pathlib import Path

    for g in allgroups:
        for f in set(g["files"]):
            stat = Path(f).stat()
            index = stat.st_dev, stat.st_ino
            if index in used:
                raise ValueError("Cycle already included.")
            used.add(index)
    warnings = list(v.meta["warnings"])

    def emit(step, message):
        if step == "warning":
            warnings.append(message)
        log(step, message)

    folder.mkdir(parents=True)
    audit = list(v.meta["alignment"])
    for source in v.folder.glob("flat_*.tif"):
        shutil.copy2(source, folder / source.name)
    offset = 0
    for j, g in enumerate(added, len(v.groups)):
        if not g["stage"] and "rc" not in g:
            raise ValueError(
                "Supply new raw multi-field OME cycles or rXX_cYY grid tiles."
            )
        if g["dtype"] != v.dtype.name or (
            g["pixel"] and abs(g["pixel"] - v.settings["pixel"]) > 0.0001
        ):
            raise ValueError("Match reference bit depth and calibration.")
        if not g["pixel"]:
            emit(
                "warning",
                "Missing tile spacing metadata. Assuming the reference pixel size.",
            )
        if type(moving_anchor) is not int or not 0 <= moving_anchor < len(g["names"]):
            raise ValueError("Check the alignment channel for incoming cycles.")
        n = len(g["names"])
        g["names"] = names[offset : offset + n]
        offset += n
        supplied = "ffp" in g and "dfp" in g
        mode = (
            ("supplied" if supplied else "none") if correction == "auto" else correction
        )
        if mode == "none" and correction == "auto":
            emit(
                "warning",
                g["names"][0]
                + ": no paired illumination profiles. Added without correction.",
            )
        g.update(correction=mode, overlap=overlap)
        if mode == "supplied":
            if not supplied:
                raise ValueError("Missing supplied illumination profiles.")
            for c in range(n):
                if profile(g["ffp"], c, g["size"]).min() <= 0:
                    raise ValueError("Invalid flat field.")
                profile(g["dfp"], c, g["size"])
        if mode == "fit":
            from stitch import DARK_WARNING, fit_profile

            g["fit_dark"] = fit_dark
            if fit_dark and DARK_WARNING not in warnings:
                emit("warning", DARK_WARNING)
            for c in range(n):
                emit("correct", g["names"][c])
                base = f"flat_{j + 1:02d}_{c + 1:02d}"
                flat, _, done = fit_profile(
                    g,
                    c,
                    v.settings["samples"],
                    device,
                    dark_path=folder / (base + "_dark.tif") if fit_dark else None,
                )
                tf.imwrite(folder / (base + ".tif"), flat)
                if not done:
                    emit("warning", g["names"][c] + " fit did not converge.")
        audit.append(
            register(
                v,
                g,
                moving_anchor,
                overlap,
                emit,
                device,
                reference_channel=reference_channel,
                origin_yx=origin_yx,
            )
        )
    if files != stamp(allgroups):
        raise ValueError("Source changed during append.")
    v.verify()
    meta = dict(
        v.meta,
        version="1.6.0.dev0",
        settings=dict(v.settings, names=v.names + names, device=device),
        groups=allgroups,
        alignment=audit,
        warnings=warnings,
        sources=files,
        seconds=round(time.perf_counter() - t, 3),
        previous_channels=len(v.names),
        appended_to=str(v.folder.resolve()),
        fitted_profiles={
            p.name: [p.stat().st_size, p.stat().st_mtime_ns]
            for p in folder.glob("flat_*.tif")
        },
    )
    save(folder / "project.json", meta)
