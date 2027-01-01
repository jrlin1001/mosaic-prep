"""Run the extracted Batch24 and Quick50 fixtures via the local Mosaic Prep API.

Use a fresh results directory. In a Windows bundle, run the packaged interpreter
with --standalone from the directory containing Start Mosaic Prep.exe.
"""

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import platform
import sys
from pathlib import Path

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"
ROOT = (
    Path.cwd() / "app"
    if "--standalone" in sys.argv
    else Path(__file__).resolve().parents[2]
)
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
import pandas as pd
import tifffile as tf
from scipy.ndimage import mean

import batch
from modality_io import transform_points
from validation.v05.windows_exemplar import launch, read, require
from virtual import VirtualImage
from workflow import current


def exercise(client, kit, output, paired):
    """Use exactly the discovery, spreadsheet, planning and run endpoints used by the GUI."""
    inputs = kit / "Inputs" if paired else kit
    count = 24 if paired else 50
    stages = 6 if paired else 3

    def load(kind, path):
        data = client.request("batchInputs", {"kind": kind, "path": path})
        require(not data["warnings"], str(data["warnings"]))
        require(len(data["slides"]) == count, f"Unexpected count from {path.name}")
        return data["slides"]

    discovered = load("folder", inputs if paired else kit / "inputs")
    for ext in ("xlsx", "csv"):
        require(
            load("sheet", inputs / ("samples." + ext)) == discovered,
            f"{kit.name} {ext} differs from folder discovery",
        )
    plan = inputs / "batch.json"
    rows = load("json", plan)
    client.request("batchPlan", {"slides": rows, "check": True})
    for s, d in zip(rows, discovered, strict=True):
        for key in ("id", "path", "kind"):
            require(s[key] == d[key], f"Unexpected {key} in {s['id']}")
        require(
            s["options"]["anchor"] == d["options"]["anchor"],
            f"{s['id']} anchor mismatch",
        )
        if paired:
            require(
                s["options"]["mask"] == d["options"]["mask"]
                and s["histology"]["path"] == d["histology"]["path"]
                and s["append"][0]["path"] == d["append"][0]["path"],
                f"Unexpected paired inputs in {s['id']}",
            )
    state = client.job(
        "batchrun",
        manifest=plan,
        output=output,
        schedule={"max_parallel": 2, "memory_gb": 2},
    )["batch"]
    errors = [
        s["id"] + " " + s["error"] for s in state["slides"] if s["status"] != "complete"
    ]
    require(
        state["status"] == "complete" and not errors, f"{kit.name} incomplete {errors}"
    )
    ids = [s["id"] for s in rows]
    require(
        [s["id"] for s in state["slides"]] == ids, "Slide order or membership changed"
    )
    for item in state["slides"]:
        require(
            len(item["steps"]) == stages
            and item["done"] == item["steps"]
            and not item["skipped"],
            "Unexpected stages for " + item["id"],
        )
    for fmt in ("csv", "html"):
        data = base64.b64decode(
            client.request("batchReport", {"output": output, "format": fmt})["data"],
            validate=True,
        )
        if fmt == "html":
            thumbs = count * (2 if paired else 1)
            require(
                data.count(b"data:image/jpeg;base64,") == thumbs,
                "Missing report thumbnails",
            )
            require(data.count(b"<article>") == count, "Missing slide summaries")
        else:
            report = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
            require(
                [s["slide_id"] for s in report] == ids
                and all(s["status"] == "complete" for s in report),
                "Bad cohort QC export",
            )
        (output.parent / (kit.name + "." + fmt)).write_bytes(data)
    repeat = client.job(
        "batchrun",
        resume=True,
        output=output,
        schedule={"max_parallel": 1, "memory_gb": 2},
    )["batch"]
    require(
        repeat["status"] == "complete"
        and [s["id"] for s in repeat["slides"]] == ids
        and all(s["skipped"] == s["done"] == s["steps"] for s in repeat["slides"]),
        f"{kit.name} did not reuse all stages",
    )
    return dict(
        slides=count,
        stages=stages * count,
        reused=sum(len(s["skipped"]) for s in repeat["slides"]),
        seconds=state["elapsed_s"],
        peak_parallel=state["peak_parallel"],
        stories=count,
        thumbnails=thumbs,
        folder_csv_excel_match=True,
    )


