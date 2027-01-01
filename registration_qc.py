"""Pairwise marker registration review and immutable translation revisions.

Coordinates are level-zero pixels. Positive correction moves the moving marker
right (+x) or down (+y). Channel and field indices are zero-based.
"""

import argparse
import base64
import copy
import csv
import itertools
import json
import math
import re
import shutil
import time
from pathlib import Path

import cv2
import numpy as np

from segment import sha
from source import save
from virtual import VirtualImage, display
from workflow import key

MAX_SHIFT = 512
MIN_PEAK = 0.35
SAMPLE_SIZE = 1024


def estimate_origin(v, origin_yx, extent_yx):
    """Approximate top-left of an incoming acquisition in native canvas pixels."""
    origin = np.asarray(origin_yx)
    if (
        origin.shape != (2,)
        or origin.dtype.kind not in "iuf"
        or not np.isfinite(origin).all()
        or np.any(origin >= [v.h, v.w])
        or np.any(origin <= -np.asarray(extent_yx, dtype=float))
    ):
        raise ValueError("Supply a finite Y X origin overlapping the reference canvas.")
    return origin.astype(float)


def anchors(v):
    """Suggest a valid global marker index for each acquisition, including legacy imports."""
    out = []
    start = 0
    for group, record in zip(v.groups, v.meta["alignment"]):
        count = len(group["names"])
        index = record.get("anchor", v.settings.get("anchor", 0))
        if type(index) != int or not 0 <= index < count:
            index = next(
                (
                    i
                    for i, n in enumerate(v.names[start : start + count])
                    if re.match(r"^(dna|dapi|hoechst)", n, flags=re.IGNORECASE)
                ),
                0,
            )
        out.append(start + index)
        start += count
    return out


def _pair(v, reference, moving):
    if any(
        type(index) != int or not 0 <= index < len(v.channels)
        for index in (reference, moving)
    ):
        raise ValueError("Select valid reference and moving channels.")
    if reference == moving:
        raise ValueError("Select two different channels.")
    r, j = v.channels[reference][0], v.channels[moving][0]
    kind = (
        "region"
        if v.groups[j].get("kind") == "stitched" or len(v.positions[j]) == 1
        else "tile"
    )
    return j, kind, j != 0 and j != r


def _device(v, device):
    if device is None:
        device = v.settings.get("device", "cpu")
    if device != "cpu":
        from accelerate import require_device

        require_device(device)
    return device


def _rects(v, j, kind):
    if kind == "region":
        # A stitched crop can occupy only a small fraction of the fixed canvas.
        top, left, bottom, right = 0, 0, v.h, v.w
        if (
            j
            and (
                v.meta["alignment"][j].get("origin_yx") is not None
                or np.any(np.array(v.groups[j]["size"]) < [v.h, v.w])
            )
            and not v.local_warps[j]
        ):
            pos = v.positions[j][0]
            top, left = np.maximum(0, np.ceil(pos)).astype(int)
            bottom, right = np.minimum(
                [v.h, v.w], np.floor(pos + v.groups[j]["size"])
            ).astype(int)
        if bottom <= top or right <= left:
            yield int(left), int(top), 0, 0
            return
        ys = np.linspace(
            top, bottom, 1 + min(12, math.ceil((bottom - top) / SAMPLE_SIZE)), dtype=int
        )
        xs = np.linspace(
            left, right, 1 + min(12, math.ceil((right - left) / SAMPLE_SIZE)), dtype=int
        )
        for y, t in itertools.pairwise(ys):
            for x, r in itertools.pairwise(xs):
                yield int(x), int(y), int(r - x), int(t - y)
    else:
        h, w = v.groups[j]["size"]
        for top, left in v.positions[j]:
            x, y = math.floor(left), math.floor(top)
            x0, y0 = max(0, min(v.w, x)), max(0, min(v.h, y))
            yield x0, y0, max(0, min(x + w, v.w) - x0), max(0, min(y + h, v.h) - y0)


def _structure(image):
    a = image.astype(np.float32)
    smooth = cv2.GaussianBlur(a, (0, 0), 1.0)
    return smooth - cv2.GaussianBlur(a, (0, 0), 5.0)


