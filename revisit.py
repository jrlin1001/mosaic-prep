"""Plan follow-up acquisitions in the fixed canvas. No microscope control."""

import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

import pandas as pd

import adaptive
from segment import sha
from source import save
from virtual import VirtualImage
from workflow import current, key

GRID = re.compile(r"r\d+[_\- ]*c\d+(?!\d)", re.I)
CYCLE = re.compile(r"cycle[_-]?\d+", re.I)


def scan(v, folder):
    """Return a metadata-only inventory. A second unchanged scan suggests stability."""
    v.verify()
    root = Path(folder).expanduser().resolve()
    if not str(folder).strip() or not root.is_dir():
        raise ValueError("Choose the folder that receives new acquisitions.")
    if (root / "raw").is_dir():
        root = root / "raw"
    used = {
        (s.st_dev, s.st_ino)
        for s in (Path(f).stat() for g in v.groups for f in set(g["files"]))
    }

    def inventory(directory):
        return [
            p
            for p in directory.iterdir()
            if not p.is_symlink() and not p.name.startswith(".")
        ]

    entries = inventory(root)
    rows = []

    def add(folder, members, kind):
        files = sorted(
            f for f in members if f.is_file() and f.suffix.lower() in (".tif", ".tiff")
        )
        if not files:
            return
        metrics = [f.stat() for f in files]
        known = sum((s.st_dev, s.st_ino) in used for s in metrics)
        if known == len(files):
            return
        status = "check"
        if known:
            status = "mixed"
        elif any(not s.st_size for s in metrics) or any(
            f.suffix.lower() in (".part", ".partial", ".tmp") for f in members
        ):
            status = "writing"
        elif kind == "grid" and (
            len(files) < 2 or not all(GRID.search(f.name) for f in files)
        ):
            status = "incomplete"
        manifest = [[f.name, s.st_size, s.st_mtime_ns] for f, s in zip(files, metrics)]
        rows.append(
            dict(
                path=str(folder),
                kind=kind,
                name=folder.name,
                files=len(files),
                status=status,
                signature=hashlib.sha256(json.dumps(manifest).encode()).hexdigest(),
            )
        )

    dirs = [p for p in entries if p.is_dir() and CYCLE.fullmatch(p.name)]
    for d in dirs:
        add(d, inventory(d), "grid")
    if any(
        GRID.search(f.name) and f.suffix.lower() in (".tif", ".tiff") for f in entries
    ):
        add(root, entries, "grid")
    else:
        for p in entries:
            if p.is_file() and p.suffix.lower() in (".tif", ".tiff"):
                add(
                    p,
                    [p, *[f for f in entries if f.name.startswith(p.name + ".")]],
                    "raw" if root.name == "raw" else "image",
                )
    return sorted(
        rows, key=lambda r: re.sub(r"\d+", lambda m: m[0].zfill(12), r["name"])
    )


def suggestions(v):
    """Flag windows for a person to inspect. Loss by itself is not a reason to rescan."""
    result = []
    for info in (adaptive.latest(v) or {}).get("cycles", []):
        j = info["cycle"] - 1
        root = adaptive._group_dir(v.folder / "adaptive", j)
        for name in ("registration.csv", "tissue/regions.csv"):
            path = root / name
            if (
                not path.resolve().is_relative_to(v.folder.resolve())
                or sha(path) != info["files"][name]
            ):
                raise ValueError("Cycle QC changed. Refresh it before planning.")
            with path.open(encoding="utf8", newline="") as f:
                for row in csv.DictReader(f):
                    if name == "registration.csv":
                        if row["flag"] != "True":
                            continue
                        score = 2
                        reason = row["reason"] or "Registration flagged"
                    else:
                        useful = sum(
                            int(row[k])
                            for k in ("retained", "candidate", "uncovered", "uncertain")
                        )
                        if useful < 100:
                            continue
                        frac = (int(row["uncertain"]) + int(row["candidate"])) / useful
                        if frac < 0.05:
                            continue
                        score = frac
                        reason = f"Inspect signal loss or uncertainty ({100 * frac:.1f}% of supported samples)"
                    x, y, w, h = [int(row[k]) for k in ("x", "y", "w", "h")]
                    x1, y1 = max(0, x), max(0, y)
                    x2, y2 = min(v.w, x + w), min(v.h, y + h)
                    if x2 > x1 and y2 > y1:
                        result.append(
                            dict(
                                cycle=j + 1,
                                box=[x1, y1, x2 - x1, y2 - y1],
                                reason=reason,
                                priority=score,
                            )
                        )
    return sorted(result, key=lambda r: (-r["priority"], -r["cycle"]))[:30]


