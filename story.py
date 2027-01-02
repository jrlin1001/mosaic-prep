"""Stream a portable, reserved-settings Mosaic Viewer HTML without a registered TIFF."""

import base64
import hashlib
import io
import json
import math
import os
import re
import secrets
import tempfile
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from prep_io import ordered_map, read_workers
from segment import sha
from source import save
from virtual import VirtualImage, display

PALETTE = ["788cff", "27e6bf", "ff4f88", "ffd34b", "b285ff", "86ee49"]
CACHE_BYTES = 128 << 20
RENDER_VERSION = "1.6.0"  # Bump for changes to native assembly or display scaling.


def pack(obj):
    return json.dumps(
        obj, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).replace("<", "\\u003c")


def _digest(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()


def _plane_keys(v, selected, scale):
    """Hash the read dependencies of each IF plane, independent of story order."""
    # A custom reader might not share the VirtualImage rendering contract.
    if (
        type(v) is not VirtualImage
        or getattr(v.read, "__func__", None) is not VirtualImage.read
    ):
        return {}

    @lru_cache(None)
    def acquisition(j):
        group = v.groups[j]
        files = set(group["files"]) | {group[k] for k in ("ffp", "dfp") if k in group}
        # Use the project's verified source stamps plus filesystem identities.
        # Do not rescan gigapixel TIFF contents on every story export.
        sources = []
        for path in sorted(files):
            stat = os.stat(path)
            sources.append(
                [
                    path,
                    v.meta["sources"][path],
                    stat.st_dev,
                    stat.st_ino,
                    stat.st_ctime_ns,
                ]
            )
        return _digest(
            [
                group,
                sources,
                v.positions[j].tolist(),
                v.angles[j],
                v.meta["alignment"][j].get("local_warps"),
            ]
        )

    @lru_cache(None)
    def plane(i):
        j, c = v.channels[i]
        group = v.groups[j]
        mode = group.get("correction", v.settings["correction"])
        profiles = []
        if mode == "fit" and group.get("kind") != "stitched":
            base = f"flat_{j + 1:02d}_{c + 1:02d}"
            profiles.append(sha(v.folder / (base + ".tif")))
            if group.get("fit_dark", v.settings.get("fit_dark", False)):
                profiles.append(sha(v.folder / (base + "_dark.tif")))
        return [acquisition(j), c, mode, profiles]

    keys = {}
    for i in selected:
        rule = v.background.get(i)
        blank = rule and rule["blank"]
        keys[i] = _digest(
            [
                RENDER_VERSION,
                v.w,
                v.h,
                str(v.dtype),
                v.settings.get("device", "cpu"),
                scale,
                plane(i),
                rule,
                plane(blank) if blank is not None else None,
            ]
        )
    return keys


def _checksum(key, limits, array):
    digest = hashlib.sha256(pack([key, limits]).encode())
    digest.update(np.ascontiguousarray(array))
    return digest.hexdigest()


def _cached(folder, key, size):
    path = folder / f"{key}.png"
    try:
        if folder.is_symlink() or path.is_symlink():
            return None
        with Image.open(path, formats=["PNG"]) as image:
            if image.size != size or image.mode != "L":
                return None
            lo, hi = json.loads(image.info["limits"])
            if not 0 <= lo < hi <= 65536:
                return None
            array = np.asarray(image)
            if image.info["checksum"] == _checksum(key, [lo, hi], array):
                return array, [lo, hi]
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        SyntaxError,
        Image.DecompressionBombError,
    ):
        pass  # An absent, unreadable or damaged entry is just a miss.
    return None


def _cache_plane(folder, key, array, limits):
    try:
        if folder.is_symlink():
            return
        folder.mkdir(exist_ok=True)
        info = PngInfo()
        info.add_text("limits", pack(limits))
        info.add_text("checksum", _checksum(key, limits, array))
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            Image.fromarray(array).save(path, "PNG", pnginfo=info, compress_level=1)
            os.replace(path, folder / f"{key}.png")
        finally:
            path.unlink(missing_ok=True)
    except OSError:
        pass  # Read-only projects can still export stories elsewhere.


