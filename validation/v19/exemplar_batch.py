"""Exercise the full raw Exemplar-002 sample through Batch Manager's planning API."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import batch
import batch_inputs
import batch_manager as manager


def run(sample, output):
    import csv

    from segment import sha
    from virtual import VirtualImage
    from workflow import current

    checks = json.loads(
        (Path(__file__).resolve().parents[2] / "exemplar-002-sha256.json").read_text()
    )
    for name, digest in checks.items():
        assert sha(sample / name) == digest, name
    found = batch_inputs.discover(sample)
    assert len(found["slides"]) == 1 and not found["warnings"]
    slide = found["slides"][0]
    assert slide["kind"] == "raw" and slide["options"]["correction"] == "supplied"
    slide["id"] = "Exemplar-002"
    slide["options"]["workers"] = 3
    spec = manager.configure(
        [slide],
        dict(
            analysis="watershed", diameter=17, story=8, image_qc=True, grid=2, size=256
        ),
    )
    manager.check_inputs(spec)
    result = batch.run(spec, output, schedule={"max_parallel": 0, "memory_gb": 3})
    item = result["slides"][0]
    assert result["status"] == "complete", item.get("error")
    v = VirtualImage(item["project"])
    assert len(v.groups) == 10 and len(v.names) == 40 and len(v.positions[0]) == 30
    card = manager.card(output, item)
    assert card["windows"] == 4 and card["objects"] > 0 and len(card["markers"]) == 40
    assert len(card["if_thumb"]) > 200 and Path(item["story"]).stat().st_size > 1000
    table = current(v) / "cells.csv"
    with table.open(encoding="utf-8-sig") as f:
        rows = csv.DictReader(f)
        assert all(m in rows.fieldnames for m in v.names)
        n = sum(1 for _ in rows)
    assert n == card["objects"]
    digest = sha(table)
    again = batch.run(None, output)
    assert again["slides"][0]["skipped"] == item["steps"] and sha(table) == digest
    return dict(
        version=result["version"],
        dataset="MCMICRO Exemplar-002",
        inputs_verified=len(checks),
        cycles=10,
        reference_fields=30,
        channels=40,
        model="watershed",
        objects=n,
        grid_windows=card["windows"],
        flagged_channels=card["flagged_channels"],
        warnings=card["warnings"],
        story_bytes=Path(item["story"]).stat().st_size,
        seconds=item["timings"],
        stages_reused=len(item["steps"]),
        table_unchanged=True,
        passed=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    data = json.dumps(
        run(args.sample.resolve(), args.output.resolve()), indent=2, allow_nan=False
    )
    print(data)
    if args.report:
        args.report.write_text(data + "\n", encoding="utf8")
