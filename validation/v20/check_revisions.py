"""Check selective reruns on disk against completed real and synthetic batches."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import batch
import batch_revision as revision
from segment import sha


def check(parent, dataset, scratch):
    before = sha(parent / "batch.json")
    selector = {
        "Exemplar-002": ["Exemplar-002"],
        "Batch24": ["S02-B"],
        "Mosaic_Quick50": "flagged",
    }[dataset]
    manifest = revision.select(parent, selector)
    selected = [s["id"] for s in manifest["slides"]]
    first = manifest["slides"][0]
    restart = "auto"
    if dataset == "Exemplar-002":
        assert first["analysis"]["segmentation"]["diameter"] == 17
        first["analysis"]["segmentation"]["diameter"] = 19
        first["analysis"]["mode"] = "segment"
        del first["image_qc"], first["story"]
        expected, total = 1, 2
    elif dataset == "Batch24":
        assert first["image_qc"]["grid"] == 2
        first["image_qc"]["grid"] = 3
        expected, total = 142, 144
    else:
        restart = "image_qc"
        assert all(f"Case-{i:03d}" in selected for i in range(10, 51, 10))
        expected, total = 150 - 2 * len(selected), 150
    with tempfile.TemporaryDirectory(dir=scratch) as dest:
        revised = revision.run(
            manifest,
            dest,
            source=parent,
            restart=restart,
            keep_complete=True,
            log=lambda *_: None,
        )
        assert revised["status"] == "complete", [
            r["error"] for r in revised["slides"] if r["error"]
        ]
        assert sum(len(r["steps"]) for r in revised["slides"]) == total
        assert sum(len(r["skipped"]) for r in revised["slides"]) == expected
        reopened = batch.run(None, dest, log=lambda *_: None)
        assert reopened["status"] == "complete" and all(
            r["steps"] == r["skipped"] for r in reopened["slides"]
        )
        assert sha(parent / "batch.json") == before
        return {
            "selected": selected,
            "source_version": revised["revision"]["source_version"],
            "stages": total,
            "reused": expected,
            "recomputed": total - expected,
            "unchanged_parent": True,
            "reopened_and_reused": total,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "exemplar", type=Path, help="Completed validation/v19/exemplar_batch.py output"
    )
    parser.add_argument(
        "batches", type=Path, help="Completed validation/batch_datasets/run.py output"
    )
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    data = {"version": batch.VERSION}
    for name in ("Batch24", "Mosaic_Quick50", "Exemplar-002"):
        parent = args.exemplar if name == "Exemplar-002" else args.batches / name
        data[name] = check(parent.resolve(), name, args.report.parent.resolve())
        print(name, data[name], flush=True)
    data["passed"] = True
    with args.report.open("x", encoding="utf8") as f:
        print(json.dumps(data, indent=2), file=f)
