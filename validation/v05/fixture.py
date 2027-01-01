"""Build a test input with the v0.4 renderer. Run from the working directory."""

import json, shutil
from pathlib import Path
import tifffile as tf
from source import discover, labels, save, stamp
from virtual import VirtualImage

src = Path("exemplar-002")
old = Path("Exemplar-002_v0.4.0")
gs = discover(src)
new = Path("last2")
new.mkdir()
for d in ["raw", "illumination"]:
    (new / d).mkdir()
    for f in (src / d).glob("*"):
        if "cycle-09" in f.name or "cycle-10" in f.name:
            shutil.copy2(f, new / d / f.name)
rows = (src / "markers.csv").read_text().splitlines()
(new / "markers.csv").write_text("\n".join([rows[0], *rows[33:]]) + "\n")
gs = gs[:8]
pos = json.loads((old / "upstream_positions_yx.json").read_text())[:8]
p = Path("fixture-project")
p.mkdir()
save(
    p / "project.json",
    dict(
        groups=gs,
        settings=dict(names=labels(gs), correction="supplied"),
        shape=[6225, 6192],
        alignment=[dict(positions_yx=x) for x in pos],
        sources=stamp(gs),
    ),
)
v = VirtualImage(p)


def tiles():
    for c, name in enumerate(v.names):
        print(name, flush=True)
        for y in range(0, v.h, 512):
            for x in range(0, v.w, 512):
                yield v.read(c, x, y, min(512, v.w - x), min(512, v.h - y))


tf.imwrite(
    "base.ome.tif",
    tiles(),
    ome=True,
    bigtiff=True,
    shape=(len(v.names), v.h, v.w),
    dtype=v.dtype,
    photometric="minisblack",
    tile=(512, 512),
    compression="deflate",
    compressionargs={"level": 1},
    maxworkers=3,
    metadata={
        "axes": "CYX",
        "PhysicalSizeX": gs[0]["pixel"],
        "PhysicalSizeY": gs[0]["pixel"],
        "Channel": {"Name": v.names},
    },
)
