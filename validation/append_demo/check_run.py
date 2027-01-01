"""Check the three-cycle AppendDemo against its synthetic ground truth."""

import argparse
import csv
import hashlib
import json
import math
import struct
from collections import Counter
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mask_hash(path, height, width):
    # The demo uses one uncompressed uint32 strip. TIFF padding varies by OS.
    data = path.read_bytes()
    magic, version, offset = struct.unpack_from("<2sHI", data)
    require((magic, version) == (b"II", 42), f"Expected classic little-endian TIFF at {path}")
    (count,) = struct.unpack_from("<H", data, offset)
    tags = {}
    for i in range(count):
        tag, _, _, value = struct.unpack_from("<HHII", data, offset + 2 + 12 * i)
        tags[tag] = value
    n = 4 * height * width
    require(
        [tags[t] for t in (256, 257, 258, 259, 279)] == [width, height, 32, 1, n],
        f"Unexpected mask dimensions or encoding at {path}",
    )
    pixels = data[tags[273] : tags[273] + n]
    require(len(pixels) == n, f"Incomplete mask at {path}")
    return hashlib.sha256(pixels).hexdigest()


def check(results, example):
    if results.is_file() and results.name == "project.json":
        results = results.parent
    if not (results / "project.json").exists():
        stages = sorted((results / "Demo").glob("append-*/project"))
        require(stages, "Choose the batch output folder or final project folder.")
        results = stages[-1]
    project = read(results / "project.json")
    cells = results / read(results / "analysis.json")["run"]
    measurements = read(cells / "measurements.json")
    truth = rows(example / "truth/means.csv")
    source = rows(example / "reference/cells.csv")
    measured = rows(cells / "cells.csv")
    require(truth and len(truth) == len(source) == len(measured), "Cell count mismatch")
    names = [k for k in truth[0] if k not in ("CellID", "loss_core", "loss_fraction", "pattern")]
    groups = [g["names"] for g in project["groups"]]
    require(
        len(set(names)) == 12
        and groups == [names[:4], names[4:8], names[8:]]
        and [k for k in measured[0] if k in names] == names
        and [k for k in source[0] if k in names] == names[:4]
        and names == project["settings"]["names"] == measurements["channels"],
        "Expected three groups of four markers in the original order",
    )
    print("Markers:", " | ".join(", ".join(group) for group in groups))
    require(
        digest(cells / "labels.tif") == measurements["mask_sha256"]
        and digest(cells / "cells.csv") == measurements["table_sha256"],
        "The analysis mask or table has changed.",
    )
    mask = mask_hash(cells / "labels.tif", *project["shape"])
    require(
        mask == mask_hash(example / "reference/nuclei.tif", *project["shape"]),
        "The final label pixels differ from the original mask.",
    )
    for i, (a, b, t) in enumerate(zip(source, measured, truth), 1):
        require(
            int(a["CellID"]) == int(b["CellID"]) == int(t["CellID"]) == i, f"Cell ID mismatch on row {i}"
        )
        for key in a:
            require(float(a[key]) == float(b[key]), f"Cell {i} changed in {key}")
    print(f"{len(source)} labels, all original values retained. Mask pixel SHA-256 {mask}")

    positions = rows(example / "truth/positions.csv")
    for cycle in (2, 3):
        expected = sorted(
            (r for r in positions if int(r["cycle"]) == cycle), key=lambda r: (int(r["row"]), int(r["col"]))
        )
        reg = project["alignment"][cycle - 1]
        points = reg["positions_yx"]
        require(len(points) == len(expected) == len(reg["ncc"]) == 20, f"Cycle {cycle} needs 20 fields")
        errors = [math.dist(p, (float(r["y"]), float(r["x"]))) for p, r in zip(points, expected)]
        require(all(map(math.isfinite, errors)), f"Cycle {cycle} has invalid offsets.")
        error = max(errors)
        estimated = len(set(reg["estimated"]))
        require(
            all(score >= 0.20 or i in reg["estimated"] for i, score in enumerate(reg["ncc"])),
            f"Cycle {cycle} has a weak direct match.",
        )
        print(
            f"Cycle {cycle}: {20 - estimated}/20 direct matches, {estimated} estimated, "
            f"max placement error {error:.4f} px"
        )
        # Tolerances here apply only to this clean synthetic example.
        require(estimated == 0 and error < 0.25, f"Check cycle {cycle} registration.")
        for name in groups[cycle - 1]:
            values = [float(row[name]) for row in truth]
            errors = [abs(float(row[name]) - target) for row, target in zip(measured, values)]
            ratio = sum(errors) / max(1, sum(map(abs, values)))
            print(
                f"  {name}: mean absolute error {sum(errors) / len(errors):.3f} intensity "
                f"units ({ratio:.3%} of mean signal), max {max(errors):.3f}"
            )
            require(ratio < 0.005 and max(errors) < 256, f"Check the {name} measurements.")

    def qc(cycle):
        flags = rows(results / f"adaptive/cycle-{cycle:03d}/tissue/cells.csv")
        require(
            [r["CellID"] for r in flags] == [r["CellID"] for r in truth],
            f"The cycle {cycle} QC labels do not match the truth table.",
        )
        return [r["status"] for r in flags]

    baseline = Counter(qc(2))
    print(f"Cycle 2 QC: {baseline['candidate']} candidates among {len(truth)} labels")
    require(baseline["candidate"] == 0, "Unexpected cycle 2 tissue loss.")
    status = qc(3)
    core = Counter(s for s, t in zip(status, truth) if int(t["loss_core"]))
    full = Counter(s for s, t in zip(status, truth) if float(t["loss_fraction"]) == 1)
    partial = Counter(s for s, t in zip(status, truth) if 0 < float(t["loss_fraction"]) < 1)
    hits, total = full["candidate"], sum(full.values())
    false_hits = status.count("candidate") - hits
    print(f"Cycle 3 QC for {sum(core.values())} core labels:", dict(core))
    print(f"  Fully blank labels: {hits}/{total} true hits, {total - hits} missed. Counts:", dict(full))
    print(f"  Other labels: {false_hits}/{len(truth) - total} false hits. Partial overlap:", dict(partial))
    require(
        core
        and core["candidate"] >= 0.95 * sum(core.values())
        and hits >= 0.75 * total
        and false_hits == 0,
        "Check cycle 3 tissue loss.",
    )
    print("PASS - AppendDemo checks completed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, metavar="RESULTS")
    parser.add_argument("--example", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    try:
        check(args.results, args.example)
    except (OSError, ValueError, KeyError, TypeError, IndexError, struct.error) as exc:
        parser.exit(1, f"FAIL - {exc}\n")
