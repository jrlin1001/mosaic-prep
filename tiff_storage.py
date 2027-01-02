"""Lossless TIFF presets shared by the large-image and label writers."""

import os
import uuid
from pathlib import Path

import tifffile as tf

PRESETS = ("fast", "compact", "lzw", "none")


def writer_options(preset):
    if preset not in PRESETS:
        raise ValueError("Choose fast, compact, lzw or none for TIFF compression.")
    if preset in ("fast", "compact"):
        return {
            "compression": "deflate",
            "compressionargs": {"level": 1 if preset == "fast" else 6},
        }
    return {"compression": None if preset == "none" else "lzw"}


def mask_map(path):
    """Map contiguous labels directly or decode once to a temporary disk map."""
    with tf.TiffFile(path) as tif:
        if tif.pages[0].is_memmappable:
            return tf.memmap(path, mode="r")
        return tif.pages[0].asarray(out="memmap", maxworkers=2)


def mask_region(path, y, x):
    """Avoid decoding an entire compressed slide for an interactive overlay."""
    with tf.TiffFile(path) as tif:
        page = tif.pages[0]
        if not page.is_memmappable:
            import zarr

            with page.aszarr() as store:
                return zarr.open(store, mode="r")[y, x]
    mask = tf.memmap(path, mode="r")
    try:
        return mask[y, x].copy()
    finally:
        mask._mmap.close()


def write_mask(source, target, preset, *, replace=False):
    """Write a staged label TIFF. In-place use is only for unpublished runs."""
    opts = writer_options(preset)
    source, target = Path(source), Path(target)
    if target.exists() and not (replace and target == source):
        raise FileExistsError(target)
    tmp = target.with_name("." + uuid.uuid4().hex + ".tif")
    try:
        labels = mask_map(source)
        try:
            if labels.ndim != 2 or labels.dtype.kind not in "iu":
                raise ValueError("Expected one integer label plane.")
            h, w = labels.shape
            tiles = (
                labels[y : y + 512, x : x + 512]
                for y in range(0, h, 512)
                for x in range(0, w, 512)
            )
            tf.imwrite(
                tmp,
                tiles if preset != "none" else labels,
                shape=labels.shape,
                dtype=labels.dtype,
                tile=None if preset == "none" else (512, 512),
                photometric="minisblack",
                bigtiff=labels.nbytes >= 3_800_000_000,
                maxworkers=2,
                **opts,
            )
        finally:
            labels._mmap.close()
        if target != source and target.exists():
            raise FileExistsError(target)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target
