"""One printable report for an assembled slide, before or after segmentation."""

import argparse
import csv
import json
import math
import tempfile
from html import escape
from pathlib import Path

import numpy as np

import image_qc
import registration_qc as qc
import seams
from segment import sha
from source import save
from tiff_storage import mask_map
from virtual import VirtualImage
from workflow import current


def _cells(v):
    folder = current(v)
    if not folder:
        return None
    if folder.is_symlink():
        raise ValueError("Linked cell folder.")
    seg = json.loads((folder / "segmentation.json").read_bytes())
    path = folder / "labels.tif"
    if sha(path) != seg["mask_sha256"]:
        raise ValueError("Mask checksum mismatch.")
    mask = mask_map(path)
    count = seg["count"]
    try:
        if mask.shape != (v.h, v.w) or count > mask.size or count < 0:
            raise ValueError("Unexpected mask shape or count.")
        areas = np.zeros(count + 1, dtype=np.int64)
        for y in range(0, v.h, 512):
            block = mask[y : y + 512]
            if block.max() > count or block.min() < 0:
                raise ValueError("Invalid label ID.")
            areas += np.bincount(block.ravel(), minlength=len(areas))
    finally:
        mask._mmap.close()
    if not areas[1:].all():
        raise ValueError("Missing mask IDs.")
    results = dict(
        model=seg["model"],
        count=count,
        mask_sha256=seg["mask_sha256"],
        coverage=float(areas[1:].sum() / areas.sum()),
        median_area_px=float(np.median(areas[1:])) if count else None,
        compression=seg.get("mask_compression", "none"),
        table=None,
    )
    info = folder / "measurements.json"
    if info.exists():
        meta = json.loads(info.read_bytes())
        table = folder / "cells.csv"
        if (
            meta["mask_sha256"] != seg["mask_sha256"]
            or sha(table) != meta["table_sha256"]
        ):
            raise ValueError("Measurement or mask checksum mismatch.")
        missing = 0
        seen = np.zeros(count + 1, bool)
        with table.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not set(["CellID", *v.names]).issubset(reader.fieldnames or []):
                raise ValueError("CellID or marker column missing.")
            for row in reader:
                index = int(row["CellID"])
                if not 1 <= index <= count or seen[index]:
                    raise ValueError("Invalid or duplicate CellID.")
                seen[index] = True
                if "Area" in row and float(row["Area"]) != areas[index]:
                    raise ValueError("Cell areas differ from the mask.")
                for name in v.names:
                    if not row[name] or not math.isfinite(float(row[name])):
                        missing += 1
        if not seen[1:].all():
            raise ValueError("Incomplete cell table.")
        results["table"] = dict(
            rows=count,
            markers=len(v.names),
            missing=missing,
            sha256=meta["table_sha256"],
        )
    return results


def _table(head, values):
    return (
        '<div class="table"><table><thead><tr>'
        + "".join(f"<th>{escape(k)}</th>" for k in head)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>"
            + "".join(
                "<td>" + ("—" if x is None else escape(str(x))) + "</td>" for x in row
            )
            + "</tr>"
            for row in values
        )
        + "</tbody></table></div>"
    )


def _map(v, group):
    j = group["cycle"] - 1
    h, w = v.groups[j]["size"]
    rects = []
    for index, (top, left) in enumerate(v.positions[j], 1):
        rects.append(
            f'<rect x="{left}" y="{top}" width="{w}" height="{h}" stroke="#9995b8" stroke-width="1" vector-effect="non-scaling-stroke" fill="#ccc8eb" fill-opacity=".22"><title>Field {index}</title></rect>'
        )
    colors = dict(shift="#be3049", review="#bc6c00", aligned="#167f71")
    for r in group["rows"]:
        x, y = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2
        color = colors[r["status"]]
        radius = min(h, w) * 0.04
        rects.append(
            f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{color}"><title>Fields {r["first"]} and {r["second"]} · {escape(r["reason"] or "aligned")}</title></circle>'
        )
    return f'<details><summary>Cycle {j + 1} · seam locations</summary><p>Red indicates a shift, amber needs review and green indicates agreement. Hover over a dot for field numbers.</p><svg role="img" aria-label="Cycle {j + 1} tile layout" viewBox="0 0 {v.w} {v.h}" style="width:100%;max-height:380px">{"".join(rects)}</svg></details>'


