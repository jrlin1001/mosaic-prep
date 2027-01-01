"""Stream a portable, reserved-settings Mosaic Viewer HTML without a registered TIFF."""

import base64
import io
import json
import math
import os
import secrets
import tempfile
import time
from pathlib import Path

from PIL import Image

from source import save
from prep_io import ordered_map, read_workers
from virtual import VirtualImage, display

PALETTE = ["788cff", "27e6bf", "ff4f88", "ffd34b", "b285ff", "86ee49"]


def pack(obj):
    return json.dumps(
        obj, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).replace("<", "\\u003c")


def make_story(v, path, title, selected, scale, log=print):
    v.verify()
    start = time.monotonic()
    path = Path(path)
    if path.suffix.lower() != ".html":
        raise ValueError("Story path must end in .html")
    if path.exists() or path.with_suffix(".json").exists():
        raise FileExistsError("Choose a new story name.")
    if not selected or len(set(selected)) != len(selected):
        raise ValueError("Select distinct channels.")
    scale = int(scale)
    if scale not in [1, 2, 4, 8, 16, 32, 64, 128]:
        raise ValueError("Use a supported downsample factor.")
    w, h = math.ceil(v.w / scale), math.ceil(v.h / scale)
    if w * h > 18_000_000:
        raise ValueError("Choose more downsampling for this slide.")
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

    def render(channel):
        return display(v.read(channel, scale=scale))

    with tempfile.TemporaryFile(dir=path.parent) as stream:
        frames = ordered_map(render, selected, workers=workers, depth=workers + 1)
        for ix, (ch, (u, bounds)) in enumerate(zip(selected, frames)):
            name = v.names[ch]
            log("story", f"{ix + 1}/{len(selected)} · {name}")
            limits[name] = bounds
            im = Image.fromarray(u)
            chans.append(dict(Name=name, Path=f"c{ix}", Rendered=False))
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
        names = [c["Name"] for c in chans]
        # The first channel is the common reference for groups of three markers.
        batches = [names[1:][i : i + 3] for i in range(0, len(names) - 1, 3)] or [[]]
        for i, b in enumerate(batches):
            g = "Overview" if i == 0 else f"Panel {i + 1}"
            colors = PALETTE[: len(b) + 1]
            groups.append(dict(Name=g, Channels=[names[0]] + b, Colors=colors))
            ways.append(
                dict(
                    Name=g,
                    Description=" · ".join([names[0]] + b),
                    Group=g,
                    Pan=[w / h / 2, 0.5],
                    Zoom=min(1, h / w),
                    MosaicFit=True,
                    Arrows=[],
                    Overlays=[],
                )
            )
        exhibit = dict(
            Title=title,
            Header=f"Mosaic Prep · {scale}× downsample · display values only",
            Credit="Generated from a virtual assembly with Mosaic Prep 1.2.0. Display limits use channel percentiles.",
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
        channels=names,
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
