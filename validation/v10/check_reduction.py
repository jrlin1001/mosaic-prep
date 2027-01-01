"""Independently check all CUDA means on CUDA-rendered pixels with NumPy."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile as tf

from segment import sha
from virtual import VirtualImage


def compare(v, folder):
    meta = json.loads((folder / "measurements.json").read_text())
    assert meta["mask_sha256"] == sha(folder / "labels.tif")
    assert meta["rounding"] is None and meta["channels"] == v.names
    labels = tf.memmap(folder / "labels.tif", mode="r")
    cells = pd.read_csv(folder / "cells.csv", float_precision="round_trip")
    ids = cells.CellID.to_numpy()
    np.testing.assert_array_equal(ids, np.arange(1, len(cells) + 1))
    np.testing.assert_array_equal(np.bincount(labels.ravel())[1:], cells.Area)
    rows = []
    for c, name in enumerate(v.names):
        sums = np.zeros(len(cells) + 1, dtype=np.float64)
        # Use strips of a different size from the CUDA blocks, including zeros.
        for y in range(0, v.h, 1024):
            block = labels[y : y + 1024]
            plane = v.read(c, 0, y, v.w, len(block))
            sums += np.bincount(block.ravel(), plane.ravel(), minlength=len(sums))
        delta = np.abs(sums[1:] / cells.Area.to_numpy() - cells[name].to_numpy())
        rows.append((name, int(np.count_nonzero(delta)), float(delta.max())))
    return {
        "means": len(cells) * len(rows),
        "different": sum(r[1] for r in rows),
        "max_abs": max(r[2] for r in rows),
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    folder = root / "gpu-shared-mask"
    data = json.loads((folder / "measurements.json").read_text())
    assert data["reduction"]["device"] == "cuda"
    result = compare(VirtualImage(root / "cuda", device="cuda"), folder)
    (root / "report" / "reduction.json").write_text(json.dumps(result))
    print("NUMPY CONTROL", json.dumps(result), flush=True)
    assert result["different"] == 0
