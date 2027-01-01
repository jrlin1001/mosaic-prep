"""Re-run geometry checks with upstream ASHLAR; check rendering, profiles and story tiles."""

import base64
import io
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from pixels import plane, profile
from source import save
from virtual import VirtualImage, display


def check_geometry(v):
    from stitch import Reader, reg

    ref = None
    delta = []
    for j, g in enumerate(v.groups):
        reader = Reader(g, v.settings)
        opts = dict(
            channel=v.settings["anchor"], filter_sigma=1, max_shift=v.settings["shift"]
        )
        a = (
            reg.EdgeAligner(reader, do_make_thumbnail=len(v.groups) > 1, **opts)
            if not j
            else reg.LayerAligner(reader, ref, **opts)
        )
        a.run()
        if not j:
            ref = a
            import networkx as nx

            groups = [
                sorted(list(map(int, c)))
                for c in nx.connected_components(a.spanning_tree)
            ]
        delta.append(float(np.abs(v.positions[j] - a.positions).max()))
        print("ASHLAR cycle", j + 1, delta[-1], flush=True)
    assert max(delta) < 1e-5
    return dict(max_position_delta_by_cycle_px=delta, reference_components=groups)


def checks(v):
    results = {}
    f = v.groups[0]
    ix = 0
    raw = plane(f, ix, 0).astype("float32")
    if v.settings["correction"] == "fit":
        ff = profile(v.folder / "flat_01_01.tif", 0, f["size"])
        df = 0
    else:
        ff = profile(f["ffp"], 0, f["size"])
        df = profile(f["dfp"], 0, f["size"])
    from scipy.ndimage import shift

    pos = v.positions[0][ix]
    expect = shift(
        np.clip((raw - df) / ff, 0, v.maxval),
        pos - np.floor(pos),
        order=1,
        mode="nearest",
        prefilter=False,
    )
    assert np.array_equal(expect, v.cache(0, 0, ix, True))
    results["profile_application"] = (
        "matched independent (raw - dark) / flat before interpolation on first DNA tile"
    )
    count = 0
    for ch in [0, 4, len(v.names) - 1]:
        for x, y in [(620, 880), (2091, 1750), (3357, 2626), (4600, 3990)]:
            a = v.read(ch, x, y, 820, 900)
            b = np.hstack(
                [v.read(ch, x, y, 287, 900), v.read(ch, x + 287, y, 533, 900)]
            )
            assert np.array_equal(a, b)
            assert np.array_equal(
                v.read(ch, x, y, 820, 900, 4),
                np.rint(a.reshape(225, 4, 205, 4).mean((1, 3))),
            )
            count += 1
    results["split_ROIs_and_4x_box_means"] = count
    return results


def tiles(v, path):
    html = Path(path).read_text(encoding="utf8")
    p = json.loads(
        html.split('<script id="payload" type="application/json">')[1].split(
            "</script>"
        )[0]
    )
    blocks = re.findall('class="mosaic-block">data:image/png;base64,([^<]+)', html)
    assert len(blocks) == len(p["tiles"])
    ex = p["exhibit"]
    img = ex["Images"][0]
    count = 0
    for i, chan in enumerate(ex["Channels"]):
        field = np.zeros((img["Height"], img["Width"]), "uint8")
        for (key, n), b in zip(p["tiles"], blocks):
            if not key.startswith(f"images/c{i}/0_"):
                continue
            raw = base64.b64decode(b)
            assert len(raw) == n
            tile = np.array(Image.open(io.BytesIO(raw)))
            z, x, y = map(int, Path(key).stem.split("_"))
            field[
                y * 512 : y * 512 + tile.shape[0], x * 512 : x * 512 + tile.shape[1]
            ] = tile
        assert np.array_equal(
            field,
            display(v.read(v.names.index(chan["Name"]), scale=ex["MosaicDownsample"]))[
                0
            ],
        )
        count += field.size
    return dict(viewer_png_tiles=len(blocks), matching_level_zero_pixels=count)


if __name__ == "__main__":
    v = VirtualImage(sys.argv[1])
    out = Path(sys.argv[2])
    r = checks(v)
    if len(sys.argv) > 3:
        r.update(check_geometry(v))
        save(out, r)
        r.update(tiles(v, sys.argv[3]))
    save(out, r)
    print(r)
