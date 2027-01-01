"""Read prestitched Orion fluorescence images and register later stitched cycles.

Original TIFFs are immutable. All coordinates describe the full-resolution
reference canvas with the translation added to the incoming image's Y and X.
"""

import csv
import itertools
import math
import re
import shutil
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
import tifffile as tf
import zarr

from source import labels, measure, save, stamp


def _pixel(px):
    if px is None or not (px.get("PhysicalSizeX") or px.get("PhysicalSizeY")):
        return None
    x, y = (measure(px, "PhysicalSize" + k) for k in "XY")
    if not 0.001 <= x <= 1000 or not 0.001 <= y <= 1000 or abs(x - y) > 0.0001:
        raise ValueError("Use square pixels with valid X/Y calibration in µm.")
    return x


def _file(path, series):
    """Choose the unique largest fluorescence scene or require explicit choice."""
    with tf.TiffFile(path, _multifile=False) as f:
        options = []
        for i, s in enumerate(f.series):
            if s.axes not in ("CYX", "YX") or s.dtype.name not in ("uint8", "uint16"):
                continue
            channels = s.shape[0] if s.axes == "CYX" else 1
            if len(s.pages) != channels:
                continue
            options.append(
                {
                    "index": i,
                    "name": s.name or f"Series {i}",
                    "size": list(s.shape[-2:]),
                    "channels": channels,
                }
            )
        if not options:
            raise ValueError(
                "Use an unsigned 8/16-bit 2D YX or CYX fluorescence TIFF. RGB, Z and T stacks are unsupported."
            )
        if series is None:
            largest = max(math.prod(x["size"]) for x in options)
            best = [x for x in options if math.prod(x["size"]) == largest]
            if len(best) != 1:
                raise ValueError(
                    "Several scenes share the largest dimensions. Specify a zero-based series index or use New assembly for raw fields."
                )
            series = best[0]["index"]
        if type(series) is not int or series not in [s["index"] for s in options]:
            raise ValueError(
                "Invalid series. Choose one of "
                + ", ".join(str(s["index"]) for s in options)
                + "."
            )
        s = f.series[series]
        if any(
            p is None or p.parent is not f or p.keyframe.samplesperpixel != 1
            for p in s.pages
        ):
            raise ValueError(
                "Each channel must have a complete grayscale plane in this file."
            )
        if any(p.keyframe.tags.valueof(274, default=1) != 1 for p in s.pages):
            raise ValueError("Export a top-left oriented TIFF before import.")
        n = len(s.pages)
        px = None
        if f.ome_metadata:
            root = ET.fromstring(f.ome_metadata)
            images = root.findall("./{*}Image/{*}Pixels")
            # Fail closed if an invalid OME series was skipped by tifffile.
            if s.kind != "ome" or series >= len(images):
                raise ValueError("Missing OME series or incomplete OME-TIFF metadata.")
            px = images[series]
            if [int(px.get("Size" + k, "0")) for k in "CYXZT"] != [
                n,
                *s.shape[-2:],
                1,
                1,
            ]:
                raise ValueError(
                    "OME dimensions do not match this fluorescence series."
                )
        if n > 1 and px is None:
            raise ValueError("Use a CYX OME-TIFF or one grayscale TIFF per channel.")
        meta = [] if px is None else px.findall("{*}Channel")
        if px is not None and len(meta) != n:
            raise ValueError("OME channel count differs from the image.")
        stem = re.sub(r"(\.ome)?\.tiff?$", "", path.name, flags=re.IGNORECASE)
        names = []
        for c in range(n):
            label = (
                (meta[c].get("Name") or meta[c].get("Fluor") or "").strip()
                if meta
                else ""
            )
            names.append(label or (stem if n == 1 else f"Ch{c + 1}"))
        return {
            "size": list(s.shape[-2:]),
            "dtype": s.dtype.name,
            "names": names,
            "pixel": _pixel(px),
            "stage": [],
            "files": [str(path)],
            "pages": [[int(p.index) for p in s.pages]],
            "series": series,
            "series_options": options,
            "levels": [list(z.shape[-2:]) for z in s.levels],
        }


def _short(name):
    # Keep the original OME string separately, allowing manual review and override.
    name = re.sub(r"^\d+[ _-]+", "", name)
    name = re.sub(r"[_ ]ArgoFluor[ -]?\d+[A-Za-z]*$", "", name, flags=re.IGNORECASE)
    return re.sub(r"^Nucleus[_ ](?=Hoechst|DAPI)", "", name, flags=re.IGNORECASE)


def _identity(path):
    stat = Path(path).stat()
    return (stat.st_dev, stat.st_ino) if stat.st_ino else str(Path(path).resolve())


