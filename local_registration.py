"""Local, compactly supported inverse displacements for virtual assemblies.

Coordinates, radii, and shifts are level-zero pixels. A control at (x,y) has
the old moving pixel at (x-dx,y-dy) as its source. Interpolation is performed
once after composing the saved maps, independent of rendering block size.
"""

import argparse
import copy
import json
import math
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist

KERNEL = "wendland-c2"
MAX_POINTS = 256
MAX_DISPLACEMENT = 512
MIN_RADIUS = 16
MAX_RADIUS = 16384


def _number(n):
    return type(n) in (int, float) and math.isfinite(n)


def _radius(r):
    if not _number(r) or not MIN_RADIUS <= r <= MAX_RADIUS:
        raise ValueError(f"Choose a radius of {MIN_RADIUS}–{MAX_RADIUS} native pixels.")
    return float(r)


def _kernel(r):
    t = np.maximum(1 - r, 0)
    return (t * t) ** 2 * (4 * r + 1)


@dataclass(frozen=True)
class _Warp:
    radius: float
    xy: np.ndarray
    weights: np.ndarray
    bound: float
    slope: float


def _compile(width, height, data):
    if not isinstance(data, dict) or data.get("kernel") != KERNEL:
        raise ValueError("Unknown local registration kernel.")
    radius = _radius(data.get("radius"))
    points = data.get("points")
    if not isinstance(points, list) or not 1 <= len(points) <= MAX_POINTS:
        raise ValueError(f"Choose 1–{MAX_POINTS} control points.")
    nums = []
    for p in points:
        if not isinstance(p, dict) or not all(
            _number(p.get(k)) for k in ("x", "y", "dx", "dy")
        ):
            raise ValueError("Use finite x, y, dx and dy values in native pixels.")
        x, y, dx, dy = [p[k] for k in ("x", "y", "dx", "dy")]
        if not (
            0 <= x < width
            and 0 <= y < height
            and 0 <= x - dx < width
            and 0 <= y - dy < height
        ):
            raise ValueError("Both ends of a landmark must lie inside the slide.")
        nums.append((x, y, dx, dy))
    a = np.array(nums, dtype=np.float64)
    xy = a[:, :2]
    d = cdist(xy, xy) / radius
    basis = _kernel(d)
    if not np.linalg.cond(basis) < 1e7:
        raise ValueError("Move overlapping landmarks apart or reduce the radius.")
    weights = np.linalg.solve(basis, a[:, 2:])
    # At any location, active supports are pairwise within 2R. Because the
    # kernel is at most 1 and |k'(r)| <= 135/64, each row sum conservatively
    # bounds displacement and the operator norm of its spatial derivative.
    bound = float(np.max((d < 2) @ np.linalg.norm(weights, axis=1)))
    slope = (135 / 64) * bound / radius
    if not math.isfinite(slope) or slope >= 0.9:
        raise ValueError(
            "The fit could fold the image. Reduce shifts, spread the points or adjust the radius."
        )
    return _Warp(radius, xy, weights, bound, slope)


def compile_warps(width, height, records):
    if not isinstance(records, list) or len(records) > 32:
        raise ValueError("Invalid or overly long list of local registration edits.")
    warps = tuple(_compile(width, height, r) for r in records)
    if sum(w.bound for w in warps) > MAX_DISPLACEMENT:
        raise ValueError(
            "The local displacement bound exceeds 512 px. Align the cycle globally first."
        )
    if math.prod(1 - w.slope for w in warps) < 0.01:
        raise ValueError(
            "Stacked controls could compress the image excessively. Start from an earlier revision."
        )
    return warps


def _inverse(warps, xx, yy):
    """Map a native grid to source coordinates in reverse edit order."""
    regular = xx.ndim == 2
    for warp in reversed(warps):
        radius = warp.radius
        lo_x, hi_x = xx.min() - radius, xx.max() + radius
        lo_y, hi_y = yy.min() - radius, yy.max() + radius
        dx = np.zeros_like(xx)
        dy = np.zeros_like(yy)
        for (cx, cy), (wx, wy) in zip(warp.xy, warp.weights):
            if not (lo_x < cx < hi_x and lo_y < cy < hi_y):
                continue
            # The first dense grid is rectilinear. Clip to each basis
            # function's compact support before allocating its weight map.
            if regular:
                x, y = xx[0, 0], yy[0, 0]
                span = np.s_[
                    max(0, math.floor(cy - y - radius)) : math.ceil(cy - y + radius)
                    + 1,
                    max(0, math.floor(cx - x - radius)) : math.ceil(cx - x + radius)
                    + 1,
                ]
                xs, ys = xx[span][:1], yy[span][:, :1]
            else:
                xs, ys, span = xx, yy, np.s_[...]
            r = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2) / radius
            k = _kernel(r)
            dx[span] += wx * k
            dy[span] += wy * k
        xx -= dx
        yy -= dy
        regular = False
    return xx, yy


