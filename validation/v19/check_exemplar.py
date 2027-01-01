"""Recalculate the Exemplar-002 cell means over its saved masks using SciPy."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import tifffile as tf
from scipy.ndimage import mean as region_means

from virtual import VirtualImage
from workflow import current


def check(output):
    sample = output / "Exemplar-002"
    image = VirtualImage(sample / "quant" / "project", device="cpu")
    cells = current(image)
    table = pd.read_csv(cells / "cells.csv", float_precision="round_trip")
    labels = tf.memmap(cells / "labels.tif", mode="r")
    assert labels.shape == (image.h, image.w)
    ids = np.arange(1, len(table) + 1)
    np.testing.assert_array_equal(ids, table.CellID)
    np.testing.assert_array_equal(np.unique(labels), np.arange(len(ids) + 1))
    story = (sample / "story" / "story.html").read_text(encoding="utf-8")
    exhibit = json.loads(
        story.split('<script id="payload" type="application/json">')[1].split(
            "</script>"
        )[0]
    )["exhibit"]
    names = [c["Name"] for c in exhibit["Channels"]]
    assert names == list(image.names) and len(names) == 40
    pixels = labels > 0
    masked = labels[pixels]
    np.testing.assert_array_equal(np.bincount(masked)[1:], table.Area)
    plane = np.empty(labels.shape, dtype=image.dtype)
    worst = 0.0
    for index, marker in enumerate(names):
        for y in range(0, image.h, 1024):
            block = plane[y : y + 1024]
            block[:] = image.read(index, 0, y, image.w, len(block))
        means = region_means(plane[pixels], labels=masked, index=ids)
        recorded = table[marker].to_numpy()
        assert np.isfinite(means).all() and np.isfinite(recorded).all()
        np.testing.assert_allclose(means, recorded, rtol=0, atol=1e-8, err_msg=marker)
        worst = max(worst, float(np.abs(means - recorded).max()))
    return dict(
        passed=True,
        dataset="MCMICRO Exemplar-002",
        device="cpu",
        method="SciPy region means on the saved segmentation and Prep virtual image",
        objects=len(ids),
        areas_exact=True,
        story_channel_order_matches=True,
        channels=len(names),
        means_checked=len(names) * len(ids),
        max_absolute_error=worst,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = json.dumps(check(args.output.resolve()), indent=2, allow_nan=False)
    print(result)
    if args.report:
        args.report.write_text(result + "\n", encoding="utf-8")
