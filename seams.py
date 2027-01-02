"""Inspect unblended anchor overlaps and make a separate, verified geometry revision."""

import argparse
import copy
import json
import math
import re
import shutil
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

import registration_qc as qc
from segment import sha
from source import save
from virtual import VirtualImage
from workflow import key

LIMIT = 8


def _overlaps(positions, size):
    # Consider side neighbors, excluding diagonal corner intersections.
    starts = np.floor(positions).astype(int)
    extent = np.asarray(size)
    pairs = cKDTree(starts / extent).query_pairs(1.05, p=np.inf)
    for i, j in sorted(pairs):
        lo = np.maximum(starts[i], starts[j])
        span = np.minimum(starts[i], starts[j]) + extent - lo
        f = span / extent
        if f.max() >= 0.55 and f.min() <= 0.5:
            yield i, j, lo, span


def _axis_consensus(offsets):
    """Accept one strong shared axis when small perpendicular drift changes sign."""
    if len(offsets) != 3 or min(row[3] for row in offsets) < 0.9:
        return None
    for axis in (0, 1):
        steps = {round(row[axis]) for row in offsets}
        cross = [row[1 - axis] for row in offsets]
        if len(steps) == 1 and -1.5 <= min(cross) <= 0 <= max(cross) <= 1.5:
            step = steps.pop()
            if abs(step) >= 2:
                return (step, 0) if axis == 0 else (0, step)
    return None