def coordinates(v, j, x, y, w, h):
    """Native parent (map_x, map_y) for one requested output rectangle."""
    xx, yy = np.meshgrid(
        np.arange(x, x + w, dtype=float), np.arange(y, y + h, dtype=float)
    )
    return _inverse(v.local_warps[j], xx, yy)


def render(v, j, ch, x, y, w, h, corrected):
    """Pull back the source image in bounded chunks with one bilinear sampling."""
    result = np.empty((h, w), dtype=v.dtype)
    for oy in range(0, h, 768):
        for ox in range(0, w, 768):
            yy, xx = y + oy, x + ox
            ny, nx = min(h - oy, 768), min(w - ox, 768)
            dst = result[oy : oy + ny, ox : ox + nx]
            if not any(
                np.any(
                    (warp.xy[:, 0] > xx - warp.radius)
                    & (warp.xy[:, 0] < xx + nx + warp.radius)
                    & (warp.xy[:, 1] > yy - warp.radius)
                    & (warp.xy[:, 1] < yy + ny + warp.radius)
                )
                for warp in v.local_warps[j]
            ):
                dst[:] = v._unwarped(ch, xx, yy, nx, ny, corrected)
                continue
            X, Y = coordinates(v, j, xx, yy, nx, ny)
            left, top = max(0, math.floor(X.min())), max(0, math.floor(Y.min()))
            right = min(v.w, math.ceil(X.max()) + 1)
            bottom = min(v.h, math.ceil(Y.max()) + 1)
            if right <= left or bottom <= top:
                dst.fill(0)
                continue
            raw = v._unwarped(ch, left, top, right - left, bottom - top, corrected)
            # Raw content is clipped at the fixed canvas. A zero-valued
            # exterior provides continuous interpolation at the true edge.
            X -= left
            Y -= top
            map_coordinates(
                raw,
                (Y, X),
                order=1,
                mode="grid-constant",
                cval=0,
                output=dst,
                prefilter=False,
            )
    return result


def _editable(v, reference, moving):
    from registration_qc import _pair

    j, _, editable = _pair(v, reference, moving)
    if not editable:
        raise ValueError(
            "Choose another moving acquisition. The first acquisition is locked."
        )
    return j


def _validate(v, j, points, radius):
    data = {"kernel": KERNEL, "radius": radius, "points": points}
    previous = v.meta["alignment"][j].get("local_warps", [])
    warps = compile_warps(v.w, v.h, [*previous, data])
    # Confirm that proposed landmarks sample a source field, not empty space
    # between fields or beyond a clipped, translated acquisition.
    xx, yy = warps[-1].xy.T
    oldx, oldy = _inverse(warps, xx.copy(), yy.copy())
    for x, y in zip(oldx, oldy):
        rel = np.array([y, x]) - v.positions[j]
        if not np.any(((rel >= -1e-6) & (rel < v.groups[j]["size"])).all(axis=1)):
            raise ValueError("A landmark falls outside the moving image coverage.")
    return data, warps


def suggest(v, reference, moving, rows, radius):
    """Propose local residuals from high-confidence matches with nearby support."""
    j = _editable(v, reference, moving)
    radius = _radius(radius)
    candidates = []
    for r in rows:
        if not r.get("reliable") or not _number(r.get("peak")) or r["peak"] < 0.5:
            continue
        if (
            not _number(r.get("loss"))
            or r["loss"] > 0.25
            or "estimated" in r.get("reason", "")
        ):
            continue
        if not all(_number(r.get(k)) for k in ("dx", "dy")):
            continue
        x, y, w, h = r["sample"]
        candidates.append(
            (x + (w - 1) / 2, y + (h - 1) / 2, r["dx"], r["dy"], r["peak"])
        )
    if len(candidates) < 3:
        raise ValueError(
            "Need at least three reliable matches with retained texture. Place points manually."
        )
    a = np.array(candidates, dtype=float)
    if not np.isfinite(a).all():
        raise ValueError("Invalid QC values. Scan the pair again.")
    distance, indices = cKDTree(a[:, :2]).query(a[:, :2], k=min(len(a), 7))
    keep = []
    for i, neighbors in enumerate(indices):
        # Local median/MAD suppress isolated bad matches. Keep the original
        # shift of each accepted landmark so smooth gradients survive.
        others = neighbors[(neighbors != i) & (distance[i] <= 2 * radius)]
        if len(others) < 2:
            continue
        med = np.median(a[others, 2:4], axis=0)
        mad = np.median(np.linalg.norm(a[others, 2:4] - med, axis=1))
        if np.linalg.norm(a[i, 2:4] - med) <= max(1.5, 3 * mad):
            keep.append(i)
    points = []
    for i in sorted(keep, key=lambda n: -a[n, 4]):
        x, y, dx, dy, _ = a[i]
        if any(math.hypot(x - p["x"], y - p["y"]) < 0.1 * radius for p in points):
            continue
        points.append({"x": float(x), "y": float(y), "dx": float(dx), "dy": float(dy)})
        if len(points) == MAX_POINTS:
            break
    if len(points) < 3:
        raise ValueError(
            "Too few mutually supported landmarks. Check the markers or increase the radius."
        )
    _validate(v, j, points, radius)
    return points