def _overview(v, data):
    cycles = data["cycles"]
    cells = data["cells"]
    findings = data["review"]
    findings_html = "".join(f"<li>{escape(t)}</li>" for t in findings)
    contents = [
        '<nav><a href="#alignment">Registration</a><a href="#overlaps">Seams</a><a href="#objects">Cells</a><a href="#summary">Image QC</a></nav>',
        '<section><h2 style="margin-top:0">'
        + (
            "Review recommended"
            if findings
            else "No automated flags in available checks"
        )
        + "</h2>",
        f"<p>{len(cycles)} cycles · {v.settings['pixel']:.4g} µm/px · {escape(data['device'])} · project <code>{data['project_sha256'][:12]}</code></p>",
        f"<ul>{findings_html}</ul><p>Check native crops before using results. These checks cannot establish segmentation accuracy or verify placement across gaps.</p></section>",
        '<h2 id="alignment">Registration against cycle 1</h2><p>Shifts use the repeated anchor channel. Confirm that the listed markers correspond across cycles. Missing residuals indicate a reference or insufficient matching signal.</p>',
        _table(
            [
                "Cycle",
                "Anchor",
                "Fields",
                "Angle (°)",
                "Predicted",
                "Reliable / sampled",
                "Median (px)",
                "P95 (px)",
                "Flags",
            ],
            [
                (
                    r["cycle"],
                    r["marker"],
                    r["fields"],
                    round(r["angle"], 5),
                    r["predicted"],
                    str(r["reliable"]) + " / " + str(r["samples"]),
                    r["median_px"],
                    r["p95_px"],
                    r["flags"],
                )
                for r in cycles
            ],
        ),
        '<h2 id="overlaps">Tile seams before blending</h2>',
        f"<p>{data['pair_count']} neighboring pairs · {data['shifted']} shifted · {data['uncertain']} for inspection · {data['proposed']} candidate field moves. Use Correct seams to verify proposed shifts in a new project. Small differences up to 1.5 px with mean normalized cross-correlation (NCC) ≥ 0.85 can remain in place. Gaps and intensity changes require review.</p>",
    ]
    for rec in data["seams"]:
        if rec["reason"]:
            contents.append(f"<p>Cycle {rec['cycle']} · {escape(rec['reason'])}</p>")
    marked = [r for g in data["seams"] for r in g["rows"] if r["status"] != "aligned"]
    for group in data["seams"]:
        if any(r["status"] != "aligned" for r in group["rows"]):
            contents.append(_map(v, group))
    if marked:
        contents.append(
            _table(
                [
                    "Cycle",
                    "Fields",
                    "Left, top (px)",
                    "Δx",
                    "Δy",
                    "Max shift (px)",
                    "NCC",
                    "Best NCC",
                    "Finding",
                ],
                [
                    (
                        r["cycle"],
                        f"{r['first']} / {r['second']}",
                        f"{r['x']}, {r['y']}",
                        r["dx"],
                        r["dy"],
                        r["max_residual_px"],
                        r["ncc"],
                        r["peak"],
                        r["reason"],
                    )
                    for r in marked[:50]
                ],
            )
        )
        contents.append(
            "<p>First 50 findings shown. Shifts describe the second field relative to the first. See the CSV for all pairs.</p>"
        )
    contents.append(
        '<nav><a href="cycles.csv" download>Cycle metrics</a><a href="seams.csv" download>All seams</a><a href="regions.csv" download>Registration regions</a></nav><h2 id="objects">Segmentation and measurements</h2>'
    )
    if not cells:
        contents.append(
            "<p>No current analysis. Run Cell analysis and generate a new report to include cells.</p>"
        )
    elif "error" in cells:
        contents.append("<p>Integrity check failed. " + escape(cells["error"]) + "</p>")
    else:
        t = cells["table"]
        contents.append(
            _table(
                [
                    "Model",
                    "Objects",
                    "Coverage",
                    "Median area (px²)",
                    "Mask compression",
                    "Integrity",
                ],
                [
                    [
                        cells["model"],
                        f"{cells['count']:,}",
                        f"{cells['coverage']:.2%}",
                        cells["median_area_px"],
                        cells["compression"],
                        "Mask digest and IDs verified",
                    ]
                ],
            )
        )
        contents.append(
            "<p>"
            + (
                f"Verified table checksum and IDs for {t['rows']:,} rows and {t['markers']} markers. {t['missing']:,} values missing or nonfinite."
                if t
                else "No current measurement table."
            )
            + "</p>"
        )
    return "".join(contents)