def _support(detail):
    # Positive band-pass contrast highlights nuclear texture across staining
    # scales. An independent threshold per image limits gain-induced changes.
    sigma = float(detail.std())
    if sigma < 0.01:
        return np.zeros_like(detail, dtype=np.uint8)
    return (detail > 1.5 * sigma).astype(np.uint8)


def _loss(fixed, moving):
    if np.count_nonzero(fixed) < 32:
        return None
    nearby = cv2.dilate(moving, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    return float(
        np.count_nonzero((nearby == 0) & (fixed != 0)) / np.count_nonzero(fixed)
    )


def _residual(a, b, radius, device):
    """Compare every valid displacement across the same radius on both devices."""
    r = radius
    core = b[r:-r, r:-r]
    if core.std() < 0.01 or a[r:-r, r:-r].std() < 0.01:
        return None
    if device == "cuda":
        from accelerate import ncc_scores

        scores = ncc_scores(a, core, device=device)
    else:
        scores = cv2.matchTemplate(a, core, cv2.TM_CCOEFF_NORMED)
    return _score_residual(scores, r)


def _score_residual(scores, r):
    """Fit the peak and screen competing matches using the complete NCC map."""
    ncc = float(scores[r, r])
    _, peak, _, (x, y) = cv2.minMaxLoc(scores)
    if y == 0 or x == 0 or y == scores.shape[0] - 1 or x == scores.shape[1] - 1:
        return ncc, peak, None, None, False, "search boundary"

    def refine(row, i):
        lo, mid, hi = map(float, row[i - 1 : i + 2])
        den = 2 * mid - lo - hi
        return 0.5 * (hi - lo) / den if den > 0 else 0.0

    dx = x - r + refine(scores[y], x)
    dy = y - r + refine(scores[:, x], y)
    if peak < MIN_PEAK or peak + 1e-3 < ncc:
        return ncc, peak, None, None, False, "weak match"
    # Reject repeated peaks when comparing broad template searches.
    scores[max(0, y - 5) : y + 6, max(0, x - 5) : x + 6] = -1
    if float(scores.max()) >= peak - 0.025:
        return ncc, peak, None, None, False, "ambiguous match"
    return ncc, peak, dx, dy, True, ""


def _row(v, reference, moving, index, rect, device):
    x, y, w, h = rect
    sw, sh = min(w, SAMPLE_SIZE), min(h, SAMPLE_SIZE)
    roi = (x + (w - sw) // 2, y + (h - sh) // 2, sw, sh)
    row = {
        "id": index,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "sample": list(roi),
        "ncc": None,
        "peak": None,
        "dx": None,
        "dy": None,
        "shift": None,
        "loss": None,
        "reliable": False,
        "flag": True,
        "reason": "",
    }
    if min(sw, sh) < 48:
        row["reason"] = "insufficient coverage"
        return row
    a, b = (_structure(v.read(ch, *roi)) for ch in [reference, moving])
    radius = min(64, min(sw, sh) // 5)
    center = np.s_[radius:-radius, radius:-radius]
    ref, other = _support(a), _support(b)
    row["loss"] = _loss(ref[center], other[center])
    result = _residual(a, b, radius, device)
    if result is None:
        row["reason"] = "insufficient texture"
        return row
    ncc, peak, dx, dy, reliable, reason = result
    row.update(ncc=ncc, peak=peak, dx=dx, dy=dy, reliable=reliable, reason=reason)
    if not reliable:
        return row
    row["shift"] = math.hypot(dx, dy)
    # Reevaluate the loss proxy after integer alignment, only in the common core.
    oy, ox = radius - round(dy), radius - round(dx)
    row["loss"] = _loss(
        ref[center], other[oy : oy + sh - 2 * radius, ox : ox + sw - 2 * radius]
    )
    reasons = []
    if ncc < 0.5:
        reasons.append("low correlation")
    if row["shift"] > 2:
        reasons.append("residual >2 px")
    if row["loss"] is not None and row["loss"] > 0.25:
        reasons.append("possible signal loss")
    row.update(reason=", ".join(reasons), flag=bool(reasons))
    return row


def _measure(v, reference, moving, log, device, field=None):
    j, kind, editable = _pair(v, reference, moving)
    device = _device(v, device)
    v.verify()
    rects = list(_rects(v, j, kind))
    rows = []
    for i, rect in enumerate(rects):
        if field is not None and i != field:
            continue
        log("qc", f"Checking {kind} {i + 1}/{len(rects)}")
        row = _row(v, reference, moving, i, rect, device)
        if kind == "tile" and i in v.meta["alignment"][j].get("estimated", []):
            row["flag"] = True
            row["reason"] = (
                row["reason"] + ", " if row["reason"] else ""
            ) + "initial position estimated"
        rows.append(row)
    v.verify()
    shifts = [r["shift"] for r in rows if r["reliable"]]
    return {
        "reference": reference,
        "moving": moving,
        "kind": kind,
        "editable": editable,
        "rows": rows,
        "device": device,
        "median_shift": float(np.median(shifts)) if shifts else None,
        "flagged": sum(r["flag"] for r in rows),
    }


def _csv_label(name):
    # A marker name may come from a third-party TIFF.
    return "'" + name if name.lstrip().startswith(("=", "+", "-", "@")) else name


def scan(v, reference, moving, log=print, device=None):
    """Measure current alignment and write a new per-region CSV in the project."""
    result = _measure(v, reference, moving, log, device)
    path = (v.folder / ("Registration-" + key() + ".csv")).resolve()
    meta = {
        "project_sha256": sha(v.folder / "project.json"),
        "reference": _csv_label(v.names[reference]),
        "moving": _csv_label(v.names[moving]),
        "kind": result["kind"],
        "device": result["device"],
        "pixel_size_um": v.settings["pixel"],
    }
    with path.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[*meta, *result["rows"][0]])
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow(dict(meta, **row))
    return dict(result, csv=str(path))


def _check_field(v, j, kind, field):
    if field is not None and (
        kind != "tile" or type(field) != int or not 0 <= field < len(v.positions[j])
    ):
        raise ValueError("Select a valid raw field or the whole cycle.")


def _offset(dx, dy):
    if any(
        type(t) not in (int, float) or not math.isfinite(t) or abs(t) > MAX_SHIFT
        for t in (dx, dy)
    ):
        raise ValueError(f"Use finite offsets within ±{MAX_SHIFT} pixels per axis.")
    return float(dx), float(dy)


def _png(v, channel, rect, scale):
    image, _ = display(v.read(channel, *rect, scale=scale))
    ok, data = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    if not ok:
        raise ValueError("Unable to encode registration preview.")
    return base64.b64encode(data).decode("ascii")


def preview(v, reference, moving, point=None, dx=0, dy=0, field=None):
    """Return two contrast-stretched PNGs, never mutate the active image."""
    j, kind, editable = _pair(v, reference, moving)
    _check_field(v, j, kind, field)
    dx, dy = _offset(dx, dy)
    v.verify()
    if point is not None:
        if (
            not isinstance(point, (list, tuple))
            or len(point) != 2
            or not all(type(i) in (int, float) and math.isfinite(i) for i in point)
        ):
            raise ValueError("Use a native [x, y] center.")
        w, h = min(v.w, 960), min(v.h, 800)
        x, y = [
            max(0, min(n - k, round(p) - k // 2))
            for n, k, p in zip((v.w, v.h), (w, h), point)
        ]
        scale = 1
    else:
        x = y = 0
        h, w = v.h, v.w
        scale = 2 ** min(7, max(0, math.ceil(math.log2(max(w, h) / 1152))))
    rect = [x, y, w, h]
    probe = v
    if dx or dy:
        if not editable:
            raise ValueError("Only a separate moving cycle can be shifted.")
        probe = VirtualImage(v.folder, device=v.settings.get("device", "cpu"))
        probe.positions[j][slice(None) if field is None else field] += [dy, dx]
    try:
        return {
            "reference": _png(v, reference, rect, scale),
            "moving": _png(probe, moving, rect, scale),
            "rect": rect,
            "scale": scale,
            "width": math.ceil(w / scale),
            "height": math.ceil(h / scale),
        }
    finally:
        if probe is not v:
            probe.cache.cache_clear()
            probe.fields.cache_clear()


def _auto(rows):
    valid = [(r["dx"], r["dy"]) for r in rows if r["reliable"]]
    if not valid or len(valid) < min(len(rows), max(2, math.ceil(len(rows) / 4))):
        raise ValueError(
            "Too few reliable matches for this correction. Inspect the markers and use a manual offset."
        )
    xy = np.array(valid)
    center = np.median(xy, axis=0)
    consensus = np.linalg.norm(xy - center, axis=1) <= 2
    if consensus.sum() <= len(xy) / 2:
        raise ValueError("No consistent translation. Inspect the fields individually.")
    return tuple(map(float, np.median(xy[consensus], axis=0)))


def revise(
    v,
    dest,
    reference,
    moving,
    field=None,
    dx=0,
    dy=0,
    auto=False,
    log=print,
    device=None,
):
    """Commit one translation as a new project, excluding segmentation and measurements."""
    t = time.perf_counter()
    j, kind, editable = _pair(v, reference, moving)
    if not editable:
        raise ValueError(
            "The first cycle and channels of the same acquisition are locked."
        )
    _check_field(v, j, kind, field)
    v.verify()
    target = Path(dest).expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new revision folder.")
    if type(auto) != bool:
        raise ValueError("Choose automatic or manual correction.")
    if auto:
        result = _measure(v, reference, moving, log, device, field)
        dx, dy = _auto(result["rows"])
    dx, dy = _offset(dx, dy)
    if math.hypot(dx, dy) < 0.01:
        raise ValueError("No measurable correction to apply.")
    pos = v.positions[j].copy()
    select = slice(None) if field is None else field
    pos[select] += [dy, dx]
    candidate = np.atleast_2d(pos[select])
    if not np.any(
        np.all((candidate + v.groups[j]["size"] > 0) & (candidate < [v.h, v.w]), axis=1)
    ):
        raise ValueError(
            "This translation would move the selection completely outside the canvas."
        )
    meta = copy.deepcopy(v.meta)
    meta["version"] = "1.6.0.dev0"
    meta["settings"]["device"] = _device(v, device)
    meta["alignment"][j]["positions_yx"] = pos.tolist()
    record = {
        "parent": str(v.folder.resolve()),
        "parent_sha256": sha(v.folder / "project.json"),
        "reference": reference,
        "moving": moving,
        "group": j,
        "field": field,
        "dx": dx,
        "dy": dy,
        "auto": auto,
        "device": result["device"] if auto else None,
    }
    meta.setdefault("registration_edits", []).append(record)
    warning = "Registration edited. Recheck alignment and rerun segmentation and quantification."
    if warning not in meta["warnings"]:
        meta["warnings"].append(warning)
    stage = target.with_name("." + target.name + "-building-" + key())
    stage.mkdir(parents=True)
    try:
        for name in meta.get("fitted_profiles", {}):
            if not re.fullmatch(r"flat_[0-9]+_[0-9]+(?:_dark)?\.tif", name):
                raise ValueError("Invalid illumination profile path.")
            out = stage / name
            shutil.copy2(v.folder / name, out)
            meta["fitted_profiles"][name] = [out.stat().st_size, out.stat().st_mtime_ns]
        v.verify()
        meta["seconds"] = round(time.perf_counter() - t, 3)
        save(stage / "project.json", meta)
        VirtualImage(stage).verify()
        stage.rename(target)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("reference", type=int)
    parser.add_argument("moving", type=int)
    parser.add_argument("--device", choices=["cpu", "cuda"])
    parser.add_argument("--destination")
    parser.add_argument("--field", type=int)
    offsets = parser.add_mutually_exclusive_group()
    offsets.add_argument("--auto", action="store_true")
    offsets.add_argument("--offset", nargs=2, type=float, metavar=("DX", "DY"))
    a = parser.parse_args()
    v = VirtualImage(a.project, device=a.device)
    if a.destination:
        if not (a.auto or a.offset):
            parser.error("Choose --auto or --offset DX DY.")
        dx, dy = a.offset or [0, 0]
        v = revise(
            v,
            a.destination,
            a.reference,
            a.moving,
            field=a.field,
            dx=dx,
            dy=dy,
            auto=a.auto,
            device=a.device,
        )
    elif a.auto or a.offset or a.field is not None:
        parser.error("A correction requires --destination.")
    res = scan(v, a.reference, a.moving, device=a.device)
    del res["rows"]
    print(json.dumps(res, indent=2))
