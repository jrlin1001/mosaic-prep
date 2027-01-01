"""Rebuild cycles 1–8 and quantify the archived Exemplar-002 nuclear mask."""

import argparse, csv, os, shutil
from pathlib import Path
from project import build
from quant import quantify
from virtual import VirtualImage
from workflow import publish, copy_mask


def split(src, folder, cycles):
    for d in ["raw", "illumination"]:
        (folder / d).mkdir(parents=True)
        for i in cycles:
            for f in (src / d).glob(f"*-cycle-{i:02}*"):
                try:
                    os.link(f, folder / d / f.name)
                except OSError:
                    shutil.copy2(f, folder / d / f.name)
    with (src / "markers.csv").open() as f:
        rows = list(csv.reader(f))
    with (folder / "markers.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(rows[0])
        for i in cycles:
            writer.writerows(rows[1 + (i - 1) * 4 : 1 + i * 4])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sample", type=Path)
    p.add_argument(
        "mask",
        type=Path,
        help="Folder containing segmentation.json and labels.tif from the DNA_1 mask",
    )
    a = p.parse_args()
    for s, cycles in [("first8", range(1, 9)), ("ninth", [9]), ("tenth", [10])]:
        split(a.sample, Path(s), cycles)
    build("first8", "baseline", dict(correction="supplied", workers=2))
    v = VirtualImage("baseline")
    out = v.folder / "Cells-base"
    copy_mask(a.mask, out)
    quantify(v, out)
    publish(v, out)