def preview(v, reference, moving, points, radius, point=None):
    """Use the same transform and PNG normalization as a saved revision."""
    import registration_qc as qc

    if points == []:
        return qc.preview(v, reference, moving, point=point)
    j = _editable(v, reference, moving)
    _, warps = _validate(v, j, points, radius)
    probe = copy.copy(v)
    probe.local_warps = v.local_warps.copy()
    probe.local_warps[j] = warps
    return qc.preview(probe, reference, moving, point=point)


def revise(v, dest, reference, moving, points, radius, log=print):
    """Save an isolated project, retaining sources and calibration, excluding analyses."""
    from segment import sha
    from source import save
    from virtual import VirtualImage
    from workflow import key

    start = time.perf_counter()
    v.verify()
    j = _editable(v, reference, moving)
    target = Path(dest).expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new folder for the local revision.")
    data, warps = _validate(v, j, points, radius)
    if max(math.hypot(p["dx"], p["dy"]) for p in points) < 0.01:
        raise ValueError("No measurable correction to apply.")
    log(
        "registration", f"Applying {len(points)} local landmarks to acquisition {j + 1}"
    )
    parent = v.folder / "project.json"
    initial = sha(parent)
    if json.loads(parent.read_text(encoding="utf8")) != v.meta:
        raise ValueError("The parent project changed. Reopen the project.")
    meta = copy.deepcopy(v.meta)
    meta["version"] = "1.6.0.dev0"
    meta["settings"]["device"] = v.settings.get("device", "cpu")
    meta["alignment"][j].setdefault("local_warps", []).append(data)
    meta.setdefault("registration_edits", []).append(
        {
            "method": "local",
            "kernel": KERNEL,
            "group": j,
            "reference": reference,
            "moving": moving,
            "parent": str(v.folder.resolve()),
            "parent_sha256": initial,
            "radius": radius,
            "landmarks": len(points),
            "max_displacement_bound": warps[-1].bound,
            "gradient_bound": warps[-1].slope,
        }
    )
    warning = "Local alignment edited. Inspect residuals, then repeat cell analysis."
    if warning not in meta["warnings"]:
        meta["warnings"].append(warning)
    stage = target.with_name("." + target.name + "-building-" + key())
    stage.mkdir(parents=True)
    try:
        for name in meta.get("fitted_profiles", {}):
            if not re.fullmatch(r"flat_[0-9]+_[0-9]+(?:_dark)?\.tif", name):
                raise ValueError("Invalid fitted profile name.")
            file = stage / name
            shutil.copy2(v.folder / name, file)
            meta["fitted_profiles"][name] = [
                file.stat().st_size,
                file.stat().st_mtime_ns,
            ]
        v.verify()
        if sha(parent) != initial:
            raise ValueError("The parent project changed while saving.")
        meta["seconds"] = round(time.perf_counter() - start, 3)
        save(stage / "project.json", meta)
        VirtualImage(stage).verify()
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(target)


def main():
    from registration_qc import scan
    from virtual import VirtualImage

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project")
    p.add_argument("reference", type=int)
    p.add_argument("moving", type=int)
    p.add_argument("--radius", type=float, default=1536)
    p.add_argument("--device", choices=["cpu", "cuda"])
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--suggest", type=Path, metavar="NEW_POINTS_JSON")
    choice.add_argument("--points", type=Path)
    p.add_argument("--destination", type=Path)
    a = p.parse_args()
    v = VirtualImage(a.project, device=a.device)
    if a.suggest:
        if a.destination:
            p.error(
                "Inspect the suggestions before saving. Use --points with --destination."
            )
        result = scan(v, a.reference, a.moving)
        points = suggest(v, a.reference, a.moving, result["rows"], a.radius)
        with a.suggest.open("x", encoding="utf8") as output:
            json.dump(points, output, indent=2, allow_nan=False)
    else:
        if not a.destination:
            p.error("Choose a new --destination folder.")
        points = json.loads(a.points.read_text(encoding="utf8"))
        print(revise(v, a.destination, a.reference, a.moving, points, a.radius).folder)


if __name__ == "__main__":
    main()