def inspect_base(path, series=None):
    """Read one OME stack or one explicitly ordered set of single-channel files."""
    if isinstance(path, (tuple, list)):
        paths = [Path(p).expanduser().resolve() for p in path]
        folder = None
    else:
        if not str(path).strip():
            raise ValueError("Choose a stitched TIFF or a channel folder.")
        p = Path(path).expanduser().resolve()
        if p.is_file():
            paths = [p]
            folder = None
        elif p.is_dir():
            folder = p
            paths = sorted(
                [
                    q
                    for q in p.iterdir()
                    if q.is_file()
                    and not q.name.startswith(".")
                    and q.suffix.lower() in (".tif", ".tiff")
                ],
                key=lambda q: (
                    re.sub(r"\d+", lambda m: m[0].zfill(12), q.name.lower()),
                    q.name,
                ),
            )
        else:
            raise ValueError("Choose an existing stitched TIFF or channel folder.")
    if not paths or any(not p.is_file() for p in paths):
        raise ValueError("Select existing images or a folder of channel TIFFs.")
    if len(set(map(_identity, paths))) != len(paths):
        raise ValueError("Do not include the same image more than once.")
    items = [_file(p, series) for p in paths]
    g = items[0].copy()
    if len(paths) > 1:
        if any(len(item["names"]) != 1 for item in items):
            raise ValueError(
                "Provide one grayscale TIFF per channel. Add multichannel cycles one at a time."
            )
        if any(
            item["size"] != g["size"]
            or item["dtype"] != g["dtype"]
            or item["series"] != g["series"]
            for item in items
        ):
            raise ValueError(
                "Provide matching channel dimensions, bit depth and series indices."
            )
        if any(
            bool(item["pixel"]) != bool(g["pixel"])
            or (g["pixel"] and abs(item["pixel"] - g["pixel"]) > 0.0001)
            for item in items
        ):
            raise ValueError("Use consistent pixel size metadata across channel files.")
        g.update(
            names=[i["names"][0] for i in items],
            files=[str(p) for p in paths],
            pages=[i["pages"][0] for i in items],
            series_options=[],
        )
    g.update(kind="stitched", correction="none", original_names=list(g["names"]))
    if folder and (folder / "markers.csv").is_file():
        with (folder / "markers.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != len(g["names"]) or any(
            not (r.get("marker_name") or "").strip() for r in rows
        ):
            raise ValueError(
                "markers.csv requires one nonempty marker_name per channel in file order."
            )
        if "filename" in rows[0] and [r["filename"] for r in rows] != [
            p.name for p in paths
        ]:
            raise ValueError("markers.csv filenames must match the natural TIFF order.")
        g["names"] = [r["marker_name"].strip() for r in rows]
    g["anchor"] = next(
        (
            i
            for i, n in enumerate(g["names"])
            if re.search(
                r"Hoechst|DAPI|(?:^|[^a-z])DNA(?:[^a-z]|$)|Nucle(us|i)",
                n,
                re.IGNORECASE,
            )
        ),
        0,
    )
    g["marker_names"] = labels([{"names": [_short(n) or n for n in g["names"]]}])
    return g


def _address(g, c):
    # A v0.5 project is also readable without a new import.
    return (
        (g["files"][0], g["pages"][0][c])
        if len(g["files"]) == 1
        else (g["files"][c], g["pages"][c][0])
    )


def _pixels(g, c, x, y, w, h):
    """Open an independent TIFF page store per block for safe threaded reads."""
    filename, page = _address(g, c)
    with tf.TiffFile(filename, _multifile=False) as f, f.pages[page].aszarr() as store:
        return zarr.open(store, mode="r")[y : y + h, x : x + w]


def region(g, c, x, y, w, h, origin_yx=(0, 0)):
    """Native uints at integer shifts, bilinear for fractional shifts, zero outside."""
    dy, dx = origin_yx
    if (
        dx == dy == 0
        and x >= 0
        and y >= 0
        and x + w <= g["size"][1]
        and y + h <= g["size"][0]
    ):
        return _pixels(g, c, x, y, w, h)
    x0, y0 = math.floor(x - dx), math.floor(y - dy)
    fx, fy = x - dx - x0, y - dy - y0
    left, top = max(0, x0), max(0, y0)
    right = min(g["size"][1], x0 + w + int(bool(fx)))
    bottom = min(g["size"][0], y0 + h + int(bool(fy)))
    a = np.zeros((h + int(bool(fy)), w + int(bool(fx))), dtype=g["dtype"])
    if right <= left or bottom <= top:
        return a[:h, :w]
    a[top - y0 : bottom - y0, left - x0 : right - x0] = _pixels(
        g, c, left, top, right - left, bottom - top
    )
    if not fx and not fy:
        return a
    a = a.astype(np.float32)
    if fx:
        a = (1 - fx) * a[:, :-1] + fx * a[:, 1:]
    if fy:
        a = (1 - fy) * a[:-1] + fy * a[1:]
    return np.rint(a).astype(g["dtype"])