def story_qc(root, names, anchor):
    text = (root / "story/story.html").read_text(encoding="utf8")
    tag = '<script id="payload" type="application/json">'
    require(tag in text, f"{root.name} missing story data")
    obj = json.loads(text.split(tag, 1)[1].split("</script>", 1)[0])
    require(
        obj["tiles"] and [c["Name"] for c in obj["exhibit"]["Channels"]] == names,
        f"{root.name} invalid story",
    )
    qc = read(root / "image_qc/report/summary.json")
    require(
        qc["sampled_windows"] == 4
        and qc["anchor"] == anchor
        and [c["marker"] for c in qc["channels"]] == names,
        f"{root.name} incorrect QC sampling or channel order",
    )
    return {
        (c["marker"], flag.strip())
        for c in qc["channels"]
        for flag in c["flags"].split(",")
        if flag.strip()
    }


def check_batch24(kit, output):
    # Compute means from the two acquired stacks and known label shifts. The
    # fitted alignment and the virtual image reader are not used for the reference.
    markers = ["DNA_1", "PanCK", "CD45", "Ki67", "DNA_2", "CD8", "CD20", "SMA"]
    with (kit / "Expected/qc_targets.csv").open(encoding="utf-8-sig", newline="") as f:
        targets = {(r["id"], r["marker"], r["flag"]) for r in csv.DictReader(f)}
    require(len(targets) == 6, "Batch24 must contain six deliberate QC challenges")
    detected = set()
    total = 0
    max_shift = max_error = 0.0
    points = np.array(
        [
            (x, y)
            for y in (108, 198, 288, 378, 468)
            for x in (126, 212, 298, 384, 470, 556, 642)
        ]
    )
    errors = []
    for row in batch.status(output)["slides"]:
        tag = row["id"]
        src = kit / "Inputs" / tag
        root = output / tag
        truth = read(src / "truth.json")
        require(
            truth["synthetic"] and truth["id"] == tag and truth["channels"] == markers,
            f"Unexpected truth for {tag}",
        )
        project = VirtualImage(root / "histology/project", device="cpu")
        cells = current(project)
        labels = tf.imread(src / "labels.tif")
        np.testing.assert_array_equal(
            labels,
            tf.imread(cells / "labels.tif"),
            err_msg=f"{tag} label pixels changed",
        )
        dx, dy = np.array(truth["fixed_to_cycle2_xy"])[:, 2].astype(int)
        displacement = float(np.linalg.norm(project.positions[1][0][::-1] + [dx, dy]))
        require(
            displacement < 0.1, f"{tag} incorrect cycle alignment ({displacement} px)"
        )
        max_shift = max(max_shift, displacement)
        ids = np.arange(1, truth["objects"] + 1)
        total += len(ids)
        result = pd.read_csv(cells / "cells.csv", float_precision="round_trip")
        np.testing.assert_array_equal(result.CellID, ids, err_msg=tag)
        old = current(VirtualImage(root / "quant/project", device="cpu"))
        prior = pd.read_csv(old / "cells.csv", float_precision="round_trip")
        pd.testing.assert_frame_equal(prior, result[prior.columns], check_exact=True)
        expected = pd.read_csv(
            kit / "Expected/cells" / (tag + ".csv"), float_precision="round_trip"
        )
        np.testing.assert_array_equal(expected.CellID, ids, err_msg=tag)
        for j, region in enumerate((labels, np.roll(labels, (dy, dx), axis=(0, 1)))):
            stack = tf.imread(src / f"cycle{j + 1}.ome.tif")
            require(
                stack.shape == (4, 576, 768) and stack.dtype == np.uint16,
                f"{tag} invalid acquisition",
            )
            for k, plane in enumerate(stack):
                name = markers[j * 4 + k]
                ref = mean(plane, labels=region, index=ids)
                actual = result[name].to_numpy()
                for values in (actual, expected[name].to_numpy()):
                    np.testing.assert_allclose(
                        values,
                        ref,
                        atol=1e-8,
                        rtol=0,
                        equal_nan=False,
                        err_msg=f"{tag} {name}",
                    )
                max_error = max(max_error, float(np.abs(actual - ref).max()))
        fit = read(root / "histology/summary.json")
        require(
            fit["reviewed"] is False
            and fit["section"] == "same"
            and fit["marker"] == "DNA_1",
            f"{tag} fit status or reference changed",
        )
        file = root / "histology/project" / fit["fit_id"] / "transform.json"
        require(
            hashlib.sha256(file.read_bytes()).hexdigest() == fit["digest"],
            f"{tag} H&E transform changed",
        )
        moving = (
            np.c_[points, np.ones(len(points))] @ np.asarray(truth["fixed_to_he_xy"]).T
        )
        diff = np.linalg.norm(transform_points(read(file), moving) - points, axis=1)
        require(
            diff.max() < 1.5 and diff.mean() < 1,
            f"{tag} H&E error too high ({diff.max()} px)",
        )
        errors.extend(diff)
        detected.update((tag, m, f) for m, f in story_qc(root, markers, 0))
    require(
        total == 9992 and len(errors) == 840, "Missing Batch24 objects or landmarks"
    )
    require(
        targets <= detected, f"Batch24 missed QC targets {sorted(targets - detected)}"
    )
    return dict(
        objects=total,
        means_checked=total * 8,
        max_abs_mean_error=max_error,
        labels_preserved=True,
        qc_targets=len(targets),
        cycle_max_error_px=max_shift,
        he_probe_count=len(errors),
        he_mean_error_px=float(np.mean(errors)),
        he_max_error_px=float(np.max(errors)),
        fits_awaiting_review=len(errors) // len(points),
    )