def _inspect(v, cycle, channel, i, j, lo, span):
    y, x = map(int, lo)
    h, w = map(int, span)
    row = dict(
        cycle=cycle + 1,
        first=i + 1,
        second=j + 1,
        x=x,
        y=y,
        width=max(0, w),
        height=max(0, h),
        status="review",
        reason="insufficient overlap",
        windows=0,
        dx=None,
        dy=None,
        ncc=None,
        peak=None,
        brightness_ratio=None,
        max_residual_px=None,
    )
    if min(span) <= 0:
        row["reason"] = "gap or touching tiles"
        return row
    # Trim the largest possible empty rotated corner before measuring.
    margin = 2 + math.ceil(
        max(v.groups[cycle]["size"]) * abs(math.sin(math.radians(v.angles[cycle]))) / 2
    )
    inner = span - 2 * margin
    if min(inner) < 24 or max(inner) < 96:
        return row

    def crop(k):
        top, left = lo + margin - np.floor(v.positions[cycle][k]).astype(int)
        return v.cache(cycle, channel, k, True)[
            top : top + inner[0], left : left + inner[1]
        ]

    a, b = crop(i), crop(j)
    axis = int(np.argmax(inner))
    r = min(LIMIT + 1, int(min(inner) // 4))
    offsets = []
    for u, t in zip(np.array_split(a, 3, axis=axis), np.array_split(b, 3, axis=axis)):
        ss = tuple(
            slice(max(0, (n - 512) // 2), max(0, (n - 512) // 2) + 512) for n in u.shape
        )
        u, t = u[ss], t[ss]
        res = qc._residual(qc._structure(u), qc._structure(t), r, "cpu")
        if res is None:
            continue
        ncc, peak, dx, dy, valid, _ = res
        if valid and peak >= 0.70:
            offsets.append((dx, dy, ncc, peak))
    row["windows"] = len(offsets)
    if len(offsets) < 2:
        row["reason"] = "weak or ambiguous texture"
        return row
    residuals = [math.hypot(dx, dy) for dx, dy, _, _ in offsets]
    row.update(
        ncc=round(float(np.mean([o[2] for o in offsets])), 5),
        peak=round(float(np.mean([o[3] for o in offsets])), 5),
        max_residual_px=round(max(residuals), 3),
    )
    # Small spatial variation along a seam is not evidence for a rigid move.
    # Keep these edges in the constraint graph with zero relative motion.
    candidates = {(round(dx), round(dy)) for dx, dy, _, _ in offsets}
    if len(candidates) == 1:
        dx, dy = candidates.pop()
    elif max(residuals) <= 1.5 and row["ncc"] >= 0.85:
        dx = dy = 0
    elif single_axis := _axis_consensus(offsets):
        dx, dy = single_axis
    else:
        row["reason"] = "inconsistent displacement"
        return row
    row.update(dx=dx, dy=dy)
    va, vb = np.percentile(a, 95), np.percentile(b, 95)
    if min(va, vb) > 0:
        row["brightness_ratio"] = round(float(max(va, vb) / min(va, vb)), 3)
    if dx or dy:
        if row["peak"] - row["ncc"] >= 0.07 and math.hypot(dx, dy) <= LIMIT:
            row.update(status="shift", reason="consistent displacement")
        else:
            row.update(reason="insufficient improvement or excessive shift")
    elif (row["brightness_ratio"] or 1) > 1.5:
        row.update(reason="intensity step · check illumination")
    else:
        row.update(status="aligned", reason="")
    return row


def _solve(rows, pos, size, canvas):
    """Solve relative translations exactly. Reject inconsistent loops and extra clipping."""
    graph = defaultdict(list)
    for row in rows:
        if row["status"] not in ("aligned", "shift"):
            continue
        i, j = row["first"] - 1, row["second"] - 1
        d = np.array([row["dy"], row["dx"]])
        graph[i].append((j, d))
        graph[j].append((i, -d))
    edits = []
    seen = set()
    for seed in sorted(graph):
        if seed in seen:
            continue
        offsets = {seed: np.zeros(2, dtype=int)}
        stack = [seed]
        valid = True
        while stack:
            i = stack.pop()
            seen.add(i)
            for j, d in graph[i]:
                candidate = offsets[i] + d
                if j in offsets:
                    if not np.array_equal(candidate, offsets[j]):
                        valid = False
                else:
                    offsets[j] = candidate
                    stack.append(j)
        if not valid:
            continue
        # Leave the largest already-aligned subgrid in its original location.
        origin = Counter(tuple(s) for s in offsets.values()).most_common(1)[0][0]
        moves = []
        for i, delta in offsets.items():
            d = delta - origin
            if not d.any():
                continue
            new = pos[i] + d
            if (
                np.linalg.norm(d) > LIMIT
                or np.any(new < np.minimum(0, pos[i]))
                or np.any(new + size > np.maximum(canvas, pos[i] + size))
            ):
                valid = False
                break
            moves.append(dict(field=i + 1, dy=int(d[0]), dx=int(d[1])))
        if valid:
            edits.extend(moves)
    return edits


def inspect(v, log=print):
    v.verify()
    result = []
    for j, anchor in enumerate(qc.anchors(v)):
        group = v.groups[j]
        rows = []
        reason = ""
        if group.get("kind") == "stitched" or len(v.positions[j]) < 2:
            reason = "No raw tile overlaps available"
        elif v.local_warps[j]:
            reason = "Existing local warp · review in Registration QC"
        else:
            log("seams", f"Inspecting cycle {j + 1} · {v.names[anchor]}")
            for pair in _overlaps(v.positions[j], group["size"]):
                rows.append(_inspect(v, j, v.channels[anchor][1], *pair))
            if not rows:
                reason = "No neighboring overlaps found"
        edits = _solve(rows, v.positions[j], group["size"], [v.h, v.w])
        result.append(
            dict(cycle=j + 1, anchor=anchor, reason=reason, rows=rows, edits=edits)
        )
    v.verify()
    return result


def _confirm(before, after):
    for old, new in zip(before, after, strict=True):
        if not old["edits"]:
            continue
        pairs = {(r["first"], r["second"]): r for r in new["rows"]}
        moved = {r["field"] for r in old["edits"]}
        for row in old["rows"]:
            edge = row["first"], row["second"]
            if not moved.intersection(edge) or row["status"] == "review":
                continue
            check = pairs.get(edge)
            if (
                not check
                or check["dx"] != 0
                or check["dy"] != 0
                or check["ncc"] < row["peak"] - 0.05
            ):
                raise ValueError(
                    "Correction did not verify at all affected seams. Keep the original project."
                )
        if any(
            r["status"] == "shift" and moved.intersection((r["first"], r["second"]))
            for r in new["rows"]
        ):
            raise ValueError("A shifted seam remains. Inspect the original project.")


def revise(v, dest, log=print):
    """Never copy labels, measurements, approvals or cached renders after moving fields."""
    target = Path(dest).resolve()
    if target.exists():
        raise FileExistsError(target)
    project = v.folder / "project.json"
    digest = sha(project)
    if json.loads(project.read_bytes()) != v.meta:
        raise ValueError("Reopen the changed project before correcting seams.")
    started = time.perf_counter()
    scans = inspect(v, log)
    if not any(rec["edits"] for rec in scans):
        raise ValueError(
            "No safe tile shifts found. Check General QC for weak overlaps, gaps or intensity steps."
        )
    meta = copy.deepcopy(v.meta)
    for rec, alignment in zip(scans, meta["alignment"], strict=True):
        for edit in rec["edits"]:
            y, x = alignment["positions_yx"][edit["field"] - 1]
            alignment["positions_yx"][edit["field"] - 1] = [
                y + edit["dy"],
                x + edit["dx"],
            ]
    meta["settings"]["device"] = v.settings.get("device", "cpu")
    meta.setdefault("registration_edits", []).append(
        dict(
            method="seam overlap",
            parent=str(v.folder.resolve()),
            parent_sha256=digest,
            cycles=[
                dict(cycle=r["cycle"], moves=r["edits"]) for r in scans if r["edits"]
            ],
        )
    )
    meta["warnings"].append(
        "Seams revised. Inspect registration across cycles and repeat segmentation and quantification."
    )
    stage = target.with_name(".seams-" + key())
    stage.mkdir(parents=True)
    try:
        for name in meta.get("fitted_profiles", {}):
            if not re.fullmatch(r"flat_[0-9]+_[0-9]+(?:_dark)?\.tif", name):
                raise ValueError("Invalid flat field path.")
            out = stage / name
            shutil.copy2(v.folder / name, out)
            meta["fitted_profiles"][name] = [out.stat().st_size, out.stat().st_mtime_ns]
        save(stage / "project.json", meta)
        trial = VirtualImage(stage)
        after = inspect(trial, log)
        _confirm(scans, after)
        # Reject corrections that displace previously aligned cycle anchors.
        for row in scans[1:]:
            if not (row["edits"] or scans[0]["edits"]):
                continue
            checks = [
                qc._measure(obj, scans[0]["anchor"], row["anchor"], log, "cpu")
                for obj in (v, trial)
            ]
            for a, b in zip(checks[0]["rows"], checks[1]["rows"], strict=True):
                if a["reliable"] and (not b["reliable"] or b["shift"] > a["shift"] + 1):
                    raise ValueError(
                        "Cycle registration deteriorated. Review anchor fields before correcting seams."
                    )
        v.verify()
        if sha(project) != digest:
            raise ValueError("Project changed during seam review.")
        meta["seconds"] = round(time.perf_counter() - started, 3)
        save(stage / "project.json", meta)
        save(stage / "seams.json", dict(before=scans, after=after))
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument(
        "destination",
        help="New project for --correct or a new JSON file for inspection",
    )
    parser.add_argument("--correct", action="store_true")
    parser.add_argument("--device", choices=["cpu", "cuda"])
    args = parser.parse_args()
    view = VirtualImage(args.project, device=args.device)
    if args.correct:
        print(revise(view, args.destination).folder)
    else:
        result = inspect(view)
        with open(args.destination, "x", encoding="utf8") as f:
            json.dump(result, f, indent=2, allow_nan=False)