def _overview(g, c, step, reader):
    """Use a native image pyramid where possible. Otherwise stream the anchor only."""
    h, w = g["size"]
    ny, nx = math.ceil(h / step), math.ceil(w / step)
    if step > 1 and g.get("kind") == "stitched":
        path, _ = _address(g, c)
        with tf.TiffFile(path, _multifile=False) as f:
            for level in f.series[g.get("series", 0)].levels[1:]:
                ly, lx = level.shape[-2:]
                if ly in (ny, h // step) and lx in (nx, w // step):
                    page = level.pages[c if len(g["files"]) == 1 else 0]
                    if page is not None and page.shape == (ly, lx):
                        return np.pad(
                            page.asarray(maxworkers=2),
                            ((0, ny - ly), (0, nx - lx)),
                            mode="edge",
                        )
    out = np.empty((ny, nx), dtype=g["dtype"])
    for y in range(0, h, 2048):
        for x in range(0, w, 2048):
            block = reader(x, y, min(2048, w - x), min(2048, h - y))
            if step > 1:
                a = np.pad(
                    block,
                    ((0, -block.shape[0] % step), (0, -block.shape[1] % step)),
                    mode="edge",
                )
                block = cv2.resize(
                    a,
                    (a.shape[1] // step, a.shape[0] // step),
                    interpolation=cv2.INTER_AREA,
                )
            iy, ix = y // step, x // step
            out[iy : iy + block.shape[0], ix : ix + block.shape[1]] = block
    return out


def _coarse(v, g, device, reference_channel=None):
    from accelerate import translation
    from register_base import highpass

    step = 1
    h, w = np.maximum([v.h, v.w], g["size"])
    while math.ceil(h / step) * math.ceil(w / step) > 2_000_000:
        step *= 2
    if step > 2048 or min(h, w) // step < 8:
        raise ValueError(
            "Image dimensions unsuitable for automatic matching. Supply a measured offset."
        )
    anchor = v.settings["anchor"] if reference_channel is None else reference_channel
    j, c = v.channels[anchor]
    ref = (
        v.groups[j]
        if j == 0
        and v.groups[j].get("kind") == "stitched"
        and anchor not in v.background
        else {"size": [v.h, v.w], "dtype": v.dtype.name}
    )
    a = _overview(ref, c, step, lambda *r: v.read(anchor, *r))
    b = _overview(g, g["anchor"], step, lambda *r: region(g, g["anchor"], *r))

    def padded(a):
        return np.pad(
            highpass(a),
            ((0, math.ceil(h / step) - len(a)), (0, math.ceil(w / step) - a.shape[1])),
        )

    shift, score = translation(padded(a), padded(b), device)
    if not score > 0:
        raise ValueError("No signal to align. Check both common marker channels.")
    # Favor tissue inside each sampled region so blank space around small
    # specimens is less likely to dominate registration.
    width = max(1, 256 // step)
    texture = cv2.blur(np.abs(highpass(a)), (width, width))
    return np.rint(shift * step), texture, step


def _patches(v, g, offset, texture=None, step=1):
    """Sample a native patch in each of at most nine disjoint regions."""
    top, left = np.maximum(0, np.ceil(offset)).astype(int)
    bottom, right = np.minimum([v.h, v.w], np.floor(offset + g["size"])).astype(int)
    h, w = min(512, bottom - top), min(512, right - left)
    if min(h, w) < 1:
        raise ValueError("Offset leaves no overlap with the reference.")

    def ranges(start, stop, width):
        edges = np.linspace(start, stop, 1 + min(3, (stop - start) // width), dtype=int)
        return list(itertools.pairwise(edges))

    for t, b in ranges(top, bottom, h):
        for l, r in ranges(left, right, w):
            cy, cx = (t + b) // 2, (l + r) // 2
            if texture is not None:
                view = texture[t // step : b // step, l // step : r // step]
                if view.size:
                    iy, ix = np.unravel_index(view.argmax(), view.shape)
                    cy, cx = (t // step + iy) * step, (l // step + ix) * step
            x = max(l, min(cx - w // 2, r - w))
            y = max(t, min(cy - h // 2, b - h))
            yield int(x), int(y), int(w), int(h)


def _register(v, g, offset_yx, device, log, reference_channel=None, origin_yx=None):
    from accelerate import translation
    from register_base import highpass

    manual = offset_yx is not None
    anchor = v.settings["anchor"] if reference_channel is None else reference_channel
    seed = None
    c = g["anchor"]
    name = g["names"][c]
    log("align", f"{name} · checking stitched cycle")
    corrections = []
    if manual:
        offset = np.asarray(offset_yx, dtype=float)
        if (
            offset.shape != (2,)
            or not np.isfinite(offset).all()
            or np.any(offset >= [v.h, v.w])
            or np.any(offset <= -np.array(g["size"]))
        ):
            raise ValueError(
                "Supply an overlapping, finite Y X offset in reference pixels."
            )
        texture, step = None, 1
    elif origin_yx is not None:
        from registration_qc import estimate_origin

        seed = estimate_origin(v, origin_yx, g["size"])
        offset, texture, step = seed, None, 1
    else:
        offset, texture, step = _coarse(v, g, device, anchor)

    def pairs():
        for rect in _patches(v, g, offset, texture, step):
            a = highpass(v.read(anchor, *rect))
            b = highpass(region(g, c, *rect, origin_yx=offset))
            if a.std() >= 0.01 and b.std() >= 0.01:
                yield rect, a, b

    if not manual:
        for _, a, b in pairs():
            delta, peak = translation(a, b, device)
            if peak >= 0.20:
                corrections.append(delta)
        if corrections:
            offset = np.round(offset + np.median(corrections, axis=0), 1)
    scores = []
    for rect, a, b in pairs():
        # Check signed correlation at the final offset. A high FFT magnitude
        # at another position or an inverted marker is not a direct match.
        score = float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0])
        scores.append({"xywh": list(rect), "ncc": score})
    ncc = float(np.median([p["ncc"] for p in scores])) if scores else 0.0
    if not manual and (not corrections or ncc < 0.20):
        raise ValueError(
            "Weak stitched match. Check the common marker, orientation, coverage and calibration."
        )
    log(
        "align",
        f"{name} · shift Y {offset[0]:.2f}, X {offset[1]:.2f} px · median correlation {ncc:.3f}",
    )
    return {
        "positions_yx": [offset.tolist()],
        "anchor": c,
        "device": device,
        "ncc": [ncc],
        "estimated": [],
        "method": "stitched-translation",
        "manual": manual,
        "reference_channel": anchor,
        "origin_yx": seed.tolist() if seed is not None else None,
        "windows": scores,
    }


def extend(
    v,
    src,
    folder,
    names,
    log,
    moving_anchor=None,
    series=None,
    offset_yx=None,
    device=None,
    reference_channel=None,
    origin_yx=None,
):
    """Add one prestitched cycle. The caller publishes the completed revision."""
    from accelerate import require_device
    from stitched import check_names

    start = time.perf_counter()
    v.verify()
    device = require_device(
        v.settings.get("device", "cpu") if device is None else device
    )
    g = inspect_base(src, series)
    if set(map(_identity, g["files"])) & {
        _identity(p) for group in v.groups for p in group["files"]
    }:
        raise ValueError("Cycle already included.")
    if (
        g["dtype"] != v.dtype.name
        or g["pixel"]
        and abs(g["pixel"] - v.settings["pixel"]) > 0.0001
    ):
        raise ValueError("Match reference bit depth and pixel size.")
    if moving_anchor is None:
        moving_anchor = g["anchor"]
    if type(moving_anchor) is not int or not 0 <= moving_anchor < len(g["names"]):
        raise ValueError("Invalid alignment channel in incoming stitched cycle.")
    if names is None:
        # A raw parent may have manually renamed channels in its settings.
        used = set(v.names)
        names = []
        for marker in labels([g]):
            name = marker
            suffix = 2
            while name in used:
                name = f"{marker}_{suffix}"
                suffix += 1
            names.append(name)
            used.add(name)
    check_names(v.names + names, len(v.names) + len(g["names"]))
    g.update(names=names, anchor=moving_anchor)
    groups = v.groups + [g]
    files = stamp(groups)
    warnings = list(v.meta["warnings"])

    def warning(message):
        warnings.append(message)
        log("warning", message)

    if not g["pixel"]:
        warning(
            f"{names[0]} · assuming the reference pixel size. Confirm the incoming calibration."
        )
    if offset_yx is not None:
        warning(
            f"{names[0]} · manual stitched offset. Inspect alignment before analysis."
        )
    audit = _register(v, g, offset_yx, device, log, reference_channel, origin_yx)
    folder.mkdir(parents=True)
    for source in v.folder.glob("flat_*.tif"):
        shutil.copy2(source, folder / source.name)
    if files != stamp(groups):
        raise ValueError("Source changed during append.")
    v.verify()
    meta = dict(
        v.meta,
        version="1.6.0.dev0",
        settings=dict(v.settings, names=v.names + names, device=device),
        groups=groups,
        alignment=v.meta["alignment"] + [audit],
        warnings=warnings,
        sources=files,
        seconds=round(time.perf_counter() - start, 3),
        previous_channels=len(v.names),
        appended_to=str(v.folder.resolve()),
        fitted_profiles={
            p.name: [p.stat().st_size, p.stat().st_mtime_ns]
            for p in folder.glob("flat_*.tif")
        },
    )
    save(folder / "project.json", meta)
