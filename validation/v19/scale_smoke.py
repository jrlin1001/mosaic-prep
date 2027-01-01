"""Check a 50-slide CPU queue with small, distinct synthetic images.

python validation/v19/scale_smoke.py NEW_DIRECTORY --report scale-results.json

Elapsed seconds include batch processing and exclude generation, planning and
result checks. This smoke test does not predict whole-slide throughput.
"""

import argparse
import csv
import io
import json
import platform
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2
import numpy as np
import tifffile as tf

import batch
import batch_inputs
import batch_manager
import batch_report
from virtual import VirtualImage

N = 50
HEIGHT, WIDTH = 160, 192
STEPS = ["import", "image_qc", "story"]


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def generate(folder):
    """Vary tissue texture and marker order. Inject five known clipping events."""
    folder.mkdir(parents=True)
    cases = {}
    for i in range(1, N + 1):
        name = f"Case-{i:03d}"
        rng = np.random.default_rng(190000 + i)
        anchor = i % 2
        planes = rng.integers(30, 120, (2, HEIGHT, WIDTH), dtype=np.uint16)
        for x, y in rng.integers(
            [4, 4], [WIDTH - 4, HEIGHT - 4], size=(180, 2)
        ).tolist():
            cv2.circle(planes[anchor], (x, y), 3, int(rng.integers(1500, 9000)), -1)
            cv2.circle(planes[1 - anchor], (x, y), 4, int(rng.integers(500, 6000)), 2)
        for j in range(2):
            planes[j] = cv2.GaussianBlur(planes[j], (5, 5), 1)
        clip = i % 10 == 0
        if clip:
            planes[1 - anchor, 30:48, 26:44] = 65535
        names = ["DAPI", "CD45"][:: -1 if anchor else 1]
        tf.imwrite(
            folder / f"{name}.ome.tif",
            planes,
            ome=True,
            photometric="minisblack",
            tile=(64, 64),
            metadata={
                "axes": "CYX",
                "Channel": {"Name": names},
                "PhysicalSizeX": 0.325,
                "PhysicalSizeY": 0.325,
            },
        )
        cases[name] = (anchor, names, clip)
    return cases


def plan(root, cases):
    found = batch_inputs.discover(root / "inputs")
    require(not found["warnings"], str(found["warnings"]))
    slides = found["slides"]
    require([s["id"] for s in slides] == list(cases), "Unexpected discovered slides")
    for slide in slides:
        require(
            slide["kind"] == "stitched"
            and slide["options"]["anchor"] == cases[slide["id"]][0],
            slide["id"],
        )
    sheet = root / "cohort.xlsx"
    sheet.write_bytes(batch_inputs.sheet_bytes(slides, "xlsx"))
    imported = batch_inputs.read_sheet(sheet)
    require(
        imported["slides"] == slides and not imported["warnings"],
        "XLSX import changed slides",
    )
    batch_manager.templates(
        {
            "action": "save",
            "name": "Smoke",
            "settings": {
                "grid": 2,
                "size": 64,
                "image_qc": True,
                "story": 2,
                "analysis": "off",
            },
        },
        root,
    )
    saved = batch_manager.templates({}, root)["items"][0]
    manifest = batch_manager.configure(imported["slides"], saved["settings"], "cpu")
    batch_manager.check_inputs(manifest)
    return manifest


def check(output, state, cases):
    require(state["status"] == "complete", "Failed slide in batch")
    require(
        [s["id"] for s in state["slides"]] == list(cases),
        "Lost, reordered or duplicate results",
    )
    clipping = []
    for slide in state["slides"]:
        tag = slide["id"]
        anchor, names, clip = cases[tag]
        require(slide["done"] == STEPS and not slide["skipped"], tag)
        v = VirtualImage(slide["project"])
        raw = tf.imread(output.parent / "inputs" / f"{tag}.ome.tif")
        np.testing.assert_array_equal(np.stack([v.read(0), v.read(1)]), raw)
        index = Path(slide["image_qc"])
        require(index.is_file(), tag)
        qc = json.loads(index.with_name("summary.json").read_text(encoding="utf8"))
        require(qc["sampled_windows"] == 4 and qc["anchor"] == anchor, tag)
        require([m["marker"] for m in qc["channels"]] == names, tag)
        if "Clipping" in qc["channels"][1 - anchor]["flags"]:
            clipping.append(tag)
        require(("Clipping" in qc["channels"][1 - anchor]["flags"]) == clip, tag)
        story = Path(slide["story"]).read_text(encoding="utf8")
        payload = json.loads(
            story.split('<script id="payload" type="application/json">')[1].split(
                "</script>"
            )[0]
        )
        require(
            [c["Name"] for c in payload["exhibit"]["Channels"]] == names
            and payload["tiles"],
            tag,
        )
    docs = {}
    for fmt in ("html", "csv"):
        raw = batch_report.render(output, fmt)
        (output.parent / f"summary.{fmt}").write_bytes(raw)
        docs[fmt] = raw.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(docs["csv"])))
    require([r["slide_id"] for r in rows] == list(cases), "Missing CSV rows")
    require(
        [r["slide_id"] for r in rows if "Clipping" in r["channel_flags"]] == clipping,
        "CSV clipping mismatch",
    )
    require(
        all(
            r["status"] == "complete"
            and r["channels"] == "2"
            and r["sampled_windows"] == "4"
            for r in rows
        ),
        "CSV totals",
    )
    require(
        docs["html"].count("data:image/jpeg;base64,") == N
        and all(tag in docs["html"] for tag in cases),
        "HTML summary mismatch",
    )
    return clipping


def run(root):
    cases = generate(root / "inputs")
    spec = plan(root, cases)
    output = root / "output"
    start = perf_counter()
    state = batch.run(
        spec,
        output,
        log=lambda *args: None,
        schedule={"max_parallel": 3, "memory_gb": 1},
    )
    elapsed = perf_counter() - start
    clipping = check(output, state, cases)
    # A sequential recheck deliberately exercises a different concurrency plan.
    repeat = batch.run(
        None, output, log=lambda *args: None, schedule={"max_parallel": 1}
    )
    require(
        repeat["status"] == "complete"
        and all(s["skipped"] == STEPS for s in repeat["slides"]),
        "Checkpoint replay failed",
    )
    return {
        "version": state["version"],
        "passed": True,
        "synthetic": True,
        "platform": platform.system(),
        "device": "cpu",
        "slides": len(cases),
        "channels_per_slide": 2,
        "shape_yx": [HEIGHT, WIDTH],
        "discovery_and_xlsx_round_trip": True,
        "raw_pixels_preserved": True,
        "qc_reports": N,
        "qc_windows_per_channel": 4,
        "known_clipped_slides": clipping,
        "stories": N,
        "summary_rows": N,
        "summary_thumbnails": N,
        "requested_parallel": 3,
        "peak_parallel": state["peak_parallel"],
        "stages_completed": N * len(STEPS),
        "stages_skipped_on_recheck": sum(len(s["skipped"]) for s in repeat["slides"]),
        "batch_wall_seconds": round(elapsed, 3),
        "timing_scope": "Small synthetic CPU batch only. Excludes planning, checks and recheck. No whole-slide throughput inference.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=False)
    result = json.dumps(run(args.directory.resolve()), indent=2, allow_nan=False)
    if args.report:
        args.report.write_text(result + "\n", encoding="utf8")
    print(result)