def _csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: qc._csv_label(v) if isinstance(v, str) else v
                    for k, v in row.items()
                }
            )


def scan(v, destination, *, grid=4, size=256, log=print, anchor=None, compare=True):
    dest = Path(destination).resolve()
    if dest.exists():
        raise FileExistsError(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = sha(v.folder / "project.json")
    start = current(v)
    records = seams.inspect(v, log)
    pairs = [row for rec in records for row in rec["rows"]]
    cycles = []
    regions = []
    for j, rec in enumerate(records):
        cycle_anchor = rec["anchor"]
        meta = v.meta["alignment"][j]
        rows = (
            qc._measure(v, records[0]["anchor"], cycle_anchor, log, "cpu")["rows"]
            if j
            else []
        )
        shifts = [a["shift"] for a in rows if a["reliable"]]
        cycles.append(
            dict(
                cycle=j + 1,
                marker=v.names[cycle_anchor],
                fields=len(v.positions[j]),
                angle=meta.get("rotation", {}).get("applied_deg", 0),
                predicted=meta.get("predicted_tiles", 0),
                samples=len(rows),
                reliable=len(shifts),
                flags=sum(r["flag"] for r in rows),
                median_px=round(float(np.median(shifts)), 3) if shifts else None,
                p95_px=round(float(np.percentile(shifts, 95)), 3) if shifts else None,
            )
        )
        regions.extend(dict(cycle=j + 1, **r) for r in rows)
    log("qc", "Checking segmentation and measurement integrity")
    try:
        cells = _cells(v)
    except (ValueError, OSError, KeyError, TypeError) as e:
        cells = {"error": str(e)}
    overview_data = {}

    def overview(image):
        survey = dict(image)
        findings = list(v.meta.get("warnings", []))
        flagged = sum(r["flags"] for r in cycles)
        if flagged:
            findings.append(f"{flagged} registration regions need inspection.")
        if survey["flagged_channels"]:
            findings.append(
                f"{survey['flagged_channels']} channels have image QC flags."
            )
        if any(r["status"] != "aligned" for r in pairs):
            findings.append("Inspect the flagged tile seams.")
        if any(r["reason"] and len(v.positions[j]) > 1 for j, r in enumerate(records)):
            findings.append("Some tile overlaps could not be assessed.")
        if cells and (
            "error" in cells
            or not cells["count"]
            or (cells["table"] and cells["table"]["missing"])
        ):
            findings.append("Check the segmentation and measurement summary.")
        survey.update(
            schema="mosaic-prep.general-qc/1",
            cycles=cycles,
            seams=records,
            cells=cells,
            review=findings,
            pair_count=len(pairs),
            shifted=sum(p["status"] == "shift" for p in pairs),
            uncertain=sum(p["status"] == "review" for p in pairs),
            proposed=sum(len(g["edits"]) for g in records),
        )
        overview_data.update(survey)
        return _overview(v, survey)

    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".general-") as t:
        tmp = Path(t) / "report"
        image_qc.scan(
            v,
            tmp,
            grid=grid,
            size=size,
            anchor=records[0]["anchor"] if anchor is None else anchor,
            compare=compare,
            log=log,
            overview=overview,
        )
        survey = overview_data
        _csv(
            tmp / "seams.csv",
            "cycle first second x y width height status reason windows dx dy ncc peak brightness_ratio max_residual_px".split(),
            pairs,
        )
        _csv(tmp / "cycles.csv", list(cycles[0]), cycles)
        _csv(
            tmp / "regions.csv",
            "cycle id x y w h dx dy shift ncc peak loss reliable flag reason".split(),
            regions,
        )
        save(tmp / "summary.json", survey)
        v.verify()
        if sha(v.folder / "project.json") != digest or current(v) != start:
            raise ValueError("Project or analysis changed during QC.")
        tmp.rename(dest)
    return dict(
        path=str(dest / "index.html"),
        flags=len(survey["review"]),
        pairs=len(pairs),
        proposed=survey["proposed"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("destination")
    parser.add_argument("--grid", type=int, default=4)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--device", choices=["cpu", "cuda"])
    args = parser.parse_args()
    print(
        scan(
            VirtualImage(args.project, device=args.device),
            args.destination,
            grid=args.grid,
            size=args.size,
        )
    )
