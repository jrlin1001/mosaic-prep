"""Exemplar-002 cycles 8–10 on CPU, using cycle 9 to register cycle 10.

Run from the repository root with the project on PYTHONPATH.
Provide a conventional Exemplar-002 tree with markers.csv, raw/ and
illumination/ and a fresh directory for the three successive revisions.
"""

import argparse
import csv
import os
import shutil
from pathlib import Path
from time import perf_counter

import cv2
import pandas as pd

import adaptive
from registration_qc import scan
from project import build
from segment import sha
from source import save
from virtual import VirtualImage
from workflow import analyze, current


def subset(source, root):
    # Keep the input immutable, including the full ten-cycle marker sheet.
    for name in ("raw", "illumination"):
        (root / name).mkdir(parents=True)
    with (source / "markers.csv").open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = [r for r in reader if int(r["cycle_number"]) in (8, 9, 10)]
        if len(rows) != 12:
            raise ValueError(
                "Expected four marker rows for each of cycles 8, 9 and 10."
            )
        with (root / "markers.csv").open("x", encoding="utf8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    cycles = []
    for i in (8, 9, 10):
        prefix = f"exemplar-002-cycle-{i:02d}"
        raw = Path("raw") / (prefix + ".ome.tiff")
        for p in (
            raw,
            *[
                Path("illumination") / (prefix + f"-{mode}.tif")
                for mode in ("ffp", "dfp")
            ],
        ):
            try:
                os.link(source / p, root / p)
            except OSError:
                shutil.copy2(source / p, root / p)
        cycles.append(root / raw)
    return cycles


def validate(root):
    stages = [VirtualImage(root / name) for name in ("08", "09", "10")]
    first = stages[0]
    reference_mask = sha(current(first) / "labels.tif")
    table = pd.read_csv(current(first) / "cells.csv", float_precision="round_trip")
    metrics = []
    for j, (prev, v) in enumerate(zip(stages, stages[1:]), 1):
        assert (v.h, v.w) == (first.h, first.w)
        assert v.meta["alignment"][:j] == prev.meta["alignment"]
        assert reference_mask == sha(current(v) / "labels.tif")
        measured = pd.read_csv(current(v) / "cells.csv", float_precision="round_trip")
        pd.testing.assert_frame_equal(table, measured[table.columns], check_exact=True)
        table = measured
        qc = adaptive.latest(v)
        record = qc["cycles"][-1]
        assert qc["reused_channels"] == 4 * j and qc["measured_channels"] == 4
        assert (record["reference"], record["moving"]) == (4 * (j - 1), 4 * j)
        assert (
            record["reference_marker"] == f"DNA_{7 + j}"
            and record["marker"] == f"DNA_{8 + j}"
        )
        fields = pd.read_csv(
            v.folder / "adaptive" / f"cycle-{j + 1:03d}" / "registration.csv"
        )
        assert len(fields) == record["fields"] == 30
        metrics.append(
            dict(
                reference=record["reference_marker"],
                moving=record["marker"],
                fields=len(fields),
                estimated_fields=len(v.meta["alignment"][j].get("estimated", [])),
                median_residual_px=record["median_shift"],
                median_ncc=float(fields["ncc"].median()),
                reliable_fields=int(fields["reliable"].sum()),
                flagged_fields=record["flagged"],
                flags=fields.loc[fields["flag"], "reason"].value_counts().to_dict(),
                tissue_fractions=record["fractions"],
                cell_counts=record["cell_counts"],
                coverage_mode=record["coverage_mode"],
                reused_channels=qc["reused_channels"],
                measured_channels=qc["measured_channels"],
            )
        )
    review = pd.read_csv(
        v.folder / "adaptive" / qc["review_table"], float_precision="round_trip"
    )
    for rec in qc["cycles"]:
        j = rec["cycle"] - 1
        omit = review[rec["status_column"]].isin(["candidate", "uncovered"])
        markers = v.names[4 * j : 4 * j + 4]
        assert review.loc[omit, markers].isna().all().all()
        pd.testing.assert_frame_equal(
            table.loc[~omit, markers], review.loc[~omit, markers], check_exact=True
        )
    # Spot cumulative error by comparing the final marker to the original
    # reference without changing any positions or the adaptive report.
    check = scan(v, 0, 8)
    fields = pd.read_csv(check["csv"], float_precision="round_trip")
    assert len(fields) == 30
    return dict(
        first_to_last=dict(
            reference=v.names[0],
            moving=v.names[8],
            fields=len(fields),
            median_residual_px=check["median_shift"],
            median_ncc=float(fields["ncc"].median()),
            reliable_fields=int(fields["reliable"].sum()),
            flagged_fields=check["flagged"],
            flags=fields.loc[fields["flag"], "reason"].value_counts().to_dict(),
        ),
        dataset="Exemplar-002",
        cycles=[8, 9, 10],
        device="cpu",
        shape_yx=[v.h, v.w],
        segmentation="watershed, diameter 17 px, cycle 8 DNA",
        calibration="supplied flat and dark fields",
        objects=len(table),
        mask_sha256=reference_mask,
        markers=v.names,
        checks=metrics,
        prior_tables_exact=True,
        mask_unchanged=True,
        review_blanked_values=qc["blanked_values"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    inputs = subset(args.source.resolve(), root / "input")
    elapsed = {}
    start = perf_counter()
    build(
        inputs[0],
        root / "08",
        dict(anchor=0, correction="supplied", workers=2, device="cpu"),
    )
    v = VirtualImage(root / "08")
    analyze(
        v,
        dict(
            segmentation=dict(model="watershed", channel=0, diameter=17),
            measurement=dict(detail=False),
        ),
    )
    elapsed["base_08"] = round(perf_counter() - start, 3)
    for j, channel in enumerate((0, 4), 1):
        start = perf_counter()
        v = adaptive.extend(
            v,
            inputs[j],
            root / f"{8 + j:02d}",
            reference_channel=channel,
            moving_anchor=0,
            correction="supplied",
            device="cpu",
        )
        elapsed[f"append_{8 + j:02d}"] = round(perf_counter() - start, 3)
    results = validate(root)
    save(root / "results.json", dict(results, wall_seconds=elapsed))
    print(results)


if __name__ == "__main__":
    main()
