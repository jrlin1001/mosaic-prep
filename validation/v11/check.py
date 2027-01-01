"""Check the QC handoff and virtual correction against two reference datasets."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import pandas as pd
import tifffile
import background, batch, image_qc, review
from virtual import VirtualImage
from workflow import current
from segment import sha


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def check_pixels(v, dest, target, blank, reuse=False):
    t, b = v.names.index(target), v.names.index(blank)
    rule = dict(target=t, blank=b, exposure=1, blank_exposure=1)
    original = sha(v.folder / "project.json")
    modified = background.apply(v, dest, [rule], reuse=reuse)
    preview = background.preview(v, rule, v.w // 2 - 256, v.h // 2 - 256, 512, 512)
    assert preview["before"].startswith("data:image/png") and preview[
        "after"
    ].startswith("data:image/png")
    n = 0
    sums = counts = None
    if reuse:
        labels = tifffile.imread(current(v) / "labels.tif")
        sums = np.zeros(int(labels.max()) + 1)
        counts = np.bincount(labels.ravel())
    for y in range(0, v.h, 512):
        h = min(512, v.h - y)
        box = 0, y, v.w, h
        before = v.read(t, *box)
        control = v.read(b, *box)
        expected = np.maximum(before.astype(np.int64) - control, 0)
        observed = modified.read(t, *box)
        np.testing.assert_array_equal(expected, observed)
        n += int(np.count_nonzero(before != expected))
        if reuse:
            sums += np.bincount(
                labels[y : y + h].ravel(), weights=expected.ravel(), minlength=len(sums)
            )
    assert n > 0 and original == sha(v.folder / "project.json")
    if reuse:
        table = pd.read_csv(current(modified) / "cells.csv")
        ids = table.CellID.to_numpy()
        np.testing.assert_allclose(table[target], sums[ids] / counts[ids], atol=1e-5)
    metrics = image_qc.scan(modified, dest / "qc", grid=4, size=256)
    assert len(metrics["channels"]) == len(v.names)
    assert metrics["channels"][t]["before_p99"] is not None
    assert len(pd.read_csv(dest / "qc/windows.csv")) == 16 * len(v.names)
    return dict(
        target=target,
        control=blank,
        scale=1,
        pixels_verified=v.w * v.h,
        pixels_changed=n,
        fixed_mask_means_verified=0 if not reuse else len(ids),
        channels=len(metrics["channels"]),
        sampled_windows_per_channel=metrics["sampled_windows"],
        sampled_fraction=metrics["sampled_fraction"],
        flagged_channels=metrics["flagged_channels"],
        preview_limits=preview["limits"],
    )


def check_review(v):
    raw = current(v) / "cells.csv"
    expected = v.folder / "adaptive/cells_review.csv"
    fingerprint = sha(raw)
    qc = review.prepare(v, channels=[0], scale=4)
    full = review.prepare(v, channels=[0], scale=4, table_mode="measured")
    assert sha(qc / "cells.csv") == sha(expected) and not (qc / "cells.csv").samefile(
        expected
    )
    assert sha(full / "cells.csv") == fingerprint == sha(raw)
    table = pd.read_csv(qc / "cells.csv")
    meta = read(qc / "source.json")
    counts = table[v.names].count().to_dict()
    assert counts == meta["valid_counts"]
    assert len(table) == 2780 and meta["blanked_values"] == 336
    assert all(
        counts[name] == (2780 if j < 2 else 2696)
        for name, (j, c) in zip(v.names, v.channels)
    )
    return dict(
        objects=len(table),
        blanked=meta["blanked_values"],
        valid_counts=counts,
        status_columns=meta["status_columns"],
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--project",
        type=Path,
        required=True,
        help="Unmodified Exemplar-002, assembled ten-cycle project",
    )
    p.add_argument(
        "--demo", type=Path, required=True, help="Extracted AppendDemo/batch.json"
    )
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    result = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        v = VirtualImage(a.project.resolve(), device="cpu")
        assert len(v.names) == 40 and len(v.groups) == 10
        result["exemplar_002"] = check_pixels(
            v, root / "corrected", "CD4", "A488_background"
        )
        batch.run(a.demo.resolve(), root / "batch")
        v = VirtualImage(root / "batch/Demo/append-002/project", device="cpu")
        result["adaptive_review"] = check_review(v)
        result["synthetic"] = check_pixels(v, root / "synthetic", "CD20", "CD68", True)
    a.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
