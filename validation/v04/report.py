"""Build a local HTML comparison from the measured tables and native DNA crops."""

import base64
import csv
import json
from pathlib import Path

import numpy as np
import tifffile as tf


def load(name):
    return json.loads(Path(name).read_text(encoding="utf8"))


def encode(a):
    if a.max() > 65535:
        raise ValueError("Expected label IDs to fit 16 bits in this example.")
    return base64.b64encode(np.asarray(a, dtype="<u2").tobytes()).decode()


summary = load("comparison.json")
crops = load("crops.json")
canvas = tf.memmap("eight/analysis/labels.tif", mode="r")
for i, row in enumerate(crops):
    x, y = row["center_xy"]
    with np.load(f"crop{i}.npz") as a:
        for name in ("virtual", "original", "virtual_mask", "original_mask"):
            row[name] = encode(a[name])
        row["limits"] = a["limits"].tolist()
    row["full"] = encode(canvas[y - 256 : y + 256, x - 256 : x + 256])
with open("per_marker.csv") as f:
    markers = list(csv.DictReader(f))
data = json.dumps(
    dict(s=summary, crops=crops, markers=markers),
    separators=(",", ":"),
    allow_nan=False,
).replace("<", "\\u003c")
html = Path(__file__).with_name("report_template.html").read_text(encoding="utf8")
Path("Mosaic_Prep_Exemplar-002_Comparison.html").write_text(
    html.replace("__EXPERIMENT__", data), encoding="utf8"
)
