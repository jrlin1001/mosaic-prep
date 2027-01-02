"""Reassemble the 2.1.0 benchmark and check it against the reviewed records."""

import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
meta = json.loads((root / "release/v2.1.0.json").read_bytes())
records = root / "validation/v21"
dest = Path(sys.argv[1])
dest.mkdir(exist_ok=True)
archive = dest / "Mosaic_Prep_2.1.0_GPU_Results.zip"
notebook = dest / "Mosaic_Prep_2.1.0_Exemplar002.ipynb"
shutil.copyfile(root / "notebooks" / notebook.name, notebook)
with archive.open("wb") as out:
    for i in range(1, 7):
        part = root / "release/colab-v2.1.0" / f"{archive.name}.{i:03}"
        with part.open("rb") as src:
            shutil.copyfileobj(src, out)
for path, key in [(archive, "benchmark_sha256"), (notebook, "notebook_sha256")]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == meta[key], path
    (dest / (path.name + ".sha256")).write_text(f"{digest}  {path.name}\n", encoding="ascii")

with ZipFile(archive) as z:
    assert z.testzip() is None
    assert z.read(notebook.name) == notebook.read_bytes()
    assert z.read("prep/exemplar-002-sha256.json") == (root / "exemplar-002-sha256.json").read_bytes()
    cells = "out/project/Cells-Exemplar002/"
    for f in records.iterdir():
        if f.suffix == ".md":
            continue
        name = f.name
        if name in ("segmentation.json", "measurements.json"):
            name = cells + name
        elif name not in z.namelist():
            name = "out/" + name
        assert z.read(name) == f.read_bytes(), f
    info = json.loads(z.read("out/hardware.json"))
    assert info["revision"] == meta["commit"] and "Tesla T4" in info["gpu"]
    assert info["rotation"] == "auto" and info["image_compression"] == info["mask_compression"] == "compact"
    for row in csv.DictReader(z.read("timing_comparison.csv").decode().splitlines()):
        timing = json.loads(z.read(f"out/{row['stage']}.json"))
        assert timing["exit"] == 0 and timing["wall_s"] == float(row["wall_s"])
    validation = json.loads(z.read("out/validation.json"))
    assert validation["diff_pixels"] == validation["max_error"] == 0
    assert validation["measurements"] == 43083 * 40
    m = json.loads(z.read(cells + "measurements.json"))
    assert m["objects"] == 43083 and m["measured_channels"] == 40
    assert hashlib.sha256(z.read(cells + "labels.tif")).hexdigest() == m["mask_sha256"]
    assert hashlib.sha256(z.read(cells + "cells.csv")).hexdigest() == m["table_sha256"]
    assert sum(1 for _ in z.open(cells + "cells.csv")) == 43084
print("Verified 40-channel notebook, labels, table and all benchmark records.")
