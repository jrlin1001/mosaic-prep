"""Build a four-channel cycle 1 OME reference and retain cycles 2–10 as raw tiles."""

import argparse
import csv
import json
import os
from pathlib import Path

from get_example import download
from prep_io import ordered_map
from source import discover, labels, save, stamp
from stitched import export_ome, import_stitched
from virtual import VirtualImage

REPO = Path(__file__).resolve().parents[2]


def prepare(root, cache):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    cache = Path(cache).resolve()
    manifest = json.loads((REPO / "exemplar-002-sha256.json").read_text())
    if len(manifest) != 31:
        raise ValueError("Expected ten cycles with paired profiles and markers.")
    for _ in ordered_map(lambda entry: download(cache, entry), manifest.items(), 3, 4):
        pass
    groups = discover(cache)
    assert len(groups) == 10 and all(len(g["files"]) == 30 for g in groups)
    positions = json.loads((REPO / "validation/v02/geometry.json").read_text())[0]
    names = labels(groups)
    render = root / "render"
    render.mkdir()
    save(
        render / "project.json",
        {
            "groups": groups[:1],
            "shape": [6225, 6192],
            "sources": stamp(groups[:1]),
            "settings": {
                "names": names[:4],
                "correction": "supplied",
                "workers": 2,
                "pixel": groups[0]["pixel"],
            },
            "alignment": [{"positions_yx": positions["positions_yx"]}],
        },
    )
    slide = export_ome(VirtualImage(render), root / "cycle1.ome.tif")
    import_stitched(slide, root / "reference", anchor=0, names=names[:4])
    incoming = root / "incoming"
    incoming.mkdir()
    for key in manifest:
        if key == "markers.csv" or "cycle-01" in key:
            continue
        (incoming / key).parent.mkdir(exist_ok=True)
        os.link(cache / key, incoming / key)
    with (cache / "markers.csv").open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.reader(src))
    with (incoming / "markers.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(rows[0])
        for row, marker in zip(rows[5:], names[4:], strict=True):
            row[2] = marker
            writer.writerow(row)
    print(
        "Verified 31 inputs. Prestitched cycle 1, 270 fields across cycles 2–10.",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("cache", type=Path)
    args = p.parse_args()
    prepare(args.root, args.cache)
