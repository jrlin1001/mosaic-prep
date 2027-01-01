"""Read-only import suggestions. The selected workflow still validates its inputs."""

import json
import re
from pathlib import Path

import tifffile as tf

from project import overview

_TIFF = (".tiff", ".tif")
_TILE = re.compile(r"r\d+[_\- ]*c\d+(?!\d)", re.IGNORECASE)


def _json(path):
    with path.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if isinstance(data, dict):
        if path.name == "project.json" and all(
            name in data for name in ("groups", "settings", "shape", "alignment")
        ):
            return {
                "kind": "project",
                "path": str(path.parent),
                "size": data["shape"],
                "cycles": len(data["groups"]),
                "channels": len(data["settings"]["names"]),
                "pixel": data["settings"]["pixel"],
            }
        slides = data.get("slides")
        if isinstance(slides, list) and slides:
            if "manifest_sha256" in data or "output" in data:
                if path.name != "batch.json":
                    raise ValueError("Select the output folder of the saved batch.")
                from batch import status

                saved = status(path.parent)
                return {
                    "kind": "resume",
                    "path": str(path.parent),
                    "slides": len(saved["slides"]),
                    "status": saved["status"],
                }
            if all(isinstance(s, dict) and "path" in s and "id" in s for s in slides):
                return {"kind": "batch", "path": str(path), "slides": len(slides)}
    raise ValueError("Choose a Mosaic Prep project.json or a batch manifest.")


def _raw(path):
    item = overview(path)
    return {
        "kind": "raw",
        "path": str(path),
        "size": item["size"],
        "pixel": item["pixel"],
        "channels": len(item["names"]),
        "cycles": len(item["fields"]),
        "fields": sum(item["fields"]),
        "grid": item["grid"],
        "supplied": item["supplied"],
    }


def _stitched(path):
    from orion import inspect_base

    item = inspect_base(path)
    return {
        "kind": "stitched",
        "path": str(path),
        "size": item["size"],
        "channels": len(item["names"]),
        "pixel": item["pixel"],
        "reference": item["names"][item["anchor"]],
        "scenes": len(item["series_options"]),
        "files": len(item["files"]),
    }


def _file(path):
    suffix = path.suffix.lower()
    if suffix in (".csv", ".xlsx"):
        from batch_inputs import read_sheet

        sheet = read_sheet(path)
        return {"path": str(path), "kind": "sheet", "slides": len(sheet["slides"])}
    if suffix == ".json":
        return _json(path)
    if suffix in (".jpeg", ".jpg", ".png"):
        from PIL import Image

        with Image.open(path) as image:
            if image.width * image.height > 36_000_000:
                raise ValueError("Use a tiled TIFF above 36 megapixels.")
            return {
                "kind": "pair",
                "path": str(path),
                "size": [image.height, image.width],
            }
    if suffix not in (*_TIFF, ".svs", ".ndpi"):
        raise ValueError(
            "Choose a TIFF, slide folder, companion image, project or batch JSON."
        )
    # A thumbnail or label can be RGB even when the main scene is fluorescence.
    with tf.TiffFile(path, _multifile=False) as tif:
        scenes = tif.series
        if not scenes:
            raise ValueError("No image series found in this TIFF.")
        shape = scenes[0].shape
        multiple_fields = (
            len(scenes) > 1
            and tif.is_ome
            and all(s.shape == shape for s in scenes)
            and scenes[0].axes in ("YX", "CYX")
        )
        # A slide may also have a smaller grayscale thumbnail. Judge the main
        # field by its spatial extent rather than sample count or series order.
        largest = max(
            scenes,
            key=lambda s: (
                s.shape[s.axes.index("Y")] * s.shape[s.axes.index("X")]
                if "X" in s.axes and "Y" in s.axes
                else 0
            ),
        )
        rgb = largest.axes in ("YXS", "SYX")
    if rgb or suffix in (".svs", ".ndpi"):
        from modality_io import Slide

        slide = Slide(path)
        return {
            "kind": "pair",
            "path": str(path),
            "size": [slide.h, slide.w],
            "pixel": slide.pixel,
        }
    if multiple_fields:
        # Never silently turn a set of equal-sized fields into a single slide.
        try:
            return _raw(path)
        except ValueError as exc:
            raise ValueError(
                f"{exc} To use one scene instead, open Stitched / Orion and set the series index."
            ) from exc
    return _stitched(path)


def detect(path):
    """Inspect local metadata only. Do not run, change the active slide or write files."""
    if not isinstance(path, (str, Path)) or not str(path).strip().strip('"'):
        raise ValueError("Enter a local file or folder path.")
    p = Path(str(path).strip().strip('"')).expanduser().resolve()
    if p.is_file():
        return _file(p)
    if not p.is_dir():
        raise ValueError("Path not found. Select a local file or folder.")
    for name in ("project.json", "batch.json"):
        if (p / name).is_file():
            return _json(p / name)
    if p.name == "raw" and (p.parent / "markers.csv").is_file():
        return _raw(p.parent)
    if (p / "raw").is_dir():
        return _raw(p)
    tiffs = []
    for item in p.iterdir():
        if re.fullmatch(r"cycle[_-]?\d+", item.name, re.IGNORECASE) and item.is_dir():
            return _raw(p)
        if (
            item.suffix.lower() in _TIFF
            and not item.name.startswith(".")
            and item.is_file()
        ):
            tiffs.append(item)
    if not tiffs:
        raise ValueError(
            "No slide found. Select a sample folder, project.json or batch manifest."
        )
    if any(_TILE.search(t.name) for t in tiffs):
        return _raw(p)
    if len(tiffs) == 1 and not (p / "markers.csv").is_file():
        return _file(tiffs[0])
    return _stitched(p)
