"""Cellpose on overlapping virtual windows with global label reconciliation."""

import hashlib
import importlib.metadata
import math
import time
from pathlib import Path

import numpy as np
import tifffile as tf

from source import save


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def merge_window(canvas, labels, top, left, inside, offset):
    """Mutual majority matching in the already committed part of the halo.
    The core owns all its pixels. Only labels, never intensity data, cross cores."""
    y, x, h, w = inside
    full = canvas[top : top + labels.shape[0], left : left + labels.shape[1]]
    seen = np.zeros(labels.shape, bool)
    seen[: y - top, :] = True
    seen[y - top : y - top + h, : x - left] = True
    old = full[seen].astype("int64")
    new = labels[seen].astype("int64")
    lut = np.zeros(int(labels.max()) + 1, dtype=np.uint32)
    both = (old > 0) & (new > 0)
    links = 0
    if both.any():
        base = len(lut)
        pairs, n = np.unique(old[both] * base + new[both], return_counts=True)
        a, b = np.divmod(pairs, base)
        keys, totals = np.unique(old, return_counts=True)
        keep = (2 * n > totals[np.searchsorted(keys, a)]) & (
            2 * n > np.bincount(new, minlength=base)[b]
        )
        lut[b[keep]] = a[keep]
        links = int(keep.sum())
    core = labels[y - top : y - top + h, x - left : x - left + w]
    ids = np.unique(core)
    ids = ids[(ids > 0) & (lut[ids] == 0)]
    lut[ids] = offset + 1 + np.arange(len(ids))
    canvas[y : y + h, x : x + w] = lut[core]
    return offset + len(ids), links


def finish_mask(path, min_size):
    """Filter seam fragments after cropping halo predictions and compact the IDs."""
    labels = tf.memmap(path, mode="r+")
    count = int(labels.max())
    sizes = np.zeros(count + 1, dtype=np.int64)
    for y in range(0, len(labels), 512):
        sizes += np.bincount(labels[y : y + 512].ravel(), minlength=count + 1)
    keep = sizes >= min_size
    keep[0] = False
    remap = np.cumsum(keep, dtype=np.uint32)
    remap[~keep] = 0
    if keep.sum() != count:
        for y in range(0, len(labels), 512):
            block = labels[y : y + 512]
            block[:] = remap[block]
        labels.flush()
    return int(keep.sum())


