"""Single-cell extraction on native pixels using grouped reductions per spatial block."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from tiff_storage import mask_map

from accelerate import require_device
from prep_io import read_workers
from segment import sha
from source import save

SHAPE = [
    "X_centroid",
    "Y_centroid",
    "Area",
    "MajorAxisLength",
    "MinorAxisLength",
    "Eccentricity",
    "Solidity",
    "Extent",
    "Orientation",
]


def morphology(labels, ids, detail):
    if detail:
        from skimage.measure import regionprops_table

        dat = regionprops_table(
            labels,
            properties=(
                "label",
                "centroid",
                "area",
                "axis_major_length",
                "axis_minor_length",
                "eccentricity",
                "solidity",
                "extent",
                "orientation",
            ),
        )
        if not np.array_equal(dat["label"], ids):
            raise ValueError("Label order inconsistent")
        return {
            name: dat[prop]
            for name, prop in zip(
                SHAPE,
                (
                    "centroid-1",
                    "centroid-0",
                    "area",
                    "axis_major_length",
                    "axis_minor_length",
                    "eccentricity",
                    "solidity",
                    "extent",
                    "orientation",
                ),
            )
        }
    counts = np.zeros(len(ids) + 1, dtype="int64")
    xy = np.zeros((2, len(ids) + 1), dtype="float64")
    for y in range(0, len(labels), 512):
        block = labels[y : y + 512]
        row, col = np.nonzero(block)
        lab = block[row, col]
        counts += np.bincount(lab, minlength=len(counts))
        for axis, w in enumerate((col, row + y)):
            xy[axis] += np.bincount(lab, weights=w, minlength=len(counts))
    areas = counts[1:]
    return dict(X_centroid=xy[0, 1:] / areas, Y_centroid=xy[1, 1:] / areas, Area=areas)


def measure(
    v,
    labels,
    first=0,
    previous=None,
    detail=True,
    workers=2,
    rounding=None,
    log=print,
    refresh=None,
    stats=None,
):
    """Mean of all covered pixels per global ID, including zero-valued pixels."""
    if labels.shape != (v.h, v.w) or labels.dtype.kind not in "iu" or labels.min() < 0:
        raise ValueError("Use an unsigned label plane in the native image coordinates.")
    if set(v.names) & set(["CellID"] + SHAPE):
        raise ValueError("A channel name conflicts with a cell table column.")
    device = require_device(getattr(v, "settings", {}).get("device", "cpu"))
    maximum = int(labels.max())
    if maximum < 1 or maximum > labels.size:
        raise ValueError("Empty or noncompact label range.")
    # Keep the integer conversion for bincount bounded on whole-slide TIFF maps.
    counts = np.zeros(maximum + 1, dtype=np.int64)
    for y in range(0, v.h, 1024):
        for x in range(0, v.w, 4096):
            part = labels[y : y + 1024, x : x + 4096].astype(np.int64, copy=False)
            bc = np.bincount(part.ravel())
            counts[: len(bc)] += bc
    if (counts[1:] == 0).any():
        raise ValueError("Labels must be consecutive positive IDs.")
    ids = np.arange(1, maximum + 1)
    if refresh is not None:
        if (
            previous is None
            or first != len(v.names)
            or not refresh
            or any(type(i) is not int or i < 0 or i >= first for i in refresh)
        ):
            raise ValueError(
                "Recalculation requires an existing table and valid marker indices."
            )
    if previous is not None:
        if not np.array_equal(previous.CellID.to_numpy(), ids) or not np.array_equal(
            previous.Area.to_numpy(), counts[1:]
        ):
            raise ValueError("Previous measurements do not match the mask.")
        props = {k: previous[k].values for k in SHAPE if k in previous}
        values = {n: previous[n].values for n in v.names[:first]}
    else:
        if first:
            raise ValueError("Missing previous table.")
        log("quant", "Measuring object geometry")
        props = morphology(labels, ids, detail)
        values = {}
    if not 1 <= workers <= 4:
        raise ValueError("Use 1–4 workers.")
    if rounding is not None and not 0 <= rounding <= 12:
        raise ValueError("Use 0–12 decimal places or full precision.")

    def one(i):
        sums = np.zeros(maximum + 1, np.float64)
        for y in range(0, v.h, 1024):
            for x in range(0, v.w, 8192):
                region = labels[y : y + 1024, x : x + 8192]
                if not region.any():
                    continue
                pixels = v.read(i, x, y, region.shape[1], region.shape[0])
                sums += np.bincount(
                    region.ravel(), weights=pixels.ravel(), minlength=maximum + 1
                )
        return i, sums

    indices = (
        sorted(set(refresh))
        if refresh is not None
        else list(range(first, len(v.names)))
    )
    if stats is None:
        stats = {}

    def collect(rows):
        for i, sums in rows:
            means = sums[1:] / counts[1:]
            values[v.names[i]] = (
                means if rounding is None else np.round(means, rounding)
            )
            log("quant", f"{i + 1}/{len(v.names)} · {v.names[i]}")

    if device == "cuda":
        from quant_cuda import channel_sums

        readers = read_workers(v.settings, maximum=workers)
        collect(channel_sums(v, labels, maximum, indices, readers, device, stats, log))
    else:
        stats.update(
            backend="numpy.bincount",
            device=device,
            io_workers=min(workers, len(indices)),
            max_batch_channels=int(bool(indices)),
            label_uploads=0,
            batches=0,
        )
        with ThreadPoolExecutor(workers) as pool:
            collect(pool.map(one, indices))
    return pd.DataFrame(dict(CellID=ids, **values, **props))


def quantify(
    v,
    folder,
    workers=2,
    detail=True,
    rounding=None,
    prior=None,
    log=print,
    refresh=None,
):
    t = time.perf_counter()
    folder = Path(folder)
    if (folder / "measurements.json").exists():
        raise ValueError("Use a new analysis folder.")
    v.verify()
    seg = json.loads((folder / "segmentation.json").read_text(encoding="utf8"))
    path = folder / "labels.tif"
    if sha(path) != seg["mask_sha256"]:
        raise ValueError("Mask changed since segmentation.")
    previous = None
    first = 0
    if prior:
        folder0 = Path(prior)
        meta = json.loads((folder0 / "measurements.json").read_text(encoding="utf8"))
        first = len(v.names) if refresh is not None else v.meta["previous_channels"]
        if (
            meta["mask_sha256"] != seg["mask_sha256"]
            or meta["channels"] != v.names[:first]
            or sha(folder0 / "cells.csv") != meta["table_sha256"]
        ):
            raise ValueError("The original mask, marker order or table changed.")
        previous = pd.read_csv(folder0 / "cells.csv", float_precision="round_trip")
        detail = meta["detail"]
        rounding = meta["rounding"]
    reduction = {}
    # Validate prior measurements before opening the mask. On Windows an
    # exception traceback can otherwise keep the staged file locked.
    mask = mask_map(path)
    try:
        data = measure(
            v,
            mask,
            first,
            previous,
            detail,
            workers,
            rounding,
            log,
            refresh=refresh,
            stats=reduction,
        )
    finally:
        mask._mmap.close()
    measured = (
        sorted(set(refresh))
        if refresh is not None
        else list(range(first, len(v.names)))
    )
    v.verify()
    dest = folder / "cells.csv"
    data.to_csv(dest, index=False)
    result = dict(
        objects=len(data),
        channels=v.names,
        workers=workers,
        reduction=reduction,
        device=v.settings.get("device", "cpu"),
        reused_channels=len(v.names) - len(measured),
        measured_channels=len(measured),
        measured_indices=measured,
        detail=detail,
        rounding=rounding,
        mask_sha256=seg["mask_sha256"],
        table_sha256=sha(dest),
        seconds=round(time.perf_counter() - t, 3),
    )
    save(folder / "measurements.json", result)
    return result