def check_quick50(kit, output):
    with (kit / "expected_qc.csv").open(encoding="utf-8-sig", newline="") as f:
        expected = {row["slide_id"]: row for row in csv.DictReader(f)}
    flags = []
    planes = 0
    for s in batch.status(output)["slides"]:
        tag = s["id"]
        spec = expected[tag]
        anchor = int(spec["dapi_index"])
        names = [spec["channel_0"], spec["channel_1"]]
        require(
            names[anchor] == "DAPI" and names[1 - anchor] == "CD45",
            f"{tag} wrong marker order",
        )
        raw = tf.imread(kit / "inputs" / (tag + ".ome.tif"))
        require(
            raw.shape == (2, 160, 192) and raw.dtype == np.uint16,
            f"{tag} invalid Quick50 acquisition",
        )
        require(
            np.count_nonzero(raw[1 - anchor] == 65535)
            == int(spec["saturated_cd45_pixels"]),
            f"{tag} changed clipping control",
        )
        image = VirtualImage(s["project"], device="cpu")
        for i, plane in enumerate(raw):
            np.testing.assert_array_equal(
                plane, image.read(i), err_msg=f"{tag} {names[i]}"
            )
            planes += 1
        qc = story_qc(output / tag, names, anchor)
        clipped = ("CD45", "Clipping") in qc
        require(
            clipped == (spec["expected_cd45_clipping"] == "yes")
            and ("DAPI", "Clipping") not in qc,
            f"{tag} unexpected clipping flag",
        )
        if clipped:
            flags.append(tag)
    require(
        flags == [f"Case-{n:03d}" for n in range(10, 51, 10)],
        "Quick50 missed clipping cases",
    )
    return dict(planes_checked=planes, clipping=flags)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs", type=Path, help="Parent folder of Batch24 and Mosaic_Quick50"
    )
    parser.add_argument("output", type=Path, help="New directory for the two queues")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--standalone", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    result = dict(
        platform=platform.system(),
        version=batch.VERSION,
        synthetic=True,
        executable="Start Mosaic Prep.exe" if args.standalone else "app.py",
    )
    dest = args.output.resolve()
    dest.mkdir(exist_ok=False, parents=True)
    with launch(dest, source=not args.standalone) as client:
        for key, name, check in (
            ("batch24", "Batch24", check_batch24),
            ("quick50", "Mosaic_Quick50", check_quick50),
        ):
            kit = args.inputs.resolve() / name
            queue = dest / name
            print(f"Testing {name}", flush=True)
            summary = exercise(client, kit, queue, key == "batch24")
            summary.update(check(kit, queue))
            result[key] = summary
            print(f"{name} passed", flush=True)
    result["passed"] = True
    text = json.dumps(result, indent=2, allow_nan=False)
    args.report.parent.mkdir(exist_ok=True, parents=True)
    args.report.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
