"""Side-by-side hardware test for a completed CPU benchmark. Requires NVIDIA CUDA."""

import argparse
import json
from pathlib import Path
import sys

from benchmark import timed, BASE


def run():
    from accelerate import capabilities, require_device
    import torch

    require_device("cuda")
    for name in (
        "source",
        "virtual",
        "virtual.csv",
        "analysis/labels.tif",
        "comparison.json",
    ):
        if not Path(name).exists():
            raise RuntimeError("Complete the CPU benchmark first. Missing " + name)
    if Path("cuda_project").exists():
        raise FileExistsError("Use a fresh benchmark folder for each paired run.")
    timed(
        "cuda_setup",
        [
            BASE.parents[1] / "project.py",
            "source",
            "cuda_project",
            "supplied",
            "--workers",
            "2",
            "--device",
            "cuda",
        ],
    )
    timed("cuda_measure", [__file__, "--measure"])
    import numpy as np
    import pandas as pd
    from virtual import VirtualImage

    a, b = VirtualImage("virtual"), VirtualImage("cuda_project")
    assert (a.names, a.w, a.h) == (b.names, b.w, b.h)
    assert b.settings["device"] == "cuda"
    cpu, gpu = [
        pd.read_csv(f, float_precision="round_trip")
        for f in ("virtual.csv", "cuda.csv")
    ]
    pd.testing.assert_frame_equal(
        cpu.drop(columns=a.names), gpu.drop(columns=b.names), check_exact=True
    )
    positions = np.linalg.norm(np.array(a.positions) - np.array(b.positions), axis=-1)
    diff = (cpu[a.names] - gpu[b.names]).abs()
    pearson = cpu[a.names].corrwith(gpu[b.names])
    stats = pd.DataFrame(
        dict(
            mean_absolute_difference=diff.mean(),
            max_absolute_difference=diff.max(),
            pearson=pearson,
        )
    )
    stats.to_csv("cuda_markers.csv", index_label="marker")

    def read(name):
        return json.loads(Path(name + ".json").read_text())

    steps = {n: read(n) for n in ("cuda_setup", "cuda_measure")}
    total = sum(s["elapsed_seconds"] for s in steps.values())
    baseline = read("comparison")["prep_seconds"]
    result = dict(
        hardware=capabilities(),
        torch=torch.__version__,
        cuda_runtime=torch.version.cuda,
        mask_sha256=read("comparison")["segmentation"]["mask_sha256"],
        steps=steps,
        cpu_seconds=baseline,
        cuda_seconds=total,
        cpu_over_cuda=baseline / total,
        max_position_displacement_px=float(positions.max()),
        median_position_displacement_px=float(np.median(positions)),
        mean_absolute_difference=float(diff.values.mean()),
        min_pearson=float(pearson.min()),
        median_pearson=float(pearson.median()),
        constant_markers=pearson[pearson.isna()].index.tolist(),
    )
    out = json.dumps(result, indent=2, allow_nan=False)
    Path("cuda_comparison.json").write_text(out + "\n")
    print(out)


def measure_cuda():
    import tifffile as tf
    import torch
    from segment import sha
    from virtual import VirtualImage
    from quant import measure

    v = VirtualImage("cuda_project")
    assert v.settings["device"] == "cuda"
    labels = Path("analysis/labels.tif")
    if (
        sha(labels)
        != json.loads(Path("comparison.json").read_text())["segmentation"][
            "mask_sha256"
        ]
    ):
        raise ValueError("Mask differs from the CPU comparison.")
    data = measure(v, tf.memmap(labels, mode="r"), workers=2)
    torch.cuda.synchronize()
    data.to_csv("cuda.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--measure", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if not __debug__:
        sys.exit("Run without -O so validation checks stay enabled.")
    if args.measure:
        measure_cuda()
    else:
        run()