def _trim(folder):
    try:
        if folder.is_symlink():
            return
        entries = []
        for path in folder.glob("*.png"):
            if re.fullmatch(r"[0-9a-f]{64}\.png", path.name) and not path.is_symlink():
                stat = path.stat()
                entries.append((stat.st_mtime_ns, path, stat.st_size))
        used = 0
        for _, path, size in sorted(entries, reverse=True):
            used += size
            if used > CACHE_BYTES:
                path.unlink(missing_ok=True)
    except OSError:
        pass


def make_story(v, path, title, selected, scale, log=print, *, companion=None):
    v.verify()
    start = time.monotonic()
    path = Path(path)
    if path.suffix.lower() != ".html":
        raise ValueError("Story path must end in .html")
    if path.exists() or path.with_suffix(".json").exists():
        raise FileExistsError("Choose a new story name.")
    if (
        not selected
        or len(set(selected)) != len(selected)
        or any(type(i) is not int or not 0 <= i < len(v.names) for i in selected)
    ):
        raise ValueError("Select distinct channels.")
    scale = int(scale)
    if scale not in [1, 2, 4, 8, 16, 32, 64, 128]:
        raise ValueError("Use a supported downsample factor.")
    w, h = math.ceil(v.w / scale), math.ceil(v.h / scale)
    if w * h > 18_000_000:
        raise ValueError("Choose more downsampling for this slide.")
    rgb_name = None
    if companion is not None:
        rgb_name, rgb = companion
        if not isinstance(rgb_name, str) or not rgb_name.strip() or rgb_name in v.names:
            raise ValueError("Use a distinct name for the companion image.")
        if (
            not isinstance(rgb, np.ndarray)
            or rgb.shape != (h, w, 3)
            or rgb.dtype != np.uint8
        ):
            raise ValueError(
                f"Expected a registered uint8 RGB image of {w} × {h} pixels."
            )
    levels = max(0, math.ceil(math.log2(max(w, h) / 512)))
    chans = []
    tiles = []
    limits = {}
    total = 0
    groups = []
    ways = []
    shell = Path(__file__).with_name("viewer.html").read_text(encoding="utf8")
    before, after = shell.split("__PAYLOAD__")
    sep = b'</script><script type="application/octet-stream" class="mosaic-block">'
    block = 3 * 1024 * 1024
    # Overlap reads and percentile scaling with ordered PNG encoding.
    # Cap work in flight for large display canvases.
    workers = min(read_workers(v.settings, 2), max(1, 20_000_000 // (w * h)))

    cache = v.folder / ".story-cache"
    folders = [cache]
    if v.meta.get("appended_to"):
        folders.append(Path(v.meta["appended_to"]) / ".story-cache")
    keys = _plane_keys(v, selected, scale)
    reused = 0

    def render(channel):
        if channel is None:
            return rgb, None, False
        key = keys.get(channel)
        if key:
            for folder in folders:
                hit = _cached(folder, key, (w, h))
                if hit is not None:
                    if folder != cache:
                        _cache_plane(cache, key, *hit)
                    return *hit, True
        pixels, bounds = display(v.read(channel, scale=scale))
        if key:
            _cache_plane(cache, key, pixels, bounds)
        return pixels, bounds, False

    with tempfile.TemporaryFile(dir=path.parent) as stream:
        jobs = list(selected) + ([None] if companion is not None else [])
        frames = ordered_map(render, jobs, workers=workers, depth=workers + 1)
        for ix, (ch, (u, bounds, hit)) in enumerate(zip(jobs, frames)):
            name = v.names[ch] if ch is not None else rgb_name
            reused += hit
            log("story", f"{ix + 1}/{len(jobs)} · {name}")
            if ch is not None:
                limits[name] = bounds
            im = Image.fromarray(u)
            chans.append(dict(Name=name, Path=f"c{ix}", Rendered=ch is None))
            for z in range(levels + 1):
                for y in range(0, im.height, 512):
                    for x in range(0, im.width, 512):
                        out = io.BytesIO()
                        im.crop(
                            (x, y, min(x + 512, im.width), min(y + 512, im.height))
                        ).save(out, "PNG", compress_level=2)
                        raw = out.getvalue()
                        total += len(raw)
                        if total > 500_000_000:
                            raise ValueError(
                                "500 MB tile limit. Reduce channels or resolution."
                            )
                        tiles.append(
                            [f"images/c{ix}/{z}_{x // 512}_{y // 512}.png", len(raw)]
                        )
                        stream.write(
                            sep + b"data:image/png;base64," + base64.b64encode(raw)
                        )
                if z < levels:
                    im = im.resize(
                        ((im.width + 1) // 2, (im.height + 1) // 2),
                        Image.Resampling.BOX,
                    )
        _trim(cache)
        log("story", f"Reused {reused}/{len(selected)} IF display planes")
        names = [c["Name"] for c in chans if not c["Rendered"]]
        # The first channel is the common reference for groups of three markers.
        batches = [names[1:][i : i + 3] for i in range(0, len(names) - 1, 3)] or [[]]
        for i, b in enumerate(batches):
            g = "Overview" if i == 0 else f"Panel {i + 1}"
            groups.append(
                dict(Name=g, Channels=[names[0]] + b, Colors=PALETTE[: len(b) + 1])
            )
        if companion is not None:
            group_name = rgb_name
            if group_name in {g["Name"] for g in groups}:
                group_name += " (RGB)"
            groups.insert(
                1, dict(Name=group_name, Channels=[rgb_name], Colors=["ffffff"])
            )
        for group in groups:
            g = group["Name"]
            ways.append(
                dict(
                    Name=g,
                    Description=" · ".join(group["Channels"]),
                    Group=g,
                    Pan=[w / h / 2, 0.5],
                    Zoom=min(1, h / w),
                    MosaicFit=True,
                    Arrows=[],
                    Overlays=[],
                )
            )
        if companion is not None:
            ways[0]["MosaicComparison"] = dict(Group=group_name)
        exhibit = dict(
            Title=title,
            Header=f"Mosaic Prep · {scale}× downsample · display values only",
            Credit="Generated from a virtual assembly with Mosaic Prep 2.2.0-dev. IF display limits use channel percentiles.",
            PixelsPerMicron=1 / (v.settings["pixel"] * scale),
            MosaicDownsample=scale,
            MosaicRegion=dict(x=0, y=0, w=v.w, h=v.h),
            Images=[
                dict(
                    Name="i0",
                    Path="images",
                    Width=w,
                    Height=h,
                    MaxLevel=levels,
                    TileSize=[512, 512],
                )
            ],
            Channels=chans,
            Groups=groups,
            Stories=[dict(Name=title, Waypoints=ways)],
            MosaicExtensions={},
        )
        room = 2**20
        obj = dict(
            mosaicSave=dict(
                version=1,
                id=secrets.token_hex(16),
                revision=secrets.token_hex(16),
                room=room,
            ),
            exhibit=exhibit,
        )
        top = pack(obj)[:-1].encode()
        tail = (',"tiles":' + pack(tiles) + ',"blockSize":' + str(block) + "}").encode()
        if len(top) > room or len(tail) + room > 15999000:
            raise ValueError("Story index exceeds Viewer limit.")
        import shutil

        tmp = path.with_suffix(".partial")
        with tmp.open("wb") as out:
            out.write(before.encode() + top.ljust(room) + tail)
            stream.seek(0)
            shutil.copyfileobj(stream, out)
            out.write(after.encode())
        v.verify()
        os.replace(tmp, path)
    report = dict(
        file=path.name,
        io_workers=workers,
        channels=[c["Name"] for c in chans],
        companion=rgb_name,
        reused_planes=reused,
        limits=limits,
        scale=scale,
        width=w,
        height=h,
        tiles=len(tiles),
        levels=levels + 1,
        bytes=path.stat().st_size,
        seconds=round(time.monotonic() - start, 2),
    )
    save(path.with_suffix(".json"), report)
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Export a local Mosaic Viewer story directly from an assembly."
    )
    parser.add_argument("folder")
    parser.add_argument("html")
    parser.add_argument("--device", choices=["cpu", "cuda"])
    parser.add_argument("--title", default="Mosaic Prep")
    parser.add_argument("--scale", type=int, default=4)
    parser.add_argument(
        "--channels",
        nargs="+",
        help="Ordered marker names. Default is acquisition order.",
    )
    parser.add_argument(
        "--remaining",
        action="store_true",
        help="Append all other channels after the named ones.",
    )
    args = parser.parse_args()
    v = VirtualImage(args.folder, device=args.device)
    indices = [v.names.index(name) for name in (args.channels or v.names)]
    if args.remaining:
        indices.extend([i for i in range(len(v.names)) if i not in indices])
    print(make_story(v, args.html, args.title, indices, args.scale))
