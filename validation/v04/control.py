"""Optional integration check. Requires the Cellpose nuclei weights or internet access."""

from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import numpy as np
from sample import generate
from project import build
from virtual import VirtualImage
from workflow import analyze, append, current
from segment import sha

with TemporaryDirectory() as t:
    root = Path(t)
    generate(root / "data")
    for i in [1, 2]:
        target = root / str(i)
        target.mkdir()
        (root / "data" / f"cycle{i:02}").rename(target / f"cycle{i:02}")
    build(root / "1", root / "parent", dict(correction="fit", workers=2))
    v = VirtualImage(root / "parent")
    analyze(v, dict(mode="both"))
    after = append(v, root / "2", root / "child")

    def rows(v):
        with (current(v) / "cells.csv").open() as f:
            return list(csv.DictReader(f))

    a, b = rows(v), rows(after)
    assert a and len(a) == len(b) and len(after.names) == 5
    assert all(
        all(new[k] == value for k, value in old.items()) for old, new in zip(a, b)
    )
    assert sha(current(v) / "labels.tif") == sha(current(after) / "labels.tif")
    assert np.allclose(after.meta["alignment"][1]["offset_yx"], [5, -7], atol=0.6)
    print("PASS", len(b), "objects, all old columns preserved and three channels added")
