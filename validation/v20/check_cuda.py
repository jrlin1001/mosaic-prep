"""Check real CUDA execution in the source edition on Exemplar-002 and both queues.

From a CUDA-enabled environment run python -I validation/v20/check_cuda.py NEW_DIR
on Linux or in Colab. An empty cache needs ~666 MB for the two raw cycles plus
Cellpose weights. Use --cache to read existing Exemplar-002 inputs. The default
run uses all 74 synthetic slides. --cpu-smoke is a separate, reduced CPU check.
"""

import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[name] = "1"

ROOT = Path(__file__).resolve().parents[2]
if __name__ != "windows_cuda_check":
    sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
import pandas as pd
import tifffile as tf
import torch
from scipy.ndimage import mean

import accelerate
import batch
from examples.batch.prepare import prepare
from get_example import digest, download
from pixels import plane
from quant import measure
from segment import segment
from source import describe, save
from stitched import import_stitched
from validation.batch_datasets.run import check_batch24, check_quick50
from validation.v05.windows_exemplar import read, require
from virtual import VirtualImage
from workflow import current


def quiet(*args):
    pass


def check_backend(stats, device):
    require(stats["device"] == device, "Unexpected measurement device")
    if device == "cuda":
        require(
            stats["backend"] == "torch.int64.scatter_add"
            and stats["batches"] > 0
            and stats["label_uploads"] > 0,
            "No CUDA reductions recorded",
        )


def control(v, labels, raw, device):
    """Use the original pixels to check each label mean independently."""
    stats = {}
    table = measure(v, labels, detail=False, log=quiet, stats=stats)
    check_backend(stats, device)
    ids = np.arange(1, labels.max() + 1)
    np.testing.assert_array_equal(table.CellID, ids)
    for marker, image in zip(v.names, raw, strict=True):
        expected = mean(image, labels=labels, index=ids)
        np.testing.assert_allclose(
            table[marker], expected, atol=1e-8, rtol=0, equal_nan=False
        )
    return int(len(ids) * len(v.names)), stats["batches"]


def exemplar(dest, cache, device):
    from ashlar import utils

    manifest = read(ROOT / "exemplar-002-sha256.json")
    groups = []
    for cycle in (9, 10):
        key = f"raw/exemplar-002-cycle-{cycle:02}.ome.tiff"
        if cache is None:
            download(dest / "inputs", (key, manifest[key]))
            file = dest / "inputs" / key
        else:
            file = cache / key
            require(digest(file) == manifest[key], "Exemplar-002 digest mismatch")
        groups.append(describe(file))
    indices = [0, 10, 17, 27]
    errors = []
    for idx in indices:
        a, b = (plane(g, idx, 0) for g in groups)
        shift, score = utils.register(a, b, sigma=1)
        estimated, other = accelerate.ashlar_pair(a, b, device=device)
        errors.append([np.max(np.abs(shift - estimated)), abs(score - other)])
    worst = np.max(errors, axis=0)
    require(all(worst < [0.11, 0.002]), f"ASHLAR mismatch {worst}")
    # Native pixels from field 0 of cycle 9. No restitching or resizing.
    h, w = groups[0]["size"]
    data = np.stack(
        [
            plane(groups[0], 0, c)[
                h // 2 - 256 : h // 2 + 256, w // 2 - 256 : w // 2 + 256
            ]
            for c in range(4)
        ]
    )
    crop = dest / "field0.ome.tif"
    names = ["DNA_9", "CD4", "KERATIN", "CD14"]
    tf.imwrite(
        crop,
        data,
        photometric="minisblack",
        ome=True,
        metadata={"axes": "CYX", "Channel": {"Name": names}},
    )
    view = import_stitched(
        crop,
        dest / "crop",
        pixel=groups[0]["pixel"],
        anchor=0,
        device=device,
        log=quiet,
    )
    out = dest / "model"
    model = segment(view, out, model="nuclei", diameter=17, device=device, log=quiet)
    require(
        model["count"] > 0 and model["model_device"].split(":")[0] == device,
        "Cellpose device or mask mismatch",
    )
    if device == "cuda":
        require(model["cuda_forward_batches"] > 0, "No observed CUDA forwards")
    count, batches = control(view, tf.imread(out / "labels.tif"), data, device)
    return {
        "raw_cycles": [9, 10],
        "fields": indices,
        "max_shift_difference_px": float(worst[0]),
        "max_error_difference": float(worst[1]),
        "cellpose_crop_yx": [512, 512],
        "field": 0,
        "cycle": 9,
        "objects": model["count"],
        "model_device": model["model_device"],
        "cuda_forward_batches": model["cuda_forward_batches"],
        "means_checked": count,
        "cuda_reduction_batches": batches,
    }


