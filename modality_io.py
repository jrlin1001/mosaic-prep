"""Read a moving slide, resample its image and transfer annotations in either direction.

Positions use zero-based native (x,y) pixel centers. The transform itself acts
on thumbnail centers. The original measurements and images are read-only.
"""

import csv
import json
import math
import re
import tempfile
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from xml.etree import ElementTree

import cv2
import numpy as np
import tifffile as tf
import zarr
from PIL import Image

from source import measure, save


def _stamp(path):
    stat = path.stat()
    return {"path": str(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _pixel(tif, index, page):
    # Do not interpret the arbitrary display DPI on ordinary TIFFs as scanner calibration.
    if tif.ome_metadata:
        images = ElementTree.fromstring(tif.ome_metadata).findall(
            "./{*}Image/{*}Pixels"
        )
        if index >= len(images) or tif.series[index].kind != "ome":
            raise ValueError("OME metadata does not describe the selected scene.")
        px = images[index]
        if px.get("PhysicalSizeX") or px.get("PhysicalSizeY"):
            x, y = (measure(px, "PhysicalSize" + axis) for axis in "XY")
            if not (0.001 <= x <= 1000 and abs(x - y) < 0.0001):
                raise ValueError(
                    "Use a slide with square pixels and valid calibration."
                )
            return x
    elif tif.is_svs:
        match = re.search(r"\bMPP\s*=\s*([0-9.]+)", page.description or "")
        if match and 0.001 <= float(match[1]) <= 1000:
            return float(match[1])
    return None


def _scene(series, labels):
    if len(series.pages) != 1:
        return False
    page = series.pages[0]
    if page is None or page.shape != series.shape:
        return False
    p = page.keyframe
    if labels:
        return (
            p.axes == "YX"
            and p.photometric == 1
            and series.dtype.name in ("uint8", "uint16", "uint32", "int32")
        )
    if series.dtype.name not in ("uint8", "uint16"):
        return False
    return (p.axes == "YX" and p.photometric in (0, 1)) or (
        p.axes in ("YXS", "SYX")
        and (p.photometric == 2 or (p.photometric == 6 and p.compression == 7))
        and p.samplesperpixel in (3, 4)
    )


def _white_background(a, premultiplied=False):
    maximum = np.iinfo(a.dtype).max
    rgb = a[:, :, :3].astype(np.float32)
    alpha = a[:, :, 3:]
    if not premultiplied:
        rgb *= alpha.astype(np.float32) / maximum
    rgb += maximum - alpha
    return np.minimum(np.rint(rgb), maximum).astype(a.dtype)


class Slide:
    """Largest unambiguous single-plane scene. TIFF regions are read on demand."""

    def __init__(self, path, *, series=None, _labels=False):
        self.path = Path(path).expanduser().resolve()
        if not self.path.is_file():
            raise ValueError("Choose a local moving slide or label file.")
        self.stamp = _stamp(self.path)
        self._labels = _labels
        self._image = None
        self.pixel = None
        if self.path.suffix.lower() in (".png", ".jpeg", ".jpg") and not _labels:
            if series not in (None, 0):
                raise ValueError("Single-image input has no additional scenes.")
            with Image.open(self.path) as image:
                if (
                    image.format not in ("JPEG", "PNG")
                    or image.width * image.height > 36_000_000
                ):
                    raise ValueError("Use a tiled TIFF for images above 36 megapixels.")
                if (
                    image.getexif().get(274, 1) != 1
                    or getattr(image, "n_frames", 1) != 1
                ):
                    raise ValueError("Use a single top-left oriented frame.")
                if image.mode in ("L", "I;16"):
                    data = np.asarray(image)
                elif image.mode == "RGBA" or "transparency" in image.info:
                    data = _white_background(np.asarray(image.convert("RGBA")))
                else:
                    data = np.asarray(image.convert("RGB"))
            self._image = data
            self.series = 0
            self.h, self.w = data.shape[:2]
            self.dtype = data.dtype
            self.rgb = data.ndim == 3
            self.levels = [(self.h, self.w)]
        else:
            with tf.TiffFile(self.path, _multifile=False) as tif:
                options = {i: s for i, s in enumerate(tif.series) if _scene(s, _labels)}
                if not options:
                    if _labels:
                        raise ValueError("Use a 2D integer label TIFF.")
                    raise ValueError(
                        "Expected a single 8/16-bit grayscale or RGB TIFF plane."
                    )
                if series is None:
                    area = {
                        i: s.pages[0].imagelength * s.pages[0].imagewidth
                        for i, s in options.items()
                    }
                    best = [i for i, a in area.items() if a == max(area.values())]
                    if len(best) != 1:
                        raise ValueError(
                            "Ambiguous largest TIFF scene. Select a single scene."
                        )
                    series = best[0]
                if type(series) is not int or series not in options:
                    raise ValueError("Invalid TIFF scene.")
                s = options[series]
                self.series = series
                self.dtype = np.dtype(s.dtype.name)
                self.rgb = s.pages[0].samplesperpixel > 1
                self.levels = []
                for level in s.levels:
                    if not _scene(level, _labels) or level.dtype != s.dtype:
                        raise ValueError("Inconsistent TIFF pyramid.")
                    page = level.pages[0]
                    if (
                        page.parent is not tif
                        or page.keyframe.tags.valueof(274, default=1) != 1
                        or (page.samplesperpixel > 1) != self.rgb
                    ):
                        raise ValueError(
                            "Use a complete top-left oriented single-file TIFF."
                        )
                    if (
                        not page.is_memmappable
                        and page.chunks
                        and math.prod(page.chunks) * self.dtype.itemsize > 256 << 20
                    ):
                        raise ValueError(
                            "Use a tiled TIFF for large compressed strips."
                        )
                    self.levels.append((page.imagelength, page.imagewidth))
                self.h, self.w = self.levels[0]
                if not _labels:
                    self.pixel = _pixel(tif, series, s.pages[0])
        self.verify()

    def verify(self):
        if _stamp(self.path) != self.stamp:
            raise ValueError("Input image changed. Reopen and register it again.")

    @contextmanager
    def _open(self, level=0):
        self.verify()
        if self._image is not None:
            yield lambda x, y, w, h: self._image[y : y + h, x : x + w].copy()
        else:
            with tf.TiffFile(self.path, _multifile=False) as tif:
                page = tif.series[self.series].levels[level].pages[0]

                def read(x, y, w, h):
                    region = np.s_[y : y + h, x : x + w]
                    if page.axes == "SYX":
                        data = np.moveaxis(array[(slice(None), *region)], 0, -1)
                    else:
                        data = array[region]
                    data = np.array(data, dtype=self.dtype, copy=True, order="C")
                    if self.rgb and data.shape[-1] == 4:
                        data = _white_background(data, page.extrasamples == (1,))
                    if page.photometric == 0:
                        data = np.iinfo(self.dtype).max - data
                    if self._labels and self.dtype.kind == "i" and data.min() < 0:
                        raise ValueError("Expected nonnegative label IDs.")
                    return data

                if page.is_memmappable:
                    array = tf.memmap(
                        self.path, series=self.series, level=level, mode="r"
                    )
                    try:
                        yield read
                    finally:
                        array._mmap.close()
                else:
                    with page.aszarr() as store:
                        array = zarr.open(store, mode="r")
                        yield read
        self.verify()

    def read(self, x, y, w, h):
        _bounds(x, y, w, h, self.w, self.h, 1)
        with self._open() as read:
            return read(x, y, w, h)

    def thumbnail(self, max_side=1500):
        if type(max_side) is not int or not 1 <= max_side <= 4096:
            raise ValueError("Set the thumbnail side to 1–4096 pixels.")
        scale = max(1, max(self.w, self.h) / max_side)
        h, w = [max(1, round(n / scale)) for n in (self.h, self.w)]
        level = max(i for i, (ny, nx) in enumerate(self.levels) if ny >= h and nx >= w)
        ny, nx = self.levels[level]
        out = np.empty((h, w, 3) if self.rgb else (h, w), self.dtype)
        # Partition destination pixels, never assemble the whole level-zero image.
        step = max(1, int(1536 / max(ny / h, nx / w)))
        with self._open(level) as read:
            for y in range(0, h, step):
                y1 = min(h, y + step)
                t, b = round(y * ny / h), round(y1 * ny / h)
                for x in range(0, w, step):
                    x1 = min(w, x + step)
                    l, r = round(x * nx / w), round(x1 * nx / w)
                    region = read(l, t, r - l, b - t)
                    out[y:y1, x:x1] = cv2.resize(
                        region, (x1 - x, y1 - y), interpolation=cv2.INTER_AREA
                    )
        return out


def _bounds(x, y, w, h, m, n, scale):
    if (
        any(type(i) is not int for i in (x, y, w, h, scale))
        or min(x, y) < 0
        or min(w, h, scale) <= 0
        or x + w > m
        or y + h > n
        or math.ceil(w / scale) * math.ceil(h / scale) > 18_000_000
    ):
        raise ValueError(
            "Choose a positive integer crop inside the image, up to 18 MP after scaling."
        )


def _shape(record, key):
    shape = record[key]
    if len(shape) != 2 or any(type(i) is not int or i <= 0 for i in shape):
        raise ValueError("Missing or invalid image geometry.")
    return tuple(shape)


def _spaces(record, inverse):
    return ("fixed", "moving") if inverse else ("moving", "fixed")


def transform_points(record, xy, inverse=False):
    """Map native coordinates through the exact thumbnail transforms in both directions."""
    from multimodal import map_points

    source, target = _spaces(record, inverse)

    def scale(key):
        full = _shape(record, key + "_shape")
        small = _shape(record, key + "_thumb_shape")
        if tuple(record["transform"].get(key + "_shape", small)) != small:
            raise ValueError("Transform does not match thumbnail geometry.")
        return np.asarray(small[::-1]) / full[::-1]

    p = np.asarray(xy, dtype=float)
    if p.ndim < 1 or p.shape[-1] != 2 or not np.isfinite(p).all():
        raise ValueError("Use finite XY coordinates.")
    thumb = (p + 0.5) * scale(source) - 0.5
    mapped = map_points(record["transform"], thumb.reshape(-1, 2), inverse=inverse)
    native = (mapped.reshape(p.shape) + 0.5) / scale(target) - 0.5
    if not np.isfinite(native).all():
        raise ValueError("Invalid mapped coordinates.")
    return native


def _sample(slide, read, src, out):
    """Fetch only intersecting source pixels, splitting extreme magnification ratios."""
    x, y = src[..., 0], src[..., 1]
    l = max(0, math.floor(x.min()))
    r = min(slide.w, math.floor(x.max()) + 2)
    t = max(0, math.floor(y.min()))
    b = min(slide.h, math.floor(y.max()) + 2)
    fill = np.iinfo(slide.dtype).max if slide.rgb else 0
    if r <= l or b <= t:
        out[:] = fill
        return
    if max(r - l, b - t) > 2048:
        axis = int(out.shape[0] < out.shape[1])
        for grid, dest in zip(
            np.array_split(src, 2, axis), np.array_split(out, 2, axis)
        ):
            _sample(slide, read, grid, dest)
        return
    data = read(l, t, r - l, b - t)
    if slide._labels:
        # cv2.remap casts label arrays. Index with integer coordinates to retain all 32 bits.
        u = np.floor(x - l + 0.5).astype(np.int64)
        v = np.floor(y - t + 0.5).astype(np.int64)
        ok = (u >= 0) & (u < r - l) & (v >= 0) & (v < b - t)
        out[:] = 0
        out[ok] = data[v[ok], u[ok]]
    else:
        out[:] = cv2.remap(
            data,
            (src - [l, t]).astype(np.float32),
            None,
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        out[(x < -0.5) | (x >= slide.w - 0.5) | (y < -0.5) | (y >= slide.h - 0.5)] = (
            fill
        )


def _warp(slide, read, record, x, y, w, h, scale=1, inverse=False):
    dy, dx = np.mgrid[0:h:scale, 0:w:scale]
    ycent = y + (dy + np.minimum(h, dy + scale) - 1) / 2
    xcent = x + (dx + np.minimum(w, dx + scale) - 1) / 2
    source = transform_points(record, np.stack((xcent, ycent), axis=-1), not inverse)
    out = np.empty((*dy.shape, 3) if slide.rgb else dy.shape, slide.dtype)
    _sample(slide, read, source, out)
    return out


def warp_region(slide, record, x, y, w, h, scale=1):
    """Bilinear resampling on the fixed slide. Each output sample uses its bin center."""
    if (slide.h, slide.w) != _shape(record, "moving_shape"):
        raise ValueError("Moving image dimensions do not match registration.")
    sy, sx = _shape(record, "fixed_shape")
    _bounds(x, y, w, h, sx, sy, scale)
    height, width = math.ceil(h / scale), math.ceil(w / scale)
    result = np.empty((height, width, 3) if slide.rgb else (height, width), slide.dtype)
    with slide._open() as read:
        for dy in range(0, h, 512 * scale):
            for dx in range(0, w, 512 * scale):
                i, j = dy // scale, dx // scale
                result[i : i + 512, j : j + 512] = _warp(
                    slide,
                    read,
                    record,
                    x + dx,
                    y + dy,
                    min(w - dx, 512 * scale),
                    min(h - dy, 512 * scale),
                    scale,
                )
    return result


def _raster(slide, record, path, inverse, log):
    source, target = _spaces(record, inverse)
    if (slide.h, slide.w) != _shape(record, source + "_shape"):
        raise ValueError(f"Source dimensions do not match the {source} slide.")
    h, w = _shape(record, target + "_shape")
    px = record.get(target + "_pixel")
    metadata = {"axes": "YXS" if slide.rgb else "YX"}
    if px is not None:
        if not 0.001 <= float(px) <= 1000:
            raise ValueError("Missing or invalid output calibration.")
        metadata.update(PhysicalSizeX=float(px), PhysicalSizeY=float(px))
    output_type = np.dtype("uint32") if slide._labels else slide.dtype

    def tiles(read):
        for y in range(0, h, 512):
            log("transfer", f"{path.name} · row {y + 1:,}/{h:,}")
            for x in range(0, w, 512):
                yield _warp(
                    slide,
                    read,
                    record,
                    x,
                    y,
                    min(w - x, 512),
                    min(h - y, 512),
                    inverse=inverse,
                ).astype(output_type, copy=False)

    with slide._open() as read:
        tf.imwrite(
            path,
            tiles(read),
            ome=True,
            bigtiff=True,
            shape=(h, w, 3) if slide.rgb else (h, w),
            dtype=output_type,
            tile=(512, 512),
            photometric="rgb" if slide.rgb else "minisblack",
            compression="deflate",
            compressionargs={"level": 1},
            maxworkers=2,
            metadata=metadata,
        )


def export_image(slide, record, path, log=print):
    """Write an aligned, tiled BigTIFF only on request. Never modify an existing file."""
    target = Path(path).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / target.name
        _raster(slide, record, staged, False, log)
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        staged.rename(target)
    return target


def _points_csv(src, dest, record, inverse):
    h, w = _shape(record, _spaces(record, inverse)[1] + "_shape")
    count = outside = 0
    with (
        src.open(encoding="utf-8-sig", newline="") as inp,
        dest.open("w", encoding="utf8", newline="") as out,
    ):
        reader = csv.reader(inp, strict=True)
        writer = csv.writer(out)
        header = next(reader, [])
        fields = [key.strip().casefold() for key in header]
        pair = next(
            (
                (a, b)
                for a, b in (("x_centroid", "y_centroid"), ("x", "y"))
                if a in fields and b in fields
            ),
            None,
        )
        if not pair or any(fields.count(key) > 1 for key in pair):
            raise ValueError(
                "Supply a cell CSV with X_centroid and Y_centroid or x and y."
            )
        a, b = [fields.index(k) for k in pair]
        writer.writerow(header)
        while rows := list(islice(reader, 8192)):
            if any(len(r) != len(header) for r in rows):
                raise ValueError("Incorrect column count in cell CSV.")
            xy = transform_points(record, [[r[a], r[b]] for r in rows], inverse)
            for row, (x, y) in zip(rows, xy, strict=True):
                row[a], row[b] = float(x), float(y)
                if not (-0.5 <= x < w - 0.5 and -0.5 <= y < h - 0.5):
                    outside += 1
            writer.writerows(rows)
            count += len(rows)
    return {"points": count, "points_outside": outside}


def _geojson(src, dest, record, inverse):
    root = json.loads(src.read_text(encoding="utf-8-sig"))
    source, target = _spaces(record, inverse)
    sy, sx = _shape(record, source + "_shape")
    ty, tx = _shape(record, source + "_thumb_shape")
    h, w = _shape(record, target + "_shape")
    counts = {"geometries": 0, "vertices": 0, "vertices_outside": 0}
    nonlinear = record["transform"].get("displacement") is not None

    def positions(items, *, line=False):
        pos = np.asarray(items, dtype=float)
        if (
            pos.ndim != 2
            or pos.shape[1] not in (2, 3)
            or not len(pos)
            or not np.isfinite(pos).all()
        ):
            raise ValueError("Expected finite pixel positions in GeoJSON.")
        if nonlinear and line:
            # Straight ROI edges can curve after a deformable transformation.
            # Subdivide them in source space, retaining closed polygon rings.
            lengths = np.linalg.norm(
                np.diff(pos[:, :2], axis=0) * [tx / sx, ty / sy], axis=1
            )
            n = np.maximum(np.ceil(lengths / 4), 1)
            if n.sum() + counts["vertices"] > 2_000_000:
                raise ValueError("Check ROI coordinates or simplify the geometry.")
            n = n.astype(int)
            starts = np.cumsum(n) - n
            t = (np.arange(n.sum()) - np.repeat(starts, n)) / np.repeat(n, n)
            parts = np.repeat(pos[:-1], n, axis=0) + t[:, None] * np.repeat(
                np.diff(pos, axis=0), n, axis=0
            )
            pos = np.vstack([parts, pos[-1:]])
        pos[:, :2] = transform_points(record, pos[:, :2], inverse)
        counts["vertices"] += len(pos)
        counts["vertices_outside"] += int(
            np.any(
                (pos[:, :2] < -0.5) | (pos[:, :2] >= [w - 0.5, h - 0.5]), axis=1
            ).sum()
        )
        return pos.tolist()

    def visit(obj):
        if not isinstance(obj, dict) or "crs" in obj:
            raise ValueError("Use pixel-space GeoJSON without a geographic CRS.")
        obj.pop("bbox", None)
        kind = obj.get("type")
        if kind == "Feature":
            visit(obj.get("geometry"))
        elif kind in ("FeatureCollection", "GeometryCollection"):
            key = "features" if kind == "FeatureCollection" else "geometries"
            if not isinstance(obj.get(key), list):
                raise ValueError("Invalid GeoJSON collection.")
            for child in obj[key]:
                visit(child)
        else:
            if record.get("section") == "serial" and kind not in (
                "Polygon",
                "MultiPolygon",
            ):
                raise ValueError("Use only region polygons for serial sections.")
            data = obj.get("coordinates")
            if kind == "Point":
                data = positions([data])[0]
            elif kind in ("LineString", "MultiPoint"):
                data = positions(data, line=kind == "LineString")
            elif kind in ("Polygon", "MultiLineString"):
                data = [positions(line, line=True) for line in data]
            elif kind == "MultiPolygon":
                data = [
                    [positions(ring, line=True) for ring in polygon] for polygon in data
                ]
            else:
                raise ValueError("Unsupported pixel-space GeoJSON geometry.")
            obj["coordinates"] = data
            counts["geometries"] += 1

    visit(root)
    save(dest, root)
    return counts


def export_bundle(
    record, destination, *, points=None, rois=None, mask=None, inverse=False, log=print
):
    """Transfer XY positions, GeoJSON geometry and integer IDs to a fresh folder.

    Keep nonspatial properties and off-canvas coordinates. Scalar measurements
    (including area and shape) describe the original slide, not warped objects.
    """
    if type(inverse) is not bool or not any((points, rois, mask)):
        raise ValueError("Select at least one input and a transfer direction.")
    destination = Path(destination).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    source, target = _spaces(record, inverse)
    files = []
    counts = {}
    stamps = {}
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "export"
        staged.mkdir()
        for name, value in [
            ("points.csv", points),
            ("rois.geojson", rois),
            ("labels.tif", mask),
        ]:
            if not value:
                continue
            src = Path(value).expanduser().resolve(strict=True)
            if not src.is_file():
                raise ValueError("Choose an input file.")
            stamps[name] = _stamp(src)
            log("transfer", f"Mapping {name} to {target} pixels")
            dest = staged / name
            if name == "points.csv":
                counts.update(_points_csv(src, dest, record, inverse))
            elif name == "rois.geojson":
                counts.update(_geojson(src, dest, record, inverse))
            else:
                slide = Slide(src, _labels=True)
                _raster(slide, record, dest, inverse, log)
            files.append(name)
        if any(_stamp(Path(item["path"])) != item for item in stamps.values()):
            raise ValueError("Inputs changed during transfer.")
        save(
            staged / "manifest.json",
            {
                "source": source,
                "target": target,
                "files": files,
                "counts": counts,
                "inputs": stamps,
                "registration": record,
                "notes": [
                    "Original cell measurements and nonspatial features retained.",
                    "Positions outside the destination are retained in vector files.",
                    "Label masks are nearest-neighbor samples. Small or cropped labels can disappear.",
                ],
            },
        )
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        staged.rename(destination)
    return {"path": str(destination), "files": files, "counts": counts}
