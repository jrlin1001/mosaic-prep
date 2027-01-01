"""Validate an extracted AppendDemo-1.0 with this installation of Mosaic Prep.

python validation/append_demo/run.py AppendDemo NewResults --report report.json
"""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import tifffile as tf

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
STEPS = ["import", "append-001", "append-002", "story", "ome"]
NAMES = [
    "DNA_1",
    "PanCK",
    "CD45",
    "CD31",
    "DNA_2",
    "CD3",
    "CD8",
    "Ki67",
    "DNA_3",
    "CD20",
    "CD68",
    "SMA",
]


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def snapshot(root, steps):
    files = {}
    for step in steps:
        stage = root / step
        require(
            (stage / ".checkpoint.json").is_file(), f"Missing checkpoint for {step}"
        )
        for path in stage.rglob("*"):
            if path.is_file():
                files[path.relative_to(root)] = (digest(path), path.stat().st_mtime_ns)
    return files


def process(*args):
    # -I excludes caller paths and user packages. Add only the installed Prep
    # directory when executing batch.py. Never run code from the input folder.
    env = dict(
        os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"
    )
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-u", *args],
        cwd=APP,
        env=env,
        check=True,
    )


def fixture(example):
    """Guard against the generator and its answers drifting together."""
    for line in (example / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        checksum, name = line.split("  ", 1)
        path = (example / name).resolve()
        require(path.is_relative_to(example) and digest(path) == checksum,
                f"Changed input: {name}")
    require(read(example / "truth/design.json") == read(HERE / "truth/design.json"),
            "Unexpected simulation design")
    require(rows(example / "truth/positions.csv") == rows(HERE / "truth/positions.csv"),
            "Unexpected tile origins")
    known = rows(HERE / "truth/means.csv")
    for actual, ref in zip(rows(example / "truth/means.csv"), known, strict=True):
        # Floating-point rounding at a quantization boundary can change a few
        # simulated pixels between CPU builds. The label geometry is fixed.
        require(actual.keys() == ref.keys() and all(
            abs(float(actual[k]) - float(v)) <= 1 if k in NAMES else actual[k] == v
            for k, v in ref.items()), f"Unexpected ground truth for cell {ref['CellID']}")


def queue(example, output):
    manifest = example / "batch.json"
    require(
        read(manifest) == read(HERE / "batch.json"),
        "Use the unmodified AppendDemo-1.0 batch.json.",
    )
    demo = output / "Demo"
    command = (
        "import sys,runpy,os; sys.path.insert(0,os.getcwd()); "
        "sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')"
    )

    def run(source, *options, completed, skipped):
        expected = "complete" if completed == len(STEPS) else "paused"
        process("-c", command, APP / "batch.py", source, output, *options)
        state = read(output / "batch.json")
        require(len(state["slides"]) == 1, "Expected one Demo slide.")
        item = state["slides"][0]
        require(
            state["status"] == item["status"] == expected
            and item["id"] == "Demo"
            and not item["error"]
            and item["steps"] == STEPS
            and item["done"] == STEPS[:completed]
            and item["skipped"] == STEPS[:skipped]
            and item["current"]
            == (None if expected == "complete" else STEPS[completed]),
            f"Unexpected batch progress: {item['done']} / {item['skipped']}",
        )
        return item

    paused = run(manifest, "--pause-after", "2", completed=2, skipped=0)
    require(
        not any((demo / s).exists() for s in STEPS[2:]),
        "Batch ran beyond the requested pause.",
    )
    first = snapshot(demo, paused["done"])
    resumed = run("-", completed=5, skipped=2)
    require(
        snapshot(demo, paused["done"]) == first, "Resume changed a completed stage."
    )
    complete = snapshot(demo, resumed["done"])
    repeated = run("-", completed=5, skipped=5)
    require(
        snapshot(demo, repeated["done"]) == complete,
        "Repeat changed a completed stage.",
    )
    process("-S", HERE / "check_run.py", output, "--example", example)
    return repeated, {
        "resumed_stages": len(resumed["skipped"]),
        "skipped_on_repeat": len(repeated["skipped"]),
        "verified_files": len(complete),
    }


def images(example, item, cells, table):
    """Recompute means from exported pixels without using Prep's image or quantification code."""
    original = rows(example / "reference/cells.csv")
    labels = tf.imread(example / "reference/nuclei.tif")
    require(
        np.array_equal(labels, tf.imread(cells / "labels.tif")), "Changed mask pixels"
    )
    require(
        labels.shape == (1248, 1536) and labels.dtype == np.uint32,
        "Unexpected mask layout",
    )
    n = len(table)
    require(n == len(original) == 2780 and labels.max() == n, "Unexpected cell count")
    counts = np.bincount(labels.ravel())[1:]
    require((counts > 0).all(), "Gaps in mask IDs")
    for i, (a, b) in enumerate(zip(original, table), 1):
        require(
            int(b["CellID"]) == i and int(b["Area"]) == counts[i - 1],
            f"Incorrect cell {i}",
        )
        require(
            all(float(a[k]) == float(b[k]) for k in a), f"Changed reference cell {i}"
        )
    ome = Path(item["ome"])
    with (
        tf.TiffFile(ome) as f,
        tf.TiffFile(example / "reference/slide.ome.tiff") as ref,
    ):
        series = f.series[0]
        require(
            f.is_ome
            and series.axes == "CYX"
            and series.shape == (12, *labels.shape)
            and series.dtype == np.uint16
            and len(series.pages) == 12,
            "Wrong output OME layout",
        )
        xml = ElementTree.fromstring(f.ome_metadata)
        names = [c.get("Name") for c in xml.findall(".//{*}Channel")]
        require(names == NAMES, "Wrong OME channel order")
        pixels = xml.find(".//{*}Pixels")
        require(
            all(
                float(pixels.get(k)) == 0.5 for k in ("PhysicalSizeX", "PhysicalSizeY")
            ),
            "Wrong OME calibration",
        )
        for j, name in enumerate(names):
            plane = series.pages[j].asarray()
            if j < 4:
                require(
                    np.array_equal(plane, ref.pages[j].asarray()),
                    f"Changed {name} pixels",
                )
            means = np.bincount(labels.ravel(), weights=plane.ravel())[1:] / counts
            values = [float(r[name]) for r in table]
            require(
                np.array_equal(means, values),
                f"Exported {name} differs from the measured table",
            )
    story = Path(item["story"])
    meta = read(story.with_suffix(".json"))
    require(
        meta["channels"] == NAMES
        and meta["bytes"] == story.stat().st_size > 0
        and (meta["height"], meta["width"]) == (624, 768)
        and meta["tiles"] > 0,
        "Missing or inconsistent story",
    )
    return {
        "cells": n,
        "measured_means": n * len(names),
        "retained_means": n * 4,
        "channels": names,
        "shape_yx": list(labels.shape),
        "ome_bytes": ome.stat().st_size,
        "story_bytes": meta["bytes"],
    }


def review(example, project, table):
    root = project / "adaptive"
    summary = read(root / "summary.json")
    annotated = rows(root / "cells_review.csv")
    truth = rows(example / "truth/means.csv")
    require(len(annotated) == len(truth) == len(table), "Wrong review row count")
    require([c["cycle"] for c in summary["cycles"]] == [2, 3], "Missing adaptive cycle")
    missing = 0
    stats = {}
    for cycle in summary["cycles"]:
        c = cycle["cycle"]
        flags = rows(root / f"cycle-{c:03d}/tissue/cells.csv")
        require(len(flags) == len(table), "Incomplete QC table")
        counts = Counter(r["status"] for r in flags)
        require(
            counts == Counter(cycle["cell_counts"]), f"Wrong QC counts in cycle {c}"
        )
        for flag, row in zip(flags, annotated):
            require(
                flag["CellID"] == row["CellID"]
                and flag["status"] == row[cycle["status_column"]],
                f"Misaligned QC rows in cycle {c}",
            )
        stats[str(c)] = cycle["cell_counts"]
    hits = misses = false_hits = 0
    for raw, row, known in zip(table, annotated, truth):
        require(raw["CellID"] == row["CellID"] == known["CellID"], "Changed review IDs")
        candidate = row["QC_cycle_003"] == "candidate"
        full = float(known["loss_fraction"]) == 1
        hits += candidate and full
        misses += not candidate and full
        false_hits += candidate and not full
        for k, value in raw.items():
            c = NAMES.index(k) // 4 + 1 if k in NAMES else 1
            hide = c > 1 and row[f"QC_cycle_{c:03d}"] in {"candidate", "uncovered"}
            require(
                (row[k] == "" if hide else float(value) == float(row[k])),
                f"Incorrect review value for {k} in cell {raw['CellID']}",
            )
            missing += hide
    require(
        stats["2"]["candidate"] == 0 and hits + misses == 103 and not false_hits,
        "Unexpected synthetic loss calls",
    )
    require(
        missing == summary["blanked_values"] == 4 * hits,
        "Unexpected number of blank review values",
    )
    return {
        "qc_counts": stats,
        "blanked_values": missing,
        "fully_blank_hits": hits,
        "fully_blank_missed": misses,
        "false_hits": false_hits,
    }


def registration(example, project):
    truth = rows(example / "truth/positions.csv")
    alignment = read(project / "project.json")["alignment"]
    direct = 0
    maxima = []
    for c in (2, 3):
        expected = [r for r in truth if int(r["cycle"]) == c]
        audit = alignment[c - 1]
        direct += len(audit["ncc"]) - len(audit["estimated"])
        maxima.append(
            max(
                math.dist(pos, [float(r["y"]), float(r["x"])])
                for pos, r in zip(audit["positions_yx"], expected, strict=True)
            )
        )
    require(direct == 40 and max(maxima) < 0.25, "Registration outside demo tolerances")
    return {"direct_matches": direct, "max_error_px_by_cycle": maxima}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", type=Path, metavar="INPUT_DIRECTORY")
    parser.add_argument("output", type=Path, metavar="NEW_OUTPUT_FOLDER")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    runtime = APP.parent / "runtime"
    if Path(sys.executable).resolve() == (runtime / "python.exe").resolve():
        for module in (np, tf):
            require(
                Path(module.__file__).resolve().is_relative_to(runtime.resolve()),
                f"Expected bundled {module.__name__}. Launch runtime/python.exe -I.",
            )
    start = time.monotonic()
    example, output = args.example.resolve(), args.output.resolve()
    report = args.report.resolve() if args.report else output / "report.json"
    require(
        not output.exists() and not report.exists(),
        "Choose new output and report paths.",
    )
    require(
        not output.is_relative_to(example) and not report.is_relative_to(example),
        "Keep the extracted example separate from results.",
    )
    require(
        (example / "batch.json").is_file() and (HERE / "check_run.py").is_file(),
        "Expected the extracted example and the installed check_run.py.",
    )
    fixture(example)
    item, progress = queue(example, output)
    project = Path(item["project"])
    cells = project / read(project / "analysis.json")["run"]
    table = rows(cells / "cells.csv")
    result = dict(
        schema=1,
        fixture="AppendDemo-1.0",
        passed=True,
        version=read(output / "batch.json")["version"],
        platform=platform.system(),
        python=platform.python_version(),
        **progress,
        **images(example, item, cells, table),
        **registration(example, project),
        **review(example, project, table),
        elapsed_seconds=round(time.monotonic() - start, 3),
    )
    text = json.dumps(result, indent=2, allow_nan=False)
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("x", encoding="utf8") as f:
        f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        subprocess.CalledProcessError,
    ) as error:
        sys.exit(f"AppendDemo validation failed: {error}")
