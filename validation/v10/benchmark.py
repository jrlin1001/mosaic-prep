"""Time a complete ten-cycle Exemplar-002 append, Cellpose and quantification.

Run as python -m validation.v10.benchmark ROOT after validation.v10.prepare.
Checkpoints make it possible to resume an interrupted Colab worker in this session.
"""

import argparse
import gc
import json
import os
import platform
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import tifffile as tf
import torch

from accelerate import require_device
from quant import quantify
from segment import segment
from source import save, stamp
from virtual import VirtualImage
from workflow import append, copy_mask


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def progress(stage, message):
    if "30/30" in message or "Window" in message or stage == "warning":
        print(stage, message, flush=True)


def timed(device, fn, /, *args, **kwargs):
    gc.collect()
    if device == "cuda":
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    if device == "cuda":
        torch.cuda.synchronize()
    return result, round(time.perf_counter() - start, 4)


def masks(a, b):
    """Foreground Dice and unique object pairs with IoU strictly above 0.5."""
    from collections import Counter

    if a.shape != b.shape:
        raise ValueError("The masks must span the same canvas.")
    ca = np.zeros(int(a.max()) + 1, dtype=np.int64)
    cb = np.zeros(int(b.max()) + 1, dtype=np.int64)
    overlaps = Counter()
    for y in range(0, len(a), 512):
        x, z = a[y : y + 512], b[y : y + 512]
        ca += np.bincount(x.ravel(), minlength=len(ca))
        cb += np.bincount(z.ravel(), minlength=len(cb))
        keep = (x > 0) & (z > 0)
        ids, n = np.unique(
            x[keep].astype("int64") * len(cb) + z[keep], return_counts=True
        )
        overlaps.update(dict(zip(ids.tolist(), n.tolist())))
    union = int(ca[1:].sum() + cb[1:].sum())
    objects = int(np.count_nonzero(ca[1:]) + np.count_nonzero(cb[1:]))
    if not objects:
        raise ValueError("Neither device detected nuclei.")
    matched = []
    for key, area in overlaps.items():
        i, j = divmod(key, len(cb))
        iou = area / (ca[i] + cb[j] - area)
        if iou > 0.5:
            matched.append(iou)
    return {
        "foreground_dice": 2 * sum(overlaps.values()) / union,
        "matched_iou_gt_half": len(matched),
        "instance_f1": 2 * len(matched) / objects,
        "median_matched_iou": float(np.median(matched)) if matched else None,
    }


def compare_positions(cpu, gpu, report):
    rows = []
    for cycle, (a, b) in enumerate(
        zip(cpu.meta["alignment"][1:], gpu.meta["alignment"][1:], strict=True), 2
    ):
        for i in range(30):
            dif = np.abs(np.subtract(a["positions_yx"][i], b["positions_yx"][i]))
            rows.append(
                {
                    "cycle": cycle,
                    "field": i,
                    "max_axis_px": float(dif.max()),
                    "delta_ncc": abs(a["ncc"][i] - b["ncc"][i]),
                    "cpu_estimated": i in a["estimated"],
                    "cuda_estimated": i in b["estimated"],
                }
            )
    assert len(rows) == 270
    pd.DataFrame(rows).to_csv(report / "fields.csv", index=False)
    return {
        "max_axis_px": max(x["max_axis_px"] for x in rows),
        "max_ncc_delta": max(x["delta_ncc"] for x in rows),
        "estimated_disagreements": sum(
            x["cpu_estimated"] != x["cuda_estimated"] for x in rows
        ),
    }


def compare_tables(left, right, channels, report):
    a, b = [
        pd.read_csv(p / "cells.csv", float_precision="round_trip")
        for p in (left, right)
    ]
    assert a.columns.equals(b.columns)
    spatial = ["CellID", "Area", "X_centroid", "Y_centroid"]
    assert a[spatial].equals(b[spatial])
    diff = (a[channels] - b[channels]).abs()
    corr = a[channels].corrwith(b[channels])
    per_marker = pd.DataFrame(
        {
            "mean_abs": diff.mean(),
            "max_abs": diff.max(),
            "pearson": corr,
            "identical": (diff == 0).sum(),
        }
    )
    per_marker.to_csv(report / "markers.csv", index_label="channel")
    return {
        "means": diff.size,
        "exact": int((diff == 0).sum().sum()),
        "mean_abs": float(diff.to_numpy().mean()),
        "max_abs": float(diff.max().max()),
        "min_pearson": float(corr.min()),
        "worst_marker": diff.max().idxmax(),
    }


