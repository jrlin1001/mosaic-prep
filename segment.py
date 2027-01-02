"""Tiled virtual-image segmentation with global label reconciliation."""

import hashlib
import importlib.metadata
import itertools
import math
import time
from pathlib import Path

import numpy as np
import tifffile as tf

from prep_io import ordered_map, read_workers
from source import save
from tiff_storage import PRESETS, write_mask, writer_options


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
    rows = max(1, min(512, 4_194_304 // labels.shape[1]))
    for y in range(0, len(labels), rows):
        sizes += np.bincount(labels[y : y + rows].ravel(), minlength=count + 1)
    keep = sizes >= min_size
    keep[0] = False
    remap = np.cumsum(keep, dtype=np.uint32)
    remap[~keep] = 0
    if keep.sum() != count:
        for y in range(0, len(labels), rows):
            block = labels[y : y + rows]
            block[:] = remap[block]
        labels.flush()
    return int(keep.sum())


def _limits(v, channel, workers):
    """Same 8-pixel sampling grid and linear percentiles, bounded by 16-bit range."""

    def sample(point):
        x, y = point
        pixels = v.read(channel, x, y, min(1536, v.w - x), min(1536, v.h - y))
        return np.bincount(pixels[::8, ::8].ravel())

    counts = np.zeros(65536, dtype=np.int64)
    points = ((x, y) for y in range(0, v.h, 1536) for x in range(0, v.w, 1536))
    for block in ordered_map(sample, points, workers=workers, depth=2):
        counts[: len(block)] += block
    cdf = counts.cumsum()
    ranks = (cdf[-1] - 1) * np.array([0.01, 0.998])
    low = np.searchsorted(cdf, np.floor(ranks), side="right")
    high = np.searchsorted(cdf, np.ceil(ranks), side="right")
    fraction = ranks % 1
    # Match NumPy's linear interpolation from the nearer end of each interval.
    limits = np.where(
        fraction < 0.5,
        low + (high - low) * fraction,
        high - (high - low) * (1 - fraction),
    )
    if limits[1] <= limits[0]:
        raise ValueError("Insufficient dynamic range on " + v.names[channel])
    return limits.tolist()


def _gpu_batch(free_bytes):
    """Choose a conservative cap on simultaneous 224 × 224 Cellpose patches."""
    # Leave at least half of free VRAM for dynamics, tile reads and workspace.
    budget = free_bytes // (2 * 128 * 1024**2)
    return max(n for n in (1, 2, 4, 8, 16, 32) if n <= max(1, budget))


def _eval_window(net, image, batch, options, log):
    """Retry the same uncommitted window on CUDA, keeping mask order unchanged."""
    import torch

    retries = 0
    while True:
        try:
            labels = net.eval(image, batch_size=batch, **options)[0]
            return labels, batch, retries
        except torch.cuda.OutOfMemoryError:
            if not net.gpu or batch == 1:
                raise
        # The exception traceback must drop its tensor references before cleanup.
        torch.cuda.empty_cache()
        batch //= 2
        retries += 1
        log("segment", f"CUDA memory limit. Retrying this window with {batch} patches.")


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
    *,
    expansion=0,
    mask_compression="none",
):
    writer_options(mask_compression)
    if type(expansion) is not int or not 0 <= expansion <= 100:
        raise ValueError("Choose a whole-number expansion of 0–100 pixels.")
    if expansion and model not in ("nuclei", "watershed"):
        raise ValueError("Expansion requires nuclear Cellpose or watershed.")
    options = {
        "channel": channel,
        "diameter": diameter,
        "device": device,
        "model": model,
        "secondary": secondary,
        "tile": tile,
        "halo": halo,
        "flow": flow,
        "prob": prob,
        "min_size": min_size,
        "expansion": expansion,
        "log": log,
    }
    if model in ("mesmer", "unmicst", "custom"):
        from optional_models import segment_optional

        result = segment_optional(v, out, **options)
    else:
        result = _run(v, out, **options)
    if mask_compression != "none":
        start = time.perf_counter()
        path = Path(out) / "labels.tif"
        log("segment", f"Writing lossless label mask · {mask_compression}")
        before = path.stat().st_size
        write_mask(path, path, mask_compression, replace=True)
        result.update(
            mask_compression=mask_compression,
            mask_sha256=sha(path),
            mask_original_bytes=before,
            mask_bytes=path.stat().st_size,
        )
        result["seconds"] = round(result["seconds"] + time.perf_counter() - start, 3)
        save(path.parent / "segmentation.json", result)
    return result


def _run(
    v,
    out,
    *,
    channel,
    diameter,
    device,
    model,
    secondary,
    tile,
    halo,
    flow,
    prob,
    min_size,
    expansion,
    log,
    weights=None,
):
    t = time.perf_counter()
    classical = model == "watershed"
    if classical and device != "cpu":
        raise ValueError("Watershed runs on CPU. Select CPU for segmentation.")
    if not (
        (
            model in ("nuclei", "cyto3", "watershed")
            or (model == "custom" and weights is not None)
        )
        and device in ("cpu", "cuda")
        and all(type(i) is int for i in (channel, tile, halo, min_size))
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
        model not in ("cyto3", "custom")
        or type(secondary) is not int
        or secondary == channel
        or not 0 <= secondary < len(v.names)
    ):
        raise ValueError(
            "Choose a different counterstain for cyto3 or custom Cellpose."
        )
    v.verify()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    gpu = False
    if classical:
        from classical import calibrate, nuclei

        log("segment", "Watershed on CPU · estimating global foreground threshold")
    else:
        if model == "custom":
            log("segment", "Loading local Cellpose weights.")
        else:
            log("segment", "Loading Cellpose. First use downloads model weights.")
        import torch

        torch.set_num_threads(read_workers(v.settings))
        if device == "cuda" and not torch.cuda.is_available():
            raise ValueError("CUDA unavailable. Select CPU.")
        from cellpose import models

        expected = {
            "nuclei": "89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303",
            "cyto3": "2dc3087a8abd7da46d1ab0ddd5824639933cc3ff63b382af3fa1939a392db93c",
        }
        if model == "custom":
            expected[model] = sha(weights)
        else:
            weights = models.model_path(model)
        if model != "custom" and sha(weights) != expected[model]:
            raise ValueError(
                "Unexpected model file. Verify the Cellpose cache for " + model + "."
            )
        gpu = device == "cuda"
        target = (
            torch.device("cuda", torch.cuda.current_device())
            if gpu
            else torch.device("cpu")
        )
        if model == "custom":
            net = models.CellposeModel(
                pretrained_model=str(weights), gpu=gpu, device=target
            )
            if Path(net.pretrained_model).resolve() != Path(weights).resolve():
                raise ValueError("Cellpose did not load the selected weights.")
        else:
            net = models.CellposeModel(model_type=model, gpu=gpu, device=target)
        if net.gpu != gpu or net.device != target or net.net.device != target:
            raise ValueError(f"Cellpose did not load on the requested device {target}.")
        initial_batch = batch = (
            _gpu_batch(torch.cuda.mem_get_info(target)[0]) if gpu else 8
        )
        log("segment", f"Cellpose on {target} · up to {batch} patches per forward pass")
    workers = read_workers(v.settings, maximum=2)
    channels = [channel] + ([] if secondary is None else [secondary])
    norm_start = time.perf_counter()
    if classical:
        bounds, settings = calibrate(v, channel, tile, workers, diameter)
        limits = [bounds]
    else:
        limits = [_limits(v, c, workers) for c in channels]
    norm_seconds = time.perf_counter() - norm_start
    mask = tf.memmap(
        out / "labels.tif",
        shape=(v.h, v.w),
        dtype="uint32",
        photometric="minisblack",
        bigtiff=v.h * v.w >= 10**9,
    )
    offset = links = retries = forwards = max_forward_batch = 0
    inference_seconds = 0.0
    # use balanced blocks to avoid narrow slivers at right and bottom
    ys = np.linspace(0, v.h, math.ceil(v.h / tile) + 1, dtype=int).tolist()
    xs = np.linspace(0, v.w, math.ceil(v.w / tile) + 1, dtype=int).tolist()

    def prepare(bounds):
        y, yy, x, xx = bounds
        a, b = max(0, y - halo), max(0, x - halo)
        h, w = min(v.h, yy + halo) - a, min(v.w, xx + halo) - b
        planes = []
        for c, (lo, hi) in zip(channels, limits):
            u = v.read(c, b, a, w, h).astype("float32")
            u -= lo
            u /= hi - lo
            np.clip(u, 0, 1, out=u)
            planes.append(u)
        image = planes[0] if len(planes) == 1 else np.stack(planes, axis=-1)
        return image, a, b, (y, x, yy - y, xx - x)

    def record_forward(module, inputs, outputs):
        nonlocal forwards, max_forward_batch
        if inputs[0].device != target or outputs[0].device != target:
            raise RuntimeError("Cellpose forward pass ran on an unexpected device.")
        forwards += 1
        max_forward_batch = max(max_forward_batch, int(inputs[0].shape[0]))

    options = {
        "normalize": False,
        "channels": [0, 0] if secondary is None else [1, 2],
        "channel_axis": None if secondary is None else -1,
        "diameter": diameter,
        "flow_threshold": flow,
        "cellprob_threshold": prob,
        "min_size": min_size,
    }
    windows = (
        (y, yy, x, xx)
        for y, yy in itertools.pairwise(ys)
        for x, xx in itertools.pairwise(xs)
    )
    # Only the reader threads prepare images. Inference and halo merging are serial.
    prepared = ordered_map(prepare, windows, workers=workers, depth=2)
    hook = net.net.register_forward_hook(record_forward) if gpu else None
    try:
        for step, (image, a, b, core) in enumerate(prepared, 1):
            log(
                "segment",
                f"Window {step}/{(len(ys) - 1) * (len(xs) - 1)} · {offset:,} objects",
            )
            start = time.perf_counter()
            before = forwards
            if classical:
                labels = nuclei(image, limits[0], settings)
                reductions = 0
            else:
                labels, batch, reductions = _eval_window(
                    net, image, batch, options, log
                )
            inference_seconds += time.perf_counter() - start
            if gpu and forwards == before:
                raise RuntimeError(
                    "No CUDA network execution observed for this window."
                )
            retries += reductions
            offset, n = merge_window(mask, labels, a, b, core, offset)
            links += n
        mask.flush()
    finally:
        mask._mmap.close()
        if hook is not None:
            hook.remove()
        prepared.close()
    initial_count = offset
    offset = finish_mask(out / "labels.tif", min_size)
    engine = "Watershed" if classical else "Cellpose"
    if not offset:
        raise ValueError(
            f"{engine} detected no objects. Check the selected marker or thresholds."
        )
    if classical:
        import skimage

        engine_info = {
            "version": skimage.__version__,
            "watershed": settings,
            "model_device": "cpu",
        }
    else:
        digest = sha(net.pretrained_model)
        if digest != expected[model]:
            raise ValueError("The model weights changed during segmentation.")
        engine_info = {
            "version": importlib.metadata.version("cellpose"),
            "weights_sha256": digest,
            "flow": flow,
            "cell_probability": prob,
            "model_device": str(net.net.device),
            "initial_batch_size": initial_batch,
            "batch_size": batch,
            "cuda_forward_batches": forwards,
            "max_forward_batch": max_forward_batch if gpu else None,
            "oom_retries": retries,
        }
    if expansion:
        from classical import expand_labels

        engine_info["nuclei_sha256"] = sha(out / "labels.tif")
        start = time.perf_counter()
        expand_labels(out / "labels.tif", expansion, log)
        engine_info["expansion_seconds"] = round(time.perf_counter() - start, 4)
        engine_info["expansion_method"] = "nearest nuclear pixel, Euclidean distance"
    v.verify()
    result = {
        "engine": engine,
        **engine_info,
        "model": model,
        "kind": "nuclei"
        if model in ("nuclei", "watershed") and not expansion
        else "cells",
        "expansion_px": expansion,
        "channels": [v.names[i] for i in channels],
        "diameter_px": diameter,
        "min_size": min_size,
        "device": device,
        "prefetch_workers": workers,
        "normalization_seconds": round(norm_seconds, 4),
        "inference_seconds": round(inference_seconds, 4),
        "shape_yx": [v.h, v.w],
        "normalization": limits,
        "window": tile,
        "halo": halo,
        "edges_yx": [ys, xs],
        "matched_across_windows": links,
        "removed_after_merge": initial_count - offset,
        "count": offset,
        "mask_sha256": sha(out / "labels.tif"),
        "seconds": round(time.perf_counter() - t, 3),
    }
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
    p.add_argument("--mask-compression", choices=PRESETS, default="none")
    a = p.parse_args()
    v = VirtualImage(a.project, device=a.device)
    print(
        segment(
            v,
            a.output,
            mask_compression=a.mask_compression,
            channel=v.settings["anchor"] if a.channel is None else a.channel,
            device=v.settings.get("device", "cpu"),
        )
    )
