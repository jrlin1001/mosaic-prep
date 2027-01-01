"""Quick local workflow and error checks. Run inside the application environment."""

import tempfile
from pathlib import Path

import numpy as np

from project import build, overview
from sample import generate
from story import make_story
from validate import tiles
from virtual import VirtualImage


def rejects(fn):
    try:
        fn()
    except (ValueError, FileExistsError):
        return
    raise AssertionError("Expected an input check to fail")


with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    raw = base / "source"
    generate(raw)
    hdr = overview(raw)
    assert hdr["fields"] == [16, 16] and hdr["counts"] == [2, 3]
    dest = base / "test"
    rejects(lambda: build(raw, dest, dict(anchor=2)))
    meta = build(raw, dest, dict(correction="fit"))
    assert np.allclose(meta["alignment"][1]["offset_yx"], [5, -7], atol=0.6)
    assert len(meta["fitted_profiles"]) == 5
    v = VirtualImage(dest)
    assert (v.w, v.h) == (832, 832)
    assert (v.read(0, scale=2, corrected=False) != v.read(0, scale=2)).any()
    rejects(lambda: v.read(0, -1, 0, 50, 20))
    rejects(lambda: build(raw, dest, dict(correction="none")))
    out = base / "test.html"
    make_story(v, out, "Synthetic test", [0, 1, 3, 4], 1)
    r = tiles(v, out)
    assert r["matching_level_zero_pixels"] == 4 * v.w * v.h
    rejects(lambda: make_story(v, out, "Test", [0], 2))
    modified = dest / "flat_01_01.tif"
    with modified.open("ab") as f:
        f.write(b"0")
    rejects(v.verify)
    print("PASS", r)
