"""Real native crops and full-slide watershed, expansion and quantification on CPU."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import tifffile as tf
from scipy.ndimage import distance_transform_edt

import comparison
from quant import quantify
from segment import segment, sha
from virtual import VirtualImage
from workflow import current

CANDIDATES = [
    dict(model="nuclei", channel=0, diameter=17),
    dict(model="watershed", channel=0, diameter=17),
    dict(model="watershed", channel=0, diameter=17, expansion=4),
]


def check(v, points, output, synthetic=False):
    original = sha(v.folder / "project.json")
    results = comparison.compare(v, points, CANDIDATES)
    for region in results["regions"]:
        for result in region["results"]:
            assert not result.pop("error"), result
            assert result.pop("data")
            result["seconds"] = round(result["seconds"], 3)
            result["coverage"] = round(result["coverage"], 6)
        assert region["results"][1]["objects"] == region["results"][2]["objects"]
        assert region["results"][1]["coverage"] <= region["results"][2]["coverage"]
    baseline = output / "nuclei"
    expanded = output / "expanded"
    seg = segment(v, baseline, **CANDIDATES[1])
    ext = segment(v, expanded, **CANDIDATES[2])
    mask = tf.memmap(baseline / "labels.tif", mode="r")
    proxy = tf.memmap(expanded / "labels.tif", mode="r")
    assert seg["count"] == ext["count"] > 0
    assert seg["kind"] == "nuclei" and ext["kind"] == "cells"
    preserved = 0
    for start in range(0, v.h, 256):
        before = mask[start : start + 256]
        after = proxy[start : start + 256]
        np.testing.assert_array_equal(before[before > 0], after[before > 0])
        preserved += int(np.count_nonzero(before))
    results.update(
        objects=seg["count"],
        nuclear_pixels_preserved=preserved,
        expanded_pixels=int(np.count_nonzero(proxy)),
        shape_yx=[v.h, v.w],
    )
    if synthetic:
        reference = tf.imread(current(v) / "labels.tif")
        results["synthetic_reference_labels"] = int(reference.max())
        results["nuclear_foreground_dice"] = (
            2
            * np.count_nonzero((mask > 0) & (reference > 0))
            / (np.count_nonzero(mask) + np.count_nonzero(reference))
        )
        distance, nearest = distance_transform_edt(mask == 0, return_indices=True)
        expected = mask[tuple(nearest)]
        expected[distance > 4] = 0
        np.testing.assert_array_equal(proxy, expected)
        results["expanded_pixels_verified"] = int(proxy.size)
    del mask, proxy
    quantify(v, expanded, workers=2, detail=False)
    table = pd.read_csv(expanded / "cells.csv")
    assert len(table) == seg["count"]
    assert int(table.Area.sum()) == results["expanded_pixels"]
    assert table.CellID.nunique() == len(table) and table[v.names].notna().all().all()
    results["marker_means_generated"] = len(table) * len(v.names)
    assert sha(v.folder / "project.json") == original
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--synthetic", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, path, points in (
            ("synthetic", args.synthetic, [[500, 500], [1000, 716]]),
            ("exemplar_002", args.project, [[1510, 4620], [2850, 2850]]),
        ):
            folder = root / name
            folder.mkdir()
            v = VirtualImage(path.resolve(), device="cpu")
            result = check(v, points, folder, name == "synthetic")
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / (name + ".json")).write_text(
                json.dumps(dict(candidates=CANDIDATES, **result), indent=2) + "\n",
                encoding="utf8",
            )
            print(name, result)


if __name__ == "__main__":
    main()
