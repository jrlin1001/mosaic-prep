"""Measure every later DNA channel against DNA_1 in a copy of a virtual assembly."""

import argparse
import csv
import json
import shutil
import tempfile
from pathlib import Path
from statistics import median

from registration_qc import anchors, scan
from virtual import VirtualImage


def summarize(result):
    rows = result["rows"]
    reliable = [r for r in rows if r["reliable"]]

    def med(field, items=rows):
        data = [r[field] for r in items if r[field] is not None]
        return median(data) if data else None

    return dict(
        fields=len(rows),
        reliable=len(reliable),
        flagged=result["flagged"],
        median_residual_px=med("shift", reliable),
        median_ncc=med("ncc"),
        median_unsupported_fraction=med("loss"),
    )


def run(src, output):
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        for f in [src / "project.json", *src.glob("flat_*.tif")]:
            shutil.copy2(f, dest / f.name)
        v = VirtualImage(dest, device="cpu")
        indices = anchors(v)
        if [v.names[i] for i in indices] != [f"DNA_{i}" for i in range(1, 11)]:
            raise ValueError("Expected ten Exemplar DNA channels in cycle order.")
        all_rows = []
        summary = {}
        for i in indices[1:]:
            data = scan(v, indices[0], i, log=lambda *args: None)
            summary[v.names[i]] = summarize(data)
            with Path(data["csv"]).open(encoding="utf8", newline="") as f:
                all_rows.extend(csv.DictReader(f))
            print(v.names[i], summary[v.names[i]], flush=True)
        output.mkdir(parents=True)
        with (output / "registration.csv").open("x", encoding="utf8", newline="") as f:
            out = csv.DictWriter(f, list(all_rows[0]))
            out.writeheader()
            out.writerows(all_rows)
        (output / "registration.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    run(args.project, args.output)