def segment(
    v,
    out,
    channel=0,
    diameter=17,
    device="cpu",
    model="nuclei",
    secondary=None,
    tile=1280,
    halo=64,
    flow=0.4,
    prob=0.0,
    min_size=15,
    log=print,
):
    t = time.perf_counter()
    if not (
        model in ("nuclei", "cyto3")
        and device in ("cpu", "cuda")
        and 5 <= diameter <= 100
        and 256 <= tile <= 2048
        and 16 <= halo <= 256
        and 0 <= channel < len(v.names)
        and 1 <= min_size <= 2000
        and 0 <= flow <= 2
        and -10 <= prob <= 10
    ):
        raise ValueError(
            "Check the model, input, diameter, block and Cellpose thresholds."
        )
    if secondary is not None and (
        model != "cyto3" or secondary == channel or not 0 <= secondary < len(v.names)
    ):
        raise ValueError("Choose a different nuclear counterstain for cyto3.")
    v.verify()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    log("segment", "Loading Cellpose. First use downloads model weights.")
    import torch

    torch.set_num_threads(min(4, v.settings["workers"]))
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA unavailable. Select CPU.")
    from cellpose import models

    expected = {
        "nuclei": "89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303",
        "cyto3": "2dc3087a8abd7da46d1ab0ddd5824639933cc3ff63b382af3fa1939a392db93c",
    }
    weights = models.model_path(model)
    if sha(weights) != expected[model]:
        raise ValueError(
            "Unexpected model file. Verify the Cellpose cache for " + model + "."
        )
    net = models.CellposeModel(model_type=model, gpu=device == "cuda")
    if device == "cuda" and not net.gpu:
        raise ValueError("Cellpose could not initialize CUDA.")
    channels = [channel] + ([] if secondary is None else [secondary])
    # Fixed normalization across windows. Sample native pixels at a regular stride.
    limits = []
    for c in channels:
        samples = []
        for y in range(0, v.h, 1536):
            for x in range(0, v.w, 1536):
                samples.append(
                    v.read(c, x, y, min(1536, v.w - x), min(1536, v.h - y))[::8, ::8]
                    .copy()
                    .ravel()
                )
        lo, hi = np.percentile(np.concatenate(samples), [1, 99.8])
        if hi <= lo:
            raise ValueError("Insufficient dynamic range on " + v.names[c])
        limits.append([float(lo), float(hi)])
    mask = tf.memmap(
        out / "labels.tif",
        shape=(v.h, v.w),
        dtype="uint32",
        photometric="minisblack",
        bigtiff=v.h * v.w >= 10**9,
    )
    offset = links = step = 0
    # use balanced blocks to avoid narrow slivers at right and bottom
    ys = np.linspace(0, v.h, math.ceil(v.h / tile) + 1, dtype=int).tolist()
    xs = np.linspace(0, v.w, math.ceil(v.w / tile) + 1, dtype=int).tolist()
    for y, yy in zip(ys, ys[1:]):
        for x, xx in zip(xs, xs[1:]):
            step += 1
            log(
                "segment",
                f"Window {step}/{(len(ys) - 1) * (len(xs) - 1)} · {offset:,} objects",
            )
            a, b = max(0, y - halo), max(0, x - halo)
            planes = []
            for c, (lo, hi) in zip(channels, limits):
                u = v.read(c, b, a, min(v.w, xx + halo) - b, min(v.h, yy + halo) - a)
                planes.append(np.clip((u.astype("float32") - lo) / (hi - lo), 0, 1))
            image = planes[0] if len(planes) == 1 else np.stack(planes, axis=-1)
            labels, _, _ = net.eval(
                image,
                normalize=False,
                channels=[0, 0] if len(planes) == 1 else [1, 2],
                channel_axis=None if len(planes) == 1 else -1,
                diameter=diameter,
                flow_threshold=flow,
                cellprob_threshold=prob,
                min_size=min_size,
                batch_size=8,
            )
            offset, n = merge_window(mask, labels, a, b, (y, x, yy - y, xx - x), offset)
            links += n
    mask.flush()
    del mask
    initial_count = offset
    offset = finish_mask(out / "labels.tif", min_size)
    if not offset:
        raise ValueError(
            "Cellpose detected no objects. Check the selected marker or thresholds."
        )
    v.verify()
    result = dict(
        engine="Cellpose",
        version=importlib.metadata.version("cellpose"),
        model=model,
        weights_sha256=sha(net.pretrained_model),
        channels=[v.names[i] for i in channels],
        diameter_px=diameter,
        flow=flow,
        cell_probability=prob,
        min_size=min_size,
        device=device,
        shape_yx=[v.h, v.w],
        normalization=limits,
        window=tile,
        halo=halo,
        edges_yx=[ys, xs],
        matched_across_windows=links,
        removed_after_merge=initial_count - offset,
        count=offset,
        mask_sha256=sha(out / "labels.tif"),
        seconds=round(time.perf_counter() - t, 3),
    )
    save(out / "segmentation.json", result)
    return result


if __name__ == "__main__":
    import argparse
    from virtual import VirtualImage

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project")
    p.add_argument("output")
    p.add_argument(
        "--channel",
        type=int,
        help="Zero-based channel. Uses the project reference by default.",
    )
    p.add_argument("--device", choices=["cpu", "cuda"])
    a = p.parse_args()
    v = VirtualImage(a.project, device=a.device)
    print(
        segment(
            v,
            a.output,
            channel=v.settings["anchor"] if a.channel is None else a.channel,
            device=v.settings.get("device", "cpu"),
        )
    )
