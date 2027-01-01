"""Run upstream ASHLAR registration and assembly with the same TIFF adapter and profiles."""

import sys
import itertools
import time
from pathlib import Path

import numpy as np
import tifffile as tf

from project import DEFAULT, discover
from source import save
from stitch import Reader, reg

src = Path(sys.argv[1])
target = Path(sys.argv[2])
target.mkdir(exist_ok=True)
start = time.monotonic()
groups = discover(src)
cfg = dict(DEFAULT, pixel=groups[0]["pixel"])
positions = []
regtime = 0
render = 0
with tf.TiffWriter(target / "original.ome.tif", ome=True, bigtiff=True) as writer:

    def planes():
        global regtime, render
        ref = None
        for j, g in enumerate(groups):
            t = time.monotonic()
            reader = Reader(g, cfg)
            opts = dict(channel=0, max_shift=30.0, filter_sigma=1)
            a = (
                reg.EdgeAligner(reader, do_make_thumbnail=True, **opts)
                if j == 0
                else reg.LayerAligner(reader, ref, **opts)
            )
            a.run()
            if not j:
                ref = a
            positions.append(a.positions.tolist())
            regtime += time.monotonic() - t
            t = time.monotonic()
            m = reg.Mosaic(a, ref.mosaic_shape, ffp_path=g["ffp"], dfp_path=g["dfp"])
            for i in range(len(g["names"])):
                yield m.assemble_channel(i)
                print("Upstream", j + 1, i + 1, time.monotonic() - start, flush=True)
            render += time.monotonic() - t
            if j:
                reader.cached.cache_clear()

    it = planes()
    first = next(it)
    writer.write(
        itertools.chain([first], it),
        shape=(sum(len(g["names"]) for g in groups), *first.shape),
        dtype=np.uint16,
        photometric="minisblack",
        metadata={
            "axes": "CYX",
            "Channel": {"Name": [n for g in groups for n in g["names"]]},
        },
    )
save(target / "positions.json", positions)
save(
    target / "stock.json",
    dict(
        seconds=time.monotonic() - start,
        registration=regtime,
        render=render,
        bytes=(target / "original.ome.tif").stat().st_size,
    ),
)