def run(root):
    require_device("cuda")
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    from cellpose import models

    # Cache weights outside both clocks. segment() independently checks the hash.
    models.model_path("nuclei")
    report = root / "report"
    report.mkdir(exist_ok=True)
    path = report / "summary.json"
    rec = load(path) if path.exists() else {}
    hw = {
        "gpu": torch.cuda.get_device_name(),
        "gpu_mib": int(torch.cuda.get_device_properties(0).total_memory / 2**20),
        "cpu": next(
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if line.startswith("model name")
        ),
        "visible_cpus": len(os.sched_getaffinity(0)),
        "python": platform.python_version(),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "source": os.environ.get("PREP_COMMIT", "local"),
    }
    if rec and rec["hardware"] != hw:
        raise ValueError("Use a new run folder after changing hardware or code.")

    def record(key, value):
        rec[key] = value
        save(path, rec)
        print("RESULT", key, json.dumps(value), flush=True)

    record("hardware", hw)
    views = {}
    for d in ("cpu", "cuda"):
        key = "registration_" + d
        if key not in rec:
            ref = VirtualImage(root / "reference", device=d)
            v, seconds = timed(
                d,
                append,
                ref,
                root / "incoming",
                root / d,
                reuse=False,
                correction="supplied",
                log=progress,
                device=d,
            )
            audit = v.meta["alignment"][1:]
            batches = [n for item in audit for n in item["batch_sizes"]]
            assert len(audit) == 9 and all(a["device"] == d for a in audit)
            assert d == "cpu" or (sum(batches) == 270 and max(batches) > 1)
            record(
                key,
                {
                    "seconds": seconds,
                    "fields": 270,
                    "matched": 270 - sum(len(a["estimated"]) for a in audit),
                    "max_batch": max(batches, default=1),
                    "batches": len(batches),
                    "io_workers": audit[0]["io_workers"],
                },
            )
        views[d] = VirtualImage(root / d, device=d)
    record("positions", compare_positions(views["cpu"], views["cuda"], report))
    # The regression compares cycles 9 and 10 to their CPU OpenCV placements.
    v = views["cpu"]
    subset = root / "subset"
    subset.mkdir(exist_ok=True)
    sub = dict(v.meta)
    for k in ("groups", "alignment"):
        sub[k] = [v.meta[k][i] for i in (0, 8, 9)]
    sub["settings"] = dict(v.settings, names=v.names[:4] + v.names[-8:])
    sub["sources"] = stamp(sub["groups"])
    save(subset / "project.json", sub)
    for d in ("cuda", "cpu"):
        v = views[d]
        v.settings["workers"] = 2
        out = root / ("cells-" + d)
        key = "segment_" + d
        if key not in rec:
            s, elapsed = timed(d, segment, v, out, device=d, channel=0, log=progress)
            assert s["model_device"].startswith(d)
            assert d == "cpu" or s["cuda_forward_batches"] > 0
            record(
                key,
                dict(
                    seconds=elapsed,
                    **{
                        k: s[k]
                        for k in (
                            "count",
                            "model_device",
                            "max_forward_batch",
                            "cuda_forward_batches",
                            "oom_retries",
                            "inference_seconds",
                            "normalization",
                            "weights_sha256",
                        )
                    },
                ),
            )
        key = "quant_" + d
        if key not in rec:
            q, elapsed = timed(
                d, quantify, v, out, workers=2, detail=False, log=progress
            )
            assert len(q["channels"]) == 40 and q["device"] == d
            assert d == "cpu" or q["reduction"]["max_batch_channels"] > 1
            record(
                key,
                dict(
                    seconds=elapsed,
                    objects=q["objects"],
                    channels=len(q["channels"]),
                    **q["reduction"],
                ),
            )
        views[d].cache.cache_clear()
        views[d].fields.cache_clear()
    assert rec["segment_cpu"]["normalization"] == rec["segment_cuda"]["normalization"]
    cpu, gpu = root / "cells-cpu", root / "cells-cuda"
    record(
        "mask_comparison",
        masks(
            tf.memmap(cpu / "labels.tif", mode="r"),
            tf.memmap(gpu / "labels.tif", mode="r"),
        ),
    )
    # Keep nuclei constant while changing registration, rendering and reduction.
    shared = root / "gpu-shared-mask"
    if not (shared / "measurements.json").exists():
        if not shared.exists():
            copy_mask(cpu, shared)
        q, elapsed = timed(
            "cuda",
            quantify,
            views["cuda"],
            shared,
            workers=2,
            detail=False,
            log=progress,
        )
        record(
            "quant_cuda_cpu_mask",
            dict(seconds=elapsed, objects=q["objects"], **q["reduction"]),
        )
    meta = load(shared / "measurements.json")
    assert meta["mask_sha256"] == load(cpu / "measurements.json")["mask_sha256"]
    assert meta["reduction"]["device"] == "cuda"
    assert meta["reduction"]["max_batch_channels"] > 1
    record("shared_mask", compare_tables(cpu, shared, v.names, report))
    for name in ("registration", "segment", "quant"):
        rec[name + "_speedup"] = (
            rec[name + "_cpu"]["seconds"] / rec[name + "_cuda"]["seconds"]
        )
    totals = {
        d: sum(
            rec[name + "_" + d]["seconds"]
            for name in ("registration", "segment", "quant")
        )
        for d in ("cpu", "cuda")
    }
    record("totals", dict(**totals, speedup=totals["cpu"] / totals["cuda"]))
    print("BENCHMARK COMPLETE", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    run(parser.parse_args().root.resolve())
