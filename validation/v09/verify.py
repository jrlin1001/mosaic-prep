"""Run from the batch work directory, with Mosaic Prep on PYTHONPATH.

Provide the original single-pass cells.csv as the positional argument.
Redirect the three batch invocations to first.log, resume.log and recheck.log.
A fresh run creates corrected/. Repeated checks verify the stored landmarks.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from adaptive import correct, latest
from local_registration import suggest
from registration_qc import _measure
from segment import sha
from virtual import VirtualImage
from workflow import current

QUEUE = Path("queue/Exemplar-002")
RADIUS = 1536


def read(path):
    return pd.read_csv(path, float_precision="round_trip")


def check_batch():
    steps = ["open", "append-001", "append-002", "story"]
    checks = {}
    for name, status, done, skipped in [
        ("first", "paused", 2, 0),
        ("resume", "complete", 4, 2),
        ("recheck", "complete", 4, 4),
    ]:
        lines = Path(name + ".log").read_text(encoding="utf8").splitlines()
        run = json.loads("\n".join(lines[lines.index("{") :]))
        (slide,) = run["slides"]
        assert slide["status"] == run["status"] == status
        assert slide["id"] == "Exemplar-002"
        assert slide["done"] == steps[:done] and slide["skipped"] == steps[:skipped]
        checks[name] = {"status": status, "completed": done, "skipped": skipped}
    assert (QUEUE / "story/story.html").stat().st_size > 0
    return checks


def inspect(v, mask_hash):
    folder = current(v)
    meta = json.loads((folder / "measurements.json").read_text(encoding="utf8"))
    assert sha(folder / "labels.tif") == mask_hash == meta["mask_sha256"]
    assert sha(folder / "cells.csv") == meta["table_sha256"]
    table = read(folder / "cells.csv")
    assert table["CellID"].is_unique and np.isfinite(table.to_numpy()).all()
    n = len(v.channels)
    assert meta["channels"] == v.names
    if n == 32:
        return table, {}, None
    assert meta["measured_indices"] == list(range(n - 4, n))
    root = v.folder / "adaptive"
    summary = latest(v)
    assert summary["mask_sha256"] == mask_hash
    assert summary["reused_channels"] == meta["reused_channels"] == n - 4
    assert summary["measured_channels"] == meta["measured_channels"] == 4
    assert [r["cycle"] for r in summary["cycles"]] == list(range(9, n // 4 + 1))
    expected = table.copy()
    fields = []
    records = {}
    for item in summary["cycles"]:
        i = item["cycle"]
        folder = root / f"cycle-{i:03d}"
        for key, digest in item["files"].items():
            assert sha(folder / key) == digest
        qc = read(folder / "registration.csv")
        reliable = qc.loc[qc.reliable]
        flagged = (qc.loc[qc.flag, "id"] + 1).tolist()
        assert len(qc) == item["fields"] and len(flagged) == item["flagged"]
        assert reliable["shift"].median() == item["median_shift"]
        fields.extend((i, x) for x in flagged)
        cells = read(folder / "tissue/cells.csv")
        assert cells["CellID"].equals(table["CellID"])
        counts = cells.status.value_counts().to_dict()
        assert counts == {k: v for k, v in item["cell_counts"].items() if v}
        expected[item["status_column"]] = cells.status
        expected.loc[
            cells.status.isin(["candidate", "uncovered"]), v.names[4 * i - 4 : 4 * i]
        ] = np.nan
        records[str(i)] = {
            "fields": len(qc),
            "reliable": len(reliable),
            "median_shift_px": round(item["median_shift"], 6),
            "median_ncc": round(reliable.ncc.median(), 6),
            "review_fields": flagged,
            "cells": item["cell_counts"],
        }
    assert (
        list(
            read(root / "review_fields.csv")[["cycle", "field"]].itertuples(
                index=False, name=None
            )
        )
        == fields
    )
    review = read(root / summary["review_table"])
    pd.testing.assert_frame_equal(expected, review, check_exact=True)
    assert int(review.isna().sum().sum()) == summary["blanked_values"]
    return (
        table,
        {
            "reused_channels": n - 4,
            "measured_channels": 4,
            "quantification_seconds": meta["seconds"],
            "blanked_values": summary["blanked_values"],
            "qc": records,
        },
        review,
    )


def verify(single_pass):
    batch = check_batch()
    v8, v9, v10 = [
        VirtualImage(p, device="cpu")
        for p in (
            "baseline",
            QUEUE / "append-001/project",
            QUEUE / "append-002/project",
        )
    ]
    mask = sha(current(v8) / "labels.tif")
    t8, _, _ = inspect(v8, mask)
    t9, a9, r9 = inspect(v9, mask)
    t10, a10, r10 = inspect(v10, mask)
    assert [len(v.channels) for v in (v8, v9, v10)] == [32, 36, 40]
    assert t8.equals(t9[t8.columns]) and t9.equals(t10[t9.columns])
    assert r9.equals(r10[r9.columns])
    pd.testing.assert_frame_equal(read(single_pass), t10, check_exact=True)
    assert v10.names[0] == "DNA_1" and v10.names[36] == "DNA_10"
    scan = _measure(v10, 0, 36, lambda *_: None, "cpu")
    points = suggest(v10, 0, 36, scan["rows"], RADIUS)
    assert points
    dst = Path("corrected")
    if not dst.exists():
        correct(v10, dst, 0, 36, points=points, radius=RADIUS, reuse=True)
    revised = VirtualImage(dst, device="cpu")
    (warp,) = revised.meta["alignment"][9]["local_warps"]
    assert warp["radius"] == RADIUS and warp["points"] == points
    assert revised.meta["alignment"][:9] == v10.meta["alignment"][:9]
    tc, ac, rc = inspect(revised, mask)
    assert t9.equals(tc[t9.columns]) and r9.equals(rc[r9.columns])
    for v in (v9, v10, revised):
        assert latest(v)["cycles"][0] == latest(v9)["cycles"][0]
    assert read(current(v10) / "cells.csv").equals(t10)
    moving = v10.names[36:]
    changed = t10[moving] != tc[moving]
    assert changed.any().all()
    ac.update(
        landmarks=len(points),
        radius_px=RADIUS,
        changed_means=int(changed.sum().sum()),
        changed_per_channel=changed.sum().to_dict(),
        cells_with_changed_means=int(changed.any(axis=1).sum()),
        cells_with_changed_cycle10_status=int(
            (r10.QC_cycle_010 != rc.QC_cycle_010).sum()
        ),
        unchanged_means=36 * len(tc),
        cycle9_flags_retained=True,
    )
    return {
        "dataset": "MCMICRO Exemplar-002",
        "device": "cpu",
        "batch": batch,
        "cells": len(t10),
        "identical_mask_and_morphology": True,
        "exact_match_to_one_pass_means": 40 * len(t10),
        "review_tables_verified": True,
        "append_9": a9,
        "append_10": a10,
        "corrected_10": ac,
        "interpretation": "Registration uses the same windows used for landmark selection. Signal-loss flags are candidates, not confirmed tissue loss.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("single_pass", type=Path)
    p.add_argument("--out", type=Path, default=Path("results.json"))
    args = p.parse_args()
    if not __debug__:
        p.error("Validation requires assertions. Disable Python optimization.")
    results = verify(args.single_pass)
    args.out.write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
    print(json.dumps(results, indent=2))
