import csv
import json
import math
import os
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import tifffile as tf


def save(path, data):
    path = Path(path)
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")
    os.replace(tmp, path)


def measure(item, name):
    unit = item.get(name + "Unit", "µm")
    factor = {
        "µm": 1,
        "μm": 1,
        "um": 1,
        "nm": 0.001,
        "mm": 1000,
        "reference frame": 1,
    }.get(unit)
    if not factor or not item.get(name):
        raise ValueError("Missing or unsupported OME coordinate " + name)
    return float(item.get(name)) * factor


def describe(path, stitched=False):
    with tf.TiffFile(path) as f:
        series = f.series
        if stitched and (
            not f.is_ome or len(series) != 1 or series[0].axes not in ("CYX", "YX")
        ):
            raise ValueError("Choose a single-series, 2D YX or CYX OME-TIFF.")
        s = series[0]
        if s.axes not in ("CYX", "YX", "QYX", "IYX") or s.dtype.name not in (
            "uint16",
            "uint8",
        ):
            raise ValueError(
                f"{path.name} has {s.axes} {s.dtype}. Use unsigned 8/16-bit YX or CYX planes."
            )
        if not stitched and math.prod(s.shape[-2:]) > 18_000_000:
            raise ValueError(
                "Source field exceeds 18 MP. Use smaller acquisition tiles."
            )
        n = 1 if len(s.shape) == 2 else s.shape[0]
        if any(
            q.axes != s.axes
            or q.shape != s.shape
            or q.dtype != s.dtype
            or len(q.pages) != n
            for q in series
        ):
            raise ValueError(
                "All fields must have matching single-plane channels and dimensions."
            )
        names = []
        pixel = None
        coords = []
        pages = []
        for q in series:
            if any(p is None or p.parent is not f for p in q.pages):
                raise ValueError("Missing plane or external TIFF reference.")
            pages.append([int(p.index) for p in q.pages])
        if f.ome_metadata:
            ps = ET.fromstring(f.ome_metadata).findall("./{*}Image/{*}Pixels")
            if len(ps) != len(series):
                raise ValueError("OME series count mismatch.")
            for i, px in enumerate(ps):
                if px.get("PhysicalSizeX"):
                    pp = measure(px, "PhysicalSizeX")
                    if abs(pp - measure(px, "PhysicalSizeY")) > 0.0001 or (
                        pixel and abs(pixel - pp) > 0.0001
                    ):
                        raise ValueError("Inconsistent pixel size.")
                    pixel = pp
                if not i:
                    names = [
                        c.get("Name") or f"Ch{k + 1}"
                        for k, c in enumerate(px.findall("{*}Channel"))
                    ]
                if len(series) > 1:
                    a = px.find("{*}Plane")
                    if a is None:
                        raise ValueError(
                            "Multi-field input needs OME Plane stage coordinates."
                        )
                    coords.append([-measure(a, "PositionY"), measure(a, "PositionX")])
        if len(series) > 1 and len(set(map(tuple, coords))) != len(series):
            raise ValueError("Expected distinct OME stage positions.")
        if len(names) != n:
            names = [f"Ch{i + 1}" for i in range(n)]
        return dict(
            size=list(s.shape[-2:]),
            dtype=s.dtype.name,
            names=names,
            pixel=pixel,
            stage=coords,
            pages=pages,
            files=[str(path)] * len(series),
        )


