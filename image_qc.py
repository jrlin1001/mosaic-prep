"""Sample native virtual-image windows for an offline image-quality review."""

import argparse
import base64
import csv
import itertools
import json
import math
import shutil
from html import escape
from pathlib import Path

import cv2
import numpy as np

from segment import sha
from source import save
from virtual import VirtualImage, display


def _axis(length, grid, size):
    n = min(grid, math.ceil(length / size))
    edges = [i * length // n for i in range(n + 1)]
    for lo, hi in itertools.pairwise(edges):
        width = min(size, hi - lo)
        yield (lo + hi - width) // 2, width


def _support(v, anchor, boxes):
    """Threshold the pooled smoothed reference. Do not infer tissue on flat slides."""
    blurred = [cv2.GaussianBlur(v.read(anchor, *box), (0, 0), 1.5) for box in boxes]
    # A histogram over all sampled windows gives a single native-intensity
    # threshold, including when a window contains only background.
    hist = np.zeros(v.maxval + 1, dtype=np.float64)
    for a in blurred:
        hist += np.bincount(a.ravel(), minlength=len(hist))
    prob = hist / hist.sum()
    cum = prob.cumsum()
    moment = (prob * np.arange(len(hist))).cumsum()
    valid = (cum > 0) & (cum < 1 - 1e-12)
    score = np.zeros_like(hist)
    score[valid] = (moment[-1] * cum[valid] - moment[valid]) ** 2 / (
        cum[valid] * (1 - cum[valid])
    )
    level = int(score.argmax()) if valid.any() else v.maxval
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    masks = [
        cv2.dilate((a > level).astype("uint8"), kernel).astype(bool) for a in blurred
    ]
    return level, masks


def _optics(a):
    """Relative edge and directional banding proxies. Undefined on flat fields."""
    f = a.astype("float32")
    sd = float(f.std())
    if not sd or min(a.shape) < 3:
        return None, None
    smoothed = cv2.GaussianBlur(f, (0, 0), 0.8)
    focus = float(cv2.Laplacian(smoothed, cv2.CV_32F).std()) / sd
    stripe = max(float(np.sqrt(np.mean(np.diff(f.mean(axis=i)) ** 2))) for i in (0, 1))
    return focus, stripe / sd


def _quantiles(hist):
    """Nearest-rank percentiles from a pooled exact native-pixel histogram."""
    counts = hist.cumsum()
    return np.searchsorted(counts, counts[-1] * np.array([0.01, 0.50, 0.99])).tolist()


def _measure(v, c, boxes, masks, example, options):
    totals = np.zeros(v.maxval + 1, dtype=np.int64)
    rows = []
    for i, ((x, y, w, h), mask) in enumerate(zip(boxes, masks, strict=True)):
        a = v.read(c, x, y, w, h, **options)
        if i == example:
            crop = a
        counts = np.bincount(a.ravel(), minlength=len(totals))
        totals += counts
        low, median, high = _quantiles(counts)
        focus, stripe = _optics(a)
        # Keep only windows with enough reference support for the spatial
        # variation and relative focus checks. Retain all for clipping checks.
        frac = float(mask.mean())
        rows.append(
            {
                "window": i,
                "x": x,
                "y": y,
                "width": w,
                "height": h,
                "tissue_fraction": frac,
                "tissue_median": float(np.median(a[mask])) if frac >= 0.05 else None,
                "p01": low,
                "median": median,
                "p99": high,
                "contrast": high - low,
                "zero_fraction": float(counts[0] / a.size),
                "saturated_fraction": float(counts[-1] / a.size),
                "focus": focus,
                "stripe": stripe,
            }
        )
    low, median, high = _quantiles(totals)
    medians = [r["tissue_median"] for r in rows if r["tissue_median"] is not None]
    focus = [
        r["focus"]
        for r in rows
        if r["tissue_median"] is not None and r["focus"] is not None
    ]
    focus_ref = float(np.median(focus)) if focus else None
    spread = None
    if len(medians) >= 4 and np.median(medians) > 0:
        q10, q50, q90 = np.percentile(medians, [10, 50, 90])
        spread = float((q90 - q10) / q50)
    for r in rows:
        r["low_focus"] = bool(
            len(focus) >= 4
            and r["tissue_median"] is not None
            and r["focus"] is not None
            and r["focus"] < 0.5 * focus_ref
        )
    n = int(totals.sum())
    summary = {
        "p01": low,
        "median": median,
        "p99": high,
        "contrast": high - low,
        "zero_fraction": float(totals[0] / n),
        "saturated_fraction": float(totals[-1] / n),
        "median_focus": focus_ref,
        "low_focus_windows": sum(r["low_focus"] for r in rows),
        "max_stripe": max(
            (r["stripe"] for r in rows if r["stripe"] is not None), default=None
        ),
        "spatial_spread": spread,
    }
    return summary, rows, crop


def _flags(s, rows):
    reasons = []
    if not s["contrast"]:
        reasons.append("Narrow range")
    if s["zero_fraction"] >= 0.95:
        reasons.append("Mostly zero")
    if max(r["saturated_fraction"] for r in rows) >= 0.01:
        reasons.append("Clipping")
    if s["low_focus_windows"]:
        reasons.append("Low focus")
    if (s["max_stripe"] or 0) >= 0.25:
        reasons.append("Banding")
    if (s["spatial_spread"] or 0) >= 1:
        reasons.append("Uneven signal")
    return ", ".join(reasons)


def _comparison(v, c, compare):
    if compare:
        if c in getattr(v, "background", {}):
            return "Before background", {"background": False}
        g = v.groups[v.channels[c][0]]
        if g.get("kind") != "stitched" and g.get(
            "correction", v.settings.get("correction")
        ) in ("supplied", "fit"):
            return "Before illumination", {"corrected": False}
    return "", None


def _csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            marker = row["marker"]
            if marker.lstrip().startswith(("=", "+", "-", "@")):
                row = dict(row, marker="'" + marker)
            writer.writerow(row)


def _fmt(n):
    return "—" if n is None else f"{n:.4g}"


def _map(rows, cols, label, key):
    vals = [r[key] for r in rows if r[key] is not None]
    peak = max(vals, default=0)
    blocks = []
    for r in rows:
        val = r[key]
        alpha = 0.08 + 0.92 * val / peak if peak and val is not None else 0.08
        color = "#dedee6" if val is None else f"rgba(92,65,183,{alpha:.3f})"
        title = f"X {r['x']}, Y {r['y']} · {label} {_fmt(val)}"
        blocks.append(f'<i title="{title}" style="background:{color}"></i>')
    return (
        f'<figure><figcaption>{label}</figcaption><div class="map" style="grid-template-columns:repeat({cols},1fr)">'
        f"{''.join(blocks)}</div><small>0 – {_fmt(peak) if vals else '—'}</small></figure>"
    )


def _image(array, label, limits):
    a, _ = display(array, limits)
    if max(a.shape) > 180:
        scale = 180 / max(a.shape)
        a = cv2.resize(
            a,
            (max(1, round(scale * a.shape[1])), max(1, round(scale * a.shape[0]))),
            interpolation=cv2.INTER_AREA,
        )
    uri = base64.b64encode(cv2.imencode(".png", a)[1]).decode("ascii")
    return f'<figure><figcaption>{label}</figcaption><img alt="{label}" src="data:image/png;base64,{uri}"></figure>'


def _card(s, rows, crop, before, cols):
    limits = [s["display_low"], s["display_high"]]
    pics = _image(crop, "Current", limits)
    info = ""
    if before is not None:
        pics = _image(before, s["comparison"], limits) + pics
        info = (
            f" · Median {s['before_median']} → {s['median']} · "
            f"Zero {s['before_zero_fraction']:.2%} → {s['zero_fraction']:.2%}"
        )
    maps = "".join(
        _map(rows, cols, label, key)
        for label, key in [
            ("Median", "median"),
            ("Saturated", "saturated_fraction"),
            ("Zero", "zero_fraction"),
            ("Focus", "focus"),
            ("Banding", "stripe"),
        ]
    )
    return f"""<section id="c{s["channel"]}"><a class="back" href="#summary">Overview ↑</a>
<h3>{escape(s["marker"])} <small>Cycle {s["cycle"]}</small></h3>
<p>Display {limits[0]} – {limits[1]}{info}</p>
<div class="panels">{pics}{maps}</div></section>"""


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f6fb;color:#252437;font:15px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{background:#1e1c38;color:white;padding:32px 0}header b{color:#89efd0;letter-spacing:2px;font-size:12px}
main,header>div{width:min(1180px,94%);margin:auto}h1,h2,h3,figure,p{margin:0}h1{font-size:34px;letter-spacing:-1px}
h2{margin:28px 0 8px}h3{font-size:18px}p{max-width:95ch;margin:7px 0}header p{color:#ded9ff}a{color:#563dae}
nav,.panels{display:flex;flex-wrap:wrap;gap:14px;align-items:flex-start}nav{margin:15px 0}
section,.table,details{background:white;border-radius:13px;border:1px solid #dedeea;margin:13px 0;break-inside:avoid}
section,details{padding:18px}summary{cursor:pointer;font-weight:650}.table{overflow:auto}
table{border-collapse:collapse;width:100%;text-align:right;font-size:13px}td,th{padding:9px;border-bottom:1px solid #eee;white-space:nowrap}
th:first-child,td:first-child,td:last-child,th:last-child{text-align:left}td:last-child{white-space:normal;color:#904318}th{background:#efedf9}
figure{width:134px}.map{display:grid;gap:2px}.map i{height:auto;aspect-ratio:1;max-height:64px;border-radius:2px}
img{display:block;width:100%;max-height:154px;object-fit:contain;background:#151522;border-radius:4px}
small{font-weight:400;color:#69637d}figcaption{font-size:13px;margin-bottom:5px;color:#4f4770;font-weight:600}
.back{float:right;font-size:13px}.panels{margin-top:12px}.explain{flex:1;min-width:190px}h3{overflow-wrap:anywhere}
@media print{body{background:white}nav,.back{display:none}.table{overflow:visible}td,th{font-size:9px;padding:3px}figure{width:11%}}
"""


def _html(result, cards, tissue, overview=""):
    title = "General QC" if overview else "Image QC"
    heading = "Slide quality report" if overview else "Native image review"
    rows = []
    for s in result["channels"]:
        rows.append(f"""<tr><td><a href="#c{s["channel"]}">{escape(s["marker"])}</a></td>
<td>{s["p01"]} – {s["p99"]}</td><td>{s["median"]}</td><td>{s["zero_fraction"]:.2%}</td>
<td>{s["saturated_fraction"]:.2%}</td><td>{_fmt(s["median_focus"])}</td>
<td>{_fmt(s["max_stripe"])}</td><td>{_fmt(s["spatial_spread"])}</td><td>{s["flags"] or "—"}</td></tr>""")
    x, y, w, h = result["preview_xywh"]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mosaic Prep · {title}</title><style>{_STYLE}</style>
<header><div><b>MOSAIC PREP / {title.upper()}</b><h1>{heading}</h1>
<p>{len(rows)} channels · {result["sampled_windows"]} windows · {result["sampled_fraction"]:.2%} of the {result["width"]:,} × {result["height"]:,} canvas · {result["dtype"]}</p></div></header>
<main>{overview}<h2 id="summary">{result["flagged_channels"]} of {len(rows)} channels flagged for review</h2>
<p>Use these screening signals to choose regions for inspection. Sparse expression, biological gradients and uncovered areas can mimic artifacts. No cells or pixels have been removed.</p>
<nav><a download href="channels.csv">Channel metrics</a><a download href="windows.csv">Window coordinates and metrics</a><a download href="summary.json">Run record</a></nav>
<div class="table"><table><thead><tr><th>Channel</th><th>P1 – P99</th><th>Median</th><th>Zero</th><th>Saturated</th><th>Focus</th><th>Banding</th><th>Spread</th><th>Review</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<details><summary>How to interpret these measurements</summary>
<p>Percentiles pool all sampled native pixels. Narrow range means equal P1 and P99. Mostly zero means at least 95% zeros, including uncovered image areas. Clipping flags any window with at least 1% pixels at the storage maximum of {result["maximum"]:,}. Check the actual camera ceiling separately.</p>
<p>Focus divides the standard deviation of a Laplacian after Gaussian smoothing (σ 0.8 px) by the original standard deviation. With at least four textured windows showing ≥5% reference support, a score below half their median flags a window. Banding measures the larger of the RMS differences between successive row or column means divided by image standard deviation. A maximum ≥0.25 triggers review.</p>
<p>Spread measures variation in median intensity within the sampled reference mask. We calculate (P90 − P10) / P50 across at least four windows with ≥5% support and a positive pooled median of window medians. Values ≥1 can reflect uneven illumination or real marker variation. A dash indicates insufficient information.</p></details>
<section><div class="panels">{tissue}<div class="explain"><h3>Estimated tissue support · {result["tissue_fraction"]:.1%}</h3>
<p>The reference is {escape(result["anchor_name"])}. Each sample uses Gaussian smoothing (σ 1.5 px), a shared Otsu threshold of {result["threshold"]} and five pixels of dilation. Reference support is a proxy for textured tissue. Empty or uniformly stained samples can be misleading.</p>
<p>Maps follow the sampling grid, from top left to bottom right. Each tile represents the center of a grid region. Purple increases from zero to the map maximum. Gray indicates an unavailable value. Hover for coordinates and values. Fractions range from 0 to 1.</p></div></div></section>
<h2>Inspect the same region across channels</h2>
<p>Each thumbnail shows the {w} × {h} window with the highest reference support at X {x}, Y {y}. Paired images share display limits. Before background retains illumination correction. Before illumination bypasses shading correction. Images remain registered in both views.</p>
{"".join(cards)}</main></html>"""


def scan(v, destination, *, anchor=None, grid=6, size=256, compare=True, log=print, overview=None):
    """Generate a native-window report. Destination must not already exist."""
    if anchor is None:
        anchor = v.settings.get("anchor", 0)
    for val, lo, hi, name in (
        (anchor, 0, len(v.names) - 1, "anchor"),
        (grid, 1, 12, "grid"),
        (size, 64, 512, "size"),
    ):
        if type(val) is not int or not lo <= val <= hi:
            raise ValueError(f"Choose {name} between {lo} and {hi}.")
    if type(compare) is not bool:
        raise ValueError("Choose whether to compare corrections.")
    dest = Path(destination).expanduser().resolve()
    if dest.exists():
        raise FileExistsError("Choose a new folder for the image QC report.")
    v.verify()
    project = v.folder / "project.json"
    digest = sha(project)
    if json.loads(project.read_text(encoding="utf8")) != v.meta:
        raise ValueError("Project changed. Reopen it before scanning.")
    xs = list(_axis(v.w, grid, size))
    ys = list(_axis(v.h, grid, size))
    boxes = [(x, y, w, h) for y, h in ys for x, w in xs]
    log("image-qc", f"Reference tissue · {v.names[anchor]}")
    level, masks = _support(v, anchor, boxes)
    best = int(np.argmax([m.mean() for m in masks]))
    sampled = sum(m.size for m in masks)
    channels, windows, cards = [], [], []
    for c, name in enumerate(v.names):
        log("image-qc", f"{c + 1}/{len(v.names)} · {name}")
        curr, rows, crop = _measure(v, c, boxes, masks, best, {})
        label, options = _comparison(v, c, compare)
        prev, earlier, before = ({}, [{} for _ in rows], None)
        if options:
            prev, earlier, before = _measure(v, c, boxes, masks, best, options)
        bounds = [
            min(curr["p01"], prev.get("p01", curr["p01"])),
            max(curr["p99"], prev.get("p99", curr["p99"])),
        ]
        if bounds[0] == bounds[1]:
            bounds = [0, int(v.maxval)]
        info = dict(
            channel=c,
            marker=name,
            cycle=v.channels[c][0] + 1,
            **curr,
            flags=_flags(curr, rows),
            comparison=label,
            display_low=bounds[0],
            display_high=bounds[1],
        )
        info.update({"before_" + key: prev.get(key) for key in curr})
        channels.append(info)
        for r, old in zip(rows, earlier, strict=True):
            win = dict(channel=c, marker=name, cycle=info["cycle"], **r)
            win.update(
                {
                    "before_" + k: old.get(k)
                    for k in r
                    if k
                    not in ("window", "x", "y", "width", "height", "tissue_fraction")
                }
            )
            windows.append(win)
        cards.append(_card(info, rows, crop, before, len(xs)))
    result = {
        "schema": "mosaic-prep.image-qc/1",
        "project_sha256": digest,
        "project_version": v.meta.get("version"),
        "background": list(getattr(v, "background", {}).values()),
        "width": v.w,
        "height": v.h,
        "dtype": v.dtype.name,
        "maximum": int(v.maxval),
        "device": v.settings.get("device", "cpu"),
        "grid": grid,
        "size": size,
        "columns": len(xs),
        "rows": len(ys),
        "sampled_windows": len(boxes),
        "pixels_per_channel": sampled,
        "sampled_fraction": sampled / (v.w * v.h),
        "anchor": anchor,
        "anchor_name": v.names[anchor],
        "threshold": level,
        "tissue_fraction": sum(int(m.sum()) for m in masks) / sampled,
        "compare": compare,
        "preview_xywh": list(boxes[best]),
        "flagged_channels": sum(bool(c["flags"]) for c in channels),
        "channels": channels,
    }
    v.verify()
    if sha(project) != digest:
        raise ValueError("Project changed during image QC.")
    dest.mkdir(parents=True, exist_ok=False)
    try:
        _csv(dest / "windows.csv", windows)
        _csv(dest / "channels.csv", channels)
        save(dest / "summary.json", result)
        tissue = _map(
            windows[: len(boxes)], len(xs), "Reference support", "tissue_fraction"
        )
        (dest / "index.html").write_text(_html(result, cards, tissue, overview(result) if overview else ""), encoding="utf8")
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return dict(result, path=str(dest / "index.html"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--anchor", type=int, help="Zero-based global tissue reference index"
    )
    parser.add_argument("--grid", type=int, default=6)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--no-compare", action="store_true")
    parser.add_argument("--device", choices=["cpu", "cuda"])
    args = parser.parse_args()
    result = scan(
        VirtualImage(args.project, device=args.device),
        args.destination,
        anchor=args.anchor,
        grid=args.grid,
        size=args.size,
        compare=not args.no_compare,
    )
    print(json.dumps({k: w for k, w in result.items() if k != "channels"}, indent=2))