def queue(inputs, output, device, paired):
    root = inputs / "Inputs" if paired else inputs
    pilot = paired and device == "cpu"
    manifest = batch._manifest(root / ("pilot4.json" if pilot else "batch.json"))
    # Use the resolved plan in memory. Never modify a source manifest.
    for row in manifest["slides"]:
        row["options"]["device"] = device
        for item in row["append"]:
            item["device"] = device
    state = batch.run(manifest, output, log=quiet, schedule={"max_parallel": 1})
    errors = [
        (s["id"], s["error"]) for s in state["slides"] if s["status"] != "complete"
    ]
    require(state["status"] == "complete" and not errors, str(errors))
    slides = state["slides"]
    require(
        len(slides) == (4 if pilot else 24 if paired else 50), "Unexpected queue length"
    )
    batches = means = 0
    for row in slides:
        v = VirtualImage(row["project"])
        require(v.settings["device"] == device, "Unexpected saved device")
        if paired:
            alignment = v.meta["alignment"][1]
            require(
                alignment["device"] == device
                and not alignment["manual"]
                and alignment["windows"],
                "Missing automatic alignment",
            )
            for path in (output / row["id"] / "quant/project", row["project"]):
                folder = current(VirtualImage(path))
                meta = read(folder / "measurements.json")
                check_backend(meta["reduction"], device)
                require(
                    meta["measured_channels"] == 4,
                    "Expected four measurements per object per acquisition",
                )
                batches += meta["reduction"]["batches"]
                means += meta["objects"] * 4
            if pilot:
                expected = pd.read_csv(inputs / "Expected/cells" / (row["id"] + ".csv"))
                actual = pd.read_csv(current(v) / "cells.csv")
                np.testing.assert_allclose(
                    actual[expected.columns], expected, atol=1e-8, rtol=0
                )
        else:
            # Quick50 normally has no segmentation. Test quantification as an
            # additional control on four fixed regions, independent of QC.
            labels = np.zeros((v.h, v.w), np.uint16)
            for i in range(4):
                y, x = 12 + 80 * (i // 2), 16 + 96 * (i % 2)
                labels[y : y + 48, x : x + 56] = i + 1
            data = tf.imread(inputs / "inputs" / (row["id"] + ".ome.tif"))
            n, k = control(v, labels, data, device)
            batches += k
            means += n
    if pilot:
        checked = {}
    elif paired:
        checked = check_batch24(inputs, output)
        require(checked["means_checked"] == means, "Incomplete measurements")
    else:
        checked = check_quick50(inputs, output)
    repeated = batch.run(None, output, log=quiet)
    require(
        repeated["status"] == "complete"
        and all(r["steps"] == r["skipped"] for r in repeated["slides"]),
        "Replay missed stages",
    )
    return {
        **checked,
        "slides": len(slides),
        "pilot": pilot,
        "device": device,
        "means_checked": means,
        "cuda_reduction_batches": batches,
        "reused_stages": sum(len(r["skipped"]) for r in repeated["slides"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fresh run directory")
    parser.add_argument(
        "--cache", type=Path, help="Existing Exemplar-002 parent of raw/ (read only)"
    )
    parser.add_argument(
        "--inputs",
        type=Path,
        help="Existing extracted Batch24 and Mosaic_Quick50 parent",
    )
    parser.add_argument(
        "--cpu-smoke",
        action="store_true",
        help="Use CPU with the four-field Batch24 pilot",
    )
    args = parser.parse_args()
    cv2.setNumThreads(1)
    torch.set_num_threads(1)
    device = accelerate.require_device("cpu" if args.cpu_smoke else "cuda")
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    fixtures = args.inputs or dest / "fixtures"
    if args.inputs is None:
        prepare(fixtures)
    info = {
        "version": batch.VERSION,
        "platform": platform.system(),
        "torch": str(torch.__version__),
        "source": os.getenv("PREP_COMMIT", "local"),
        "device": device,
        "gpu": None if args.cpu_smoke else accelerate.capabilities(),
        "cuda_runtime": torch.version.cuda,
    }
    print(json.dumps(info), flush=True)
    for name, fn, params in [
        ("exemplar002", exemplar, (dest, args.cache, device)),
        ("batch24", queue, (fixtures / "Batch24", dest / "batch24", device, True)),
        (
            "quick50",
            queue,
            (fixtures / "Mosaic_Quick50", dest / "quick50", device, False),
        ),
    ]:
        print("Testing", name, flush=True)
        if device == "cuda":
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
        start = time.perf_counter()
        result = fn(*params)
        if device == "cuda":
            torch.cuda.synchronize()
            result["peak_torch_allocated_bytes"] = torch.cuda.max_memory_allocated()
        result["check_seconds"] = round(time.perf_counter() - start, 3)
        print(name, json.dumps(result), flush=True)
        info[name] = result
        save(dest / "report.json", info)
    info.update(passed=True, cuda_validated=device == "cuda")
    save(dest / "report.json", info)
    print("Passed", device, dest / "report.json", flush=True)


if __name__ == "__main__":
    main()
