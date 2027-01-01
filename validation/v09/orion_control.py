"""Simulated second acquisition on LSP19257. This control uses one physical Orion scan."""

import argparse
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
import tifffile

import adaptive
import batch
import local_registration as local
import registration_qc as qc
import tissue_loss
from segment import sha
from test_orion import write_stack
from virtual import VirtualImage


def make_repeat(path, target):
    assert (
        sha(path) == "cbbbbe653ed04d8b32f54dbc30556544cab1a523eb947b5d31cf01b94acdaf33"
    )
    with tifffile.TiffFile(path) as f:
        planes = []
        for c in (0, 16):
            a = f.pages[c].asarray(maxworkers=2)
            a[1910:2260, 950:1300] = 0
            h, w = a.shape
            b = np.zeros_like(a)
            for r in range(0, h, 512):
                y, x = np.mgrid[r : min(r + 512, h), 0:w].astype("f")
                b[r : r + 512] = cv2.remap(
                    a, x - 11 - shear(y + 7), y + 7, cv2.INTER_LINEAR
                )
            planes.append(b)
        write_stack(target, np.stack(planes), ["Simulated_DNA", "Simulated_CK"])


def shear(y):
    return 1.8 * np.sin(2 * np.pi * y / 5500)


def score(v):
    detail = adaptive.latest(v)["cycles"][0]
    grid = np.load(v.folder / "adaptive/cycle-002/tissue/loss.npy")
    y, x = (
        np.mgrid[: grid.shape[0], : grid.shape[1]] * tissue_loss.STEP
        + tissue_loss.STEP // 2
    )
    positive = (x >= 990) & (x < 1260) & (y >= 1950) & (y < 2220)
    negative = (x < 910) | (x >= 1340) | (y < 1870) | (y >= 2300)
    valid = (grid != tissue_loss.BACKGROUND) & (grid != tissue_loss.UNCOVERED)

    def counts(area):
        return [
            int((valid & area & (grid == tissue_loss.CANDIDATE)).sum()),
            int((valid & area).sum()),
        ]

    # Evaluate the actual inverse field on a separate regular grid of supported
    # locations. Locations are independent of landmark placement, from one slide.
    valid[:64] = valid[-64:] = False
    valid[:, :64] = valid[:, -64:] = False
    keep = valid & negative & (x % 32 == 2) & (y % 32 == 2)
    xx, yy = x[keep].astype(float), y[keep].astype(float)
    px, py = local._inverse(v.local_warps[1], xx.copy(), yy.copy())
    oy, ox = v.positions[1][0]
    sy = py - oy + 7
    sx = px - ox - 11 - shear(sy)
    e = np.hypot(sx - xx, sy - yy)
    return dict(
        fields=detail["fields"],
        flagged=detail["flagged"],
        median_qc_shift_px=detail["median_shift"],
        supported_sites=int(len(e)),
        median_position_error_px=float(np.median(e)),
        p95_position_error_px=float(np.percentile(e, 95)),
        inside_candidate_and_total=counts(positive),
        outside_candidate_and_total=counts(negative),
    )


def run(source, root):
    incoming = root / "simulated.ome.tif"
    make_repeat(source, incoming)
    slide = dict(
        id="Simulation",
        kind="stitched",
        path=str(source.resolve()),
        options={"anchor": 0},
        append=[
            dict(path=str(incoming.resolve()), stitched_input=True, moving_anchor=0)
        ],
    )
    result = batch.run(dict(slides=[slide]), root / "queue")
    assert result["status"] == "complete", result
    v = VirtualImage(result["slides"][0]["project"])
    rows = qc._measure(v, 0, 19, print, "cpu")["rows"]
    points = local.suggest(v, 0, 19, rows, 1536)
    before = score(v)
    revised = adaptive.correct(v, root / "revised", 0, 19, points=points, radius=1536)
    return dict(
        dataset="LSP19257 · simulated repeat of a single Orion scan",
        simulation="Horizontal shift 11 px plus sinusoid (amplitude 1.8 px, period 5500 px), vertical shift -7 px. Blank 350x350 px patch. No independent second acquisition.",
        automatic_landmarks=len(points),
        radius_px=1536,
        global_only=before,
        local=score(revised),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", type=Path, default=Path("orion_control.json"))
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        data = run(args.source, Path(tmp))
    print(json.dumps(data, indent=2))
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
