"""Make synthetic repeated IF and histology slides, then check batch output."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2
import numpy as np
import pandas as pd
import tifffile as tf
from scipy.ndimage import mean as region_means

import paired
from modality_io import transform_points
from source import save
from validation.v16 import orion_demo as demo
from virtual import VirtualImage
from workflow import current

# Translation of cycle 2, H&E rotation in degrees, translation and scale.
CASES = [
    ((13, -9), 7.0, (8, -5), 1.0),
    ((-7, 14), -5.0, (14, 8), 1.012),
    ((18, 6), 3.5, (-12, 11), 0.987),
    ((-12, -16), -9.0, (-9, -7), 1.0),
]


def generate(root):
    root.mkdir(parents=True, exist_ok=False)
    slides = []
    for i, (cycle_xy, angle, he_xy, scale) in enumerate(CASES, 1):
        tag = f"Orion-{i:02}"
        folder = root / tag
        demo.generate(
            folder,
            seed=1900000 + i,
            cycle_xy=cycle_xy,
            he_angle=angle,
            he_xy=he_xy,
            he_scale=scale,
        )
        # Only one manifest. Do not include the single-slide guide, whose
        # reference landmarks are specific to the original v1.6 example.
        slide = demo.read(folder / "batch.json")["slides"][0]
        (folder / "batch.json").unlink()
        (folder / "README.md").unlink()
        slide["id"] = tag
        slide["path"] = f"{tag}/cycle1.ome.tif"
        slide["options"]["mask"] = f"{tag}/labels.tif"
        slide["append"][0]["path"] = f"{tag}/cycle2.ome.tif"
        slide["histology"] = {
            "path": f"{tag}/HE.ome.tif",
            "channel": 0,
            "section": "same",
            "mode": "affine",
        }
        slide["image_qc"] = {"grid": 2, "size": 256}
        slide["story"] = {"title": f"{tag} synthetic IF", "scale": 2}
        slides.append(slide)
    save(root / "batch.json", {"version": 1, "slides": slides})


def check_slide(inputs, output, item):
    """Use imposed transforms and the raw TIFFs as independent references."""
    tag = item["id"]
    folder = inputs / tag
    root = output / tag
    truth = demo.read(folder / "truth.json")
    require = demo.require
    require(truth["synthetic"] and item["status"] == "complete", f"{tag} incomplete")
    stage = root / "histology"
    v = VirtualImage(stage / "project", device="cpu")
    require(v.names == demo.NAMES and len(v.groups) == 2, f"{tag} missing IF channels")
    expected = np.asarray(truth["fixed_to_cycle2_xy"])[:, 2]
    delta = v.positions[1][0][::-1]
    cycle_error = float(np.linalg.norm(delta + expected))
    require(cycle_error < 0.5, f"{tag} failed cycle registration")

    labels = tf.imread(folder / "labels.tif")
    cells = current(v)
    np.testing.assert_array_equal(tf.imread(cells / "labels.tif"), labels)
    measured = pd.read_csv(cells / "cells.csv", float_precision="round_trip")
    original = current(VirtualImage(root / "quant" / "project", device="cpu"))
    prior = pd.read_csv(original / "cells.csv", float_precision="round_trip")
    pd.testing.assert_frame_equal(prior, measured[prior.columns], check_exact=True)
    ids = np.arange(1, truth["objects"] + 1)
    np.testing.assert_array_equal(measured.CellID, ids)
    # Shift the label coordinates by the known displacement, independently of
    # the fitted alignment and the virtual image reader used for measurement.
    dy, dx = expected[::-1].astype(int)
    later = np.roll(labels, (dy, dx), axis=(0, 1))
    if dy > 0:
        require(not later[:dy].any(), "Mask crosses lower border")
    elif dy < 0:
        require(not later[dy:].any(), "Mask crosses upper border")
    if dx > 0:
        require(not later[:, :dx].any(), "Mask crosses right border")
    elif dx < 0:
        require(not later[:, dx:].any(), "Mask crosses left border")
    for cycle, mask in enumerate((labels, later), 1):
        planes = tf.imread(folder / f"cycle{cycle}.ome.tif")
        for index, plane in enumerate(planes):
            marker = demo.NAMES[(cycle - 1) * 4 + index]
            reference = region_means(plane, labels=mask, index=ids)
            np.testing.assert_allclose(measured[marker], reference, rtol=0, atol=1e-8)

    histology = demo.read(stage / "summary.json")
    key = histology["fit_id"]
    require(histology["reviewed"] is False, "Unattended approval")
    saved = paired.load(v, key, log=lambda *args: None)
    require(saved["digest"] == histology["digest"], "Fit identity changed")
    record = demo.read(stage / "project" / key / "transform.json")
    require(
        record["section"] == "same" and record["marker"] == "DNA_1", "Wrong pairing"
    )
    probes = np.array(
        [(x, y) for y in range(128, 700, 128) for x in range(128, 1000, 128)]
    )
    transformed = demo.project(probes, np.asarray(truth["fixed_to_he_xy"]))
    errors = np.linalg.norm(transform_points(record, transformed) - probes, axis=1)
    require(errors.mean() < 1 and errors.max() < 1.5, f"{tag} failed H&E registration")

    qc = demo.read(root / "image_qc" / "report" / "summary.json")
    require(
        qc["sampled_windows"] > 0 and len(qc["channels"]) == 8, "Missing QC windows"
    )
    story = (root / "story" / "story.html").read_text(encoding="utf8")
    exhibit = json.loads(
        story.split('<script id="payload" type="application/json">')[1].split(
            "</script>"
        )[0]
    )["exhibit"]
    require(
        [c["Name"] for c in exhibit["Channels"]] == demo.NAMES,
        "Wrong IF story channels",
    )
    return {
        "id": tag,
        "objects": len(ids),
        "means_checked": len(ids) * 8,
        "prior_measurements_exact": True,
        "labels_preserved": True,
        "cycle_error_px": cycle_error,
        "he_probe_count": len(errors),
        "he_mean_error_px": float(errors.mean()),
        "he_max_error_px": float(errors.max()),
        "he_matches": histology["matches"],
        "he_fit_reopened": True,
        "reviewed": False,
        "qc_windows_per_channel": qc["sampled_windows"],
        "qc_flagged_channels": qc["flagged_channels"],
        "story_channels": len(exhibit["Channels"]),
    }


def check(inputs, output):
    state = demo.read(output / "batch.json")
    expected = {s["id"] for s in demo.read(inputs / "batch.json")["slides"]}
    rows = [s for s in state["slides"] if s["id"] in expected]
    demo.require(
        {s["id"] for s in rows} == expected and len(rows) == len(CASES),
        "Missing synthetic slides",
    )
    slides = [check_slide(inputs, output, item) for item in rows]
    return {
        "version": state["version"],
        "synthetic": True,
        "passed": True,
        "slides": slides,
        "objects": sum(s["objects"] for s in slides),
        "means_checked": sum(s["means_checked"] for s in slides),
        "he_probe_count": sum(s["he_probe_count"] for s in slides),
        "he_mean_error_px": float(np.mean([s["he_mean_error_px"] for s in slides])),
        "he_max_error_px": max(s["he_max_error_px"] for s in slides),
        "cycle_max_error_px": max(s["cycle_error_px"] for s in slides),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    generate_parser = modes.add_parser("generate")
    generate_parser.add_argument("inputs", type=Path)
    check_parser = modes.add_parser("check")
    check_parser.add_argument("inputs", type=Path)
    check_parser.add_argument("output", type=Path)
    check_parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    if args.command == "generate":
        generate(args.inputs)
        print(args.inputs / "batch.json")
    else:
        report = check(args.inputs, args.output)
        if args.report:
            save(args.report, report)
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