def plan(v, boxes, markers, reference_channel, *, destination=None):
    """Export native-pixel ROIs for an operator to verify against stage coordinates."""
    v.verify()
    if type(reference_channel) is not int or not 0 <= reference_channel < len(v.names):
        raise ValueError("Choose a repeated registration marker.")
    if (
        not isinstance(markers, list)
        or len(markers) > 200
        or any(not isinstance(m, str) or not m.strip() or len(m) > 120 for m in markers)
    ):
        raise ValueError("Supply the planned markers as a list of names.")
    markers = list(
        dict.fromkeys([v.names[reference_channel], *[m.strip() for m in markers]])
    )
    if not isinstance(boxes, list) or not 1 <= len(boxes) <= 1000:
        raise ValueError("Pin a crop or select a QC suggestion.")
    features = []
    for i, box in enumerate(boxes, 1):
        if (
            not isinstance(box, list)
            or len(box) != 4
            or any(type(n) is not int for n in box)
        ):
            raise ValueError("Use integer X, Y, width and height.")
        x, y, w, h = box
        if min(x, y) < 0 or min(w, h) <= 0 or x + w > v.w or y + h > v.h:
            raise ValueError("Keep each region inside the fixed image.")
        features.append(
            dict(
                type="Feature",
                properties=dict(name=f"Revisit {i}", xywh=box, markers=markers),
                geometry=dict(
                    type="Polygon",
                    coordinates=[
                        [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]
                    ],
                ),
            )
        )
    payload = dict(
        schema="mosaic-prep.revisit/1",
        project_sha256=sha(v.folder / "project.json"),
        shape_yx=[v.h, v.w],
        pixel_um=v.settings["pixel"],
        reference_channel=reference_channel,
        reference_name=v.names[reference_channel],
        markers=markers,
        boxes=boxes,
        units="Level-zero IF pixels. Top-left origin. Verify stage mapping before acquisition.",
    )
    dest = Path(destination) if destination else v.folder / ("Revisit-" + key())
    dest.mkdir(exist_ok=False)
    try:
        save(dest / "plan.json", payload)
        save(
            dest / "regions.geojson", dict(type="FeatureCollection", features=features)
        )
        with (dest / "positions.csv").open("w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["region", "x", "y", "w", "h", "center_x_um", "center_y_um"]
            )
            for i, (x, y, w, h) in enumerate(boxes, 1):
                writer.writerow(
                    [
                        i,
                        x,
                        y,
                        w,
                        h,
                        (x + w / 2) * payload["pixel_um"],
                        (y + h / 2) * payload["pixel_um"],
                    ]
                )
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return dict(path=str(dest.resolve()), regions=len(features), markers=markers)


def previous_review(v):
    """Only the immediate append parent and its active review are eligible."""
    import review

    path = v.meta.get("appended_to")
    if not path or not current(v):
        return None
    parent = VirtualImage(path, device="cpu")
    if v.names[: v.meta["previous_channels"]] != parent.names or (
        parent.h,
        parent.w,
    ) != (v.h, v.w):
        raise ValueError("The parent channel list or coordinate frame changed.")
    where = review.latest(parent)
    if where is None:
        return None
    return parent, where


def inherit(v, folder, meta):
    """Copy additional review columns only after checking identity and source data."""
    import review

    parent = previous_review(v)
    if parent is None:
        raise ValueError("No current parent review with reusable labels.")
    old, where = parent
    saved = json.loads((where / "source.json").read_text(encoding="utf8"))
    if (
        saved["mask_sha256"] != meta["mask_sha256"]
        or sha(where / "labels.tif") != meta["mask_sha256"]
        or sha(current(old) / "labels.tif") != meta["mask_sha256"]
    ):
        raise ValueError("The mask changed. Transfer requires identical label images.")
    raw = current(old) / "cells.csv"
    info = json.loads((current(old) / "measurements.json").read_text(encoding="utf8"))
    if sha(raw) != info["table_sha256"] or info["table_sha256"] != saved.get(
        "measured_sha256", info["table_sha256"]
    ):
        raise ValueError("The parent measurements changed.")
    qc = review._quality(old, saved.get("table_mode", "measured"))
    source = old.folder / "adaptive" / "cells_review.csv" if qc else raw
    if qc:
        review._verify_tables(old, raw, source, info, qc)

    def frame(path):
        with path.open(encoding="utf-8-sig", newline="") as f:
            headers = next(csv.reader(f), [])
        names = [name.strip() for name in headers]
        if "CellID" not in headers or not all(names) or len(set(names)) != len(headers):
            raise ValueError(
                "A review requires CellID and unique, nonempty column names."
            )
        return (
            pd.read_csv(
                path,
                float_precision="round_trip",
                keep_default_na=False,
                na_values=[""],
            )
            .set_index("CellID", verify_integrity=True)
            .sort_index()
        )

    before = frame(source)
    stamp = sha(where / "cells.csv")
    edited = frame(where / "cells.csv")
    dest = folder / "cells.csv"
    after = frame(dest)
    if (
        not before.index.equals(edited.index)
        or not after.index.equals(edited.index)
        or not set(before).issubset(edited)
        or not set(before).issubset(after)
        or sha(where / "cells.csv") != stamp
    ):
        raise ValueError(
            "Cell IDs, QC fields or review columns differ from the parent. Use a fresh review."
        )
    for col in before:
        # The review CSV may have round-tripped through a spreadsheet. Fail closed.
        if not before[col].equals(edited[col]) or not before[col].equals(after[col]):
            raise ValueError(
                f"Values or missingness changed for {col}. Transfer stopped."
            )
    added = [c for c in edited if c not in before]
    if {name.strip() for name in added} & {name.strip() for name in after}:
        raise ValueError("An annotation conflicts with a new marker or QC field.")
    if not added:
        raise ValueError("No additional annotation or gate columns to transfer.")
    # Keep strings such as '001' and 'NA' exactly as entered.
    extra = pd.read_csv(
        where / "cells.csv", dtype={c: str for c in added}, keep_default_na=False
    ).set_index("CellID", verify_integrity=True)
    # Mosaic Data creates single-marker gates as <marker>p. A spreadsheet
    # edit must not turn a QC blank into a negative or positive gate call.
    for marker in old.names:
        gate = marker + "p"
        if gate in added and extra.loc[before[marker].isna(), gate].ne("").any():
            raise ValueError(f"Missing {marker} values require blank gate calls.")
    if sha(where / "cells.csv") != stamp:
        raise ValueError("The parent review changed during transfer.")
    after.join(extra[added], validate="one_to_one").reset_index().to_csv(
        dest, index=False
    )
    meta.update(
        inherited_columns=added, prior_review_sha256=stamp, table_sha256=sha(dest)
    )