def discover(path):
    p = Path(path).expanduser().resolve()
    if not str(path).strip() or not p.exists():
        raise ValueError("Choose an existing TIFF or folder.")
    if p.is_file():
        if p.parent.name == "raw" and (p.parent.parent / "markers.csv").exists():
            matches = [g for g in discover(p.parent.parent) if Path(g["files"][0]) == p]
            if len(matches) != 1:
                raise ValueError("Unknown raw cycle file.")
            return matches
        g = describe(p)
        base = p.parent.parent if p.parent.name == "raw" else p.parent
        stem = re.sub(r"(\.ome)?\.tiff?$", "", p.name, flags=re.I)
        for k in ("ffp", "dfp"):
            f = base / "illumination" / f"{stem}-{k}.tif"
            if f.exists():
                g[k] = str(f)
        return [g]
    if p.name == "raw" and (p.parent / "markers.csv").exists():
        p = p.parent
    groups = []

    def tiffs(d):
        return sorted(
            [
                f
                for f in d.iterdir()
                if f.is_file() and f.suffix.lower() in (".tif", ".tiff")
            ],
            key=lambda f: re.sub(r"\d+", lambda m: m[0].zfill(10), f.name),
        )

    if (p / "raw").is_dir():
        if list((p / "raw").glob("*.part")):
            raise ValueError("Unfinished downloads in raw/.")
        for f in tiffs(p / "raw"):
            g = describe(f)
            if len(g["files"]) < 2:
                raise ValueError("Expected multiple OME fields in each raw cycle.")
            stem = re.sub(r"(\.ome)?\.tiff?$", "", f.name, flags=re.I)
            for k in ["ffp", "dfp"]:
                prof = p / "illumination" / f"{stem}-{k}.tif"
                if prof.exists():
                    g[k] = str(prof)
            groups.append(g)
    else:
        dirs = [
            d
            for d in p.iterdir()
            if d.is_dir() and re.fullmatch(r"cycle[_-]?\d+", d.name, re.I)
        ]
        for d in sorted(dirs, key=lambda d: int(re.search("[0-9]+", d.name)[0])) or [p]:
            tiles = {}
            for f in tiffs(d):
                m = re.search(r"r(\d+)[_\- ]*c(\d+)(?!\d)", f.name, re.I)
                if not m:
                    raise ValueError(
                        "Use r03_c02 tile names, a raw/ folder or select an OME file."
                    )
                rc = tuple(map(int, m.groups()))
                if rc in tiles:
                    raise ValueError(f"Duplicate position {rc}")
                tiles[rc] = f
            if len(tiles) < 2:
                raise ValueError("Expected two or more tiles.")
            descs = [describe(tiles[r]) for r in sorted(tiles)]
            g = descs[0].copy()
            if any(
                len(h["files"]) != 1
                or any(h[k] != g[k] for k in ["size", "names", "pixel", "dtype"])
                for h in descs
            ):
                raise ValueError("Inconsistent grid tile headers.")
            g.update(
                rc=sorted(tiles),
                files=[h["files"][0] for h in descs],
                pages=[h["pages"][0] for h in descs],
            )
            groups.append(g)
    if not groups:
        raise ValueError("No cycle files found.")
    if any(
        g["size"] != groups[0]["size"]
        or g["dtype"] != groups[0]["dtype"]
        or g["pixel"] != groups[0]["pixel"]
        for g in groups
    ):
        raise ValueError(
            "Tile size, bit depth and calibration must match across cycles."
        )
    if (p / "markers.csv").is_file():
        with (p / "markers.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != sum(len(g["names"]) for g in groups):
            raise ValueError(
                "markers.csv needs one row per channel in acquisition order."
            )
        start = 0
        for g in groups:
            end = start + len(g["names"])
            g["names"] = [r["marker_name"].strip() for r in rows[start:end]]
            start = end
    return groups


def labels(groups):
    seen = set()
    names = []
    for j, g in enumerate(groups):
        for name in g["names"]:
            n = name
            while n in seen:
                n += f"_{j + 1}"
            seen.add(n)
            names.append(n)
    return names


def stamp(groups):
    paths = set()
    for g in groups:
        paths.update(g["files"])
        paths.update(g[k] for k in ["ffp", "dfp"] if k in g)
    return {
        str(k): [Path(k).stat().st_size, Path(k).stat().st_mtime_ns]
        for k in sorted(paths)
    }
