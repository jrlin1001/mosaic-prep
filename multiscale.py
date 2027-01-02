"""Bounded, ordered native reads for tiled OME-TIFF and OME-NGFF 0.4."""

import os
import tempfile
from pathlib import Path

import numpy as np
import tifffile as tf
import zarr
from numcodecs import Zlib

from prep_io import ordered_map, read_workers
from tiff_storage import writer_options

FORMATS = ("tiff", "pyramid", "zarr")
TILE = 512
SPAN = 2048


def validate(format, compression):
    if format not in FORMATS:
        raise ValueError("Choose tiff, pyramid or zarr.")
    writer_options(compression)
    if format == "zarr" and compression == "lzw":
        raise ValueError("For OME-Zarr use Deflate or uncompressed.")


def shapes(h, w, pyramid):
    levels = [(h, w)]
    while pyramid and max(h, w) > 1 and (len(levels) == 1 or max(h, w) > TILE):
        h, w = (h + 1) // 2, (w + 1) // 2
        levels.append((h, w))
    return levels


def _half(a):
    """2 by 2 area mean with edge replication and round-to-even."""
    h, w = a.shape
    if h % 2 or w % 2:
        a = np.pad(a, ((0, h % 2), (0, w % 2)), mode="edge")
    return np.rint(a.reshape((h + 1) // 2, 2, (w + 1) // 2, 2).mean((1, 3))).astype(
        a.dtype
    )


def _blocks(count, h, w):
    for c in range(count):
        for y in range(0, h, TILE):
            for x in range(0, w, SPAN):
                yield c, y, x, min(h - y, TILE), min(w - x, SPAN)


def _tiff(v, target, levels, compression, workers, log):
    count = len(v.names)
    px = v.settings["pixel"]
    metadata = {
        "axes": "CYX",
        "PhysicalSizeX": px,
        "PhysicalSizeY": px,
        "PhysicalSizeXUnit": "µm",
        "PhysicalSizeYUnit": "µm",
        "Channel": {"Name": list(v.names)},
    }
    options = writer_options(compression)
    with tf.TiffWriter(target, bigtiff=True, ome=True) as writer:
        previous = None
        for level, (h, w) in enumerate(levels):
            # Only reduced data needs scratch space. Each block writes disjoint
            # chunks, so no read/modify/write or lock spans two tasks.
            nxt = None
            if level + 1 < len(levels):
                nxt = zarr.open_array(
                    str(target.parent / f"reduced-{level + 1}"),
                    mode="w",
                    shape=(count, *levels[level + 1]),
                    dtype=v.dtype,
                    chunks=(1, TILE // 2, TILE // 2),
                    compressor=None,
                )

            def prepare(box):
                c, y, x, bh, bw = box
                a = (
                    v.read(c, x, y, bw, bh)
                    if previous is None
                    else previous[c, y : y + bh, x : x + bw]
                )
                if nxt is not None:
                    nxt[c, y // 2 : (y + bh + 1) // 2, x // 2 : (x + bw + 1) // 2] = (
                        _half(a)
                    )
                return c, y, x, a

            def tiles():
                for c, y, x, a in ordered_map(
                    prepare, _blocks(count, h, w), workers, 2 * workers
                ):
                    if y == x == 0:
                        log(
                            "ome",
                            f"Level {level + 1}/{len(levels)} · {c + 1}/{count} · {v.names[c]}",
                        )
                    for start in range(0, a.shape[1], TILE):
                        yield np.ascontiguousarray(a[:, start : start + TILE])

            step = px * (2**level)
            writer.write(
                tiles(),
                shape=(count, h, w),
                dtype=v.dtype,
                photometric="minisblack",
                tile=(TILE, TILE),
                resolution=(10000 / step, 10000 / step),
                resolutionunit="CENTIMETER",
                predictor=2 if compression == "compact" else None,
                **options,
                maxworkers=workers,
                buffersize=16 << 20,
                subifds=len(levels) - 1 if not level else None,
                subfiletype=1 if level else 0,
                metadata=metadata if not level else None,
            )
            previous = nxt


def _zarr(v, target, levels, compression, workers, log):
    group = zarr.open_group(str(target), mode="w")
    count = len(v.names)
    codec = (
        None if compression == "none" else Zlib(level=1 if compression == "fast" else 6)
    )
    datasets = []
    previous = None
    for level, (h, w) in enumerate(levels):
        arr = group.create_dataset(
            str(level),
            shape=(count, h, w),
            chunks=(1, min(TILE, h), min(TILE, w)),
            dtype=v.dtype,
            compressor=codec,
            dimension_separator="/",
        )
        spacing = v.settings["pixel"] * (2**level)
        datasets.append(
            dict(
                path=str(level),
                coordinateTransformations=[
                    dict(type="scale", scale=[1, spacing, spacing])
                ],
            )
        )

        def write(box):
            c, y, x, bh, bw = box
            a = (
                v.read(c, x, y, bw, bh)
                if previous is None
                else _half(previous[c, 2 * y : 2 * (y + bh), 2 * x : 2 * (x + bw)])
            )
            arr[c, y : y + bh, x : x + bw] = a
            return c, y, x

        for c, y, x in ordered_map(write, _blocks(count, h, w), workers, 2 * workers):
            if y == x == 0:
                log(
                    "ome",
                    f"OME-Zarr level {level + 1}/{len(levels)} · {c + 1}/{count} · {v.names[c]}",
                )
        previous = arr
    axes = [dict(name="c", type="channel")] + [
        dict(name=n, type="space", unit="micrometer") for n in "yx"
    ]
    group.attrs["multiscales"] = [
        dict(
            version="0.4",
            name="Mosaic Prep",
            axes=axes,
            datasets=datasets,
            type="mean",
            metadata=dict(description="Recursive 2x2 area mean with replicated edges"),
        )
    ]
    top = int(np.iinfo(v.dtype).max)
    group.attrs["omero"] = dict(
        version="0.4",
        name="Mosaic Prep",
        channels=[
            dict(
                label=n,
                color="FFFFFF",
                active=i == 0,
                window=dict(start=0, end=top, min=0, max=top),
            )
            for i, n in enumerate(v.names)
        ],
    )
    zarr.consolidate_metadata(group.store)


def export(v, path, log=print, *, compression="fast", format="tiff"):
    validate(format, compression)
    dest = Path(path)
    if os.path.lexists(dest):
        raise FileExistsError(dest)
    if format == "zarr" and not dest.name.lower().endswith(".zarr"):
        raise ValueError("Choose a new .ome.zarr directory.")
    if format != "zarr" and dest.suffix.lower() == ".zarr":
        raise ValueError("Select OME-Zarr for .zarr output.")
    v.verify()
    levels = shapes(v.h, v.w, format != "tiff")
    workers = read_workers(v.settings)
    with tempfile.TemporaryDirectory(prefix=".prep-export-", dir=dest.parent) as temp:
        tmp = Path(temp) / ("image.ome.zarr" if format == "zarr" else "image.ome.tif")
        (_zarr if format == "zarr" else _tiff)(
            v, tmp, levels, compression, workers, log
        )
        v.verify()
        if os.path.lexists(dest):
            raise FileExistsError(dest)
        tmp.rename(dest)
    return dest
