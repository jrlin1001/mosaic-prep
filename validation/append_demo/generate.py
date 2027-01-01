"""Generate the Mosaic Prep append demo from scratch. No experimental inputs."""

from pathlib import Path
import argparse
import csv
import hashlib
import json
import shutil
import uuid
import numpy as np
from scipy.ndimage import gaussian_filter as blur
import tifffile as tf

TILE, STRIDE, ROWS, COLS = 384, 288, 4, 5
W, H = TILE + (COLS - 1) * STRIDE, TILE + (ROWS - 1) * STRIDE
NAMES = [
    ["DNA_1", "PanCK", "CD45", "CD31"],
    ["DNA_2", "CD3", "CD8", "Ki67"],
    ["DNA_3", "CD20", "CD68", "SMA"],
]
SHIFTS = [(0, 0), (12, -8), (-9, 11)]  # X,Y offsets added to nominal tile origins
PIXEL = 0.5
LOSS = 784, 500, 1008, 724
SEED = 20261231


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(header)
        out.writerows(rows)


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def slide(seed):
    """Make a structural phantom with glands, vessels and clustered immune labels."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:H, :W].astype("f")
    r = ((x - W / 2) / (W * 0.475)) ** 2 + ((y - H / 2) / (H * 0.476)) ** 2
    outline = r + 0.060 * np.sin(y / 46 + x / 73) + 0.04 * np.sin(x / 31 - y / 62)
    tissue = outline < 1
    tissue[:26] = tissue[-26:] = False
    tissue[:, :26] = tissue[:, -26:] = False
    # A curved vessel network, with a wider mural compartment.
    vessel = np.minimum(
        abs(x - (483 + 80 * np.sin(y / 190))), abs(x - (1170 + 86 * np.cos(y / 150)))
    )
    vessel = np.minimum(vessel, abs(y - (840 + 52 * np.sin(x / 108))))
    glands = np.full((H, W), 999, "f")
    for j in range(5):
        for i in range(6):
            gx, gy = (
                (i + 0.5) * W / 6 + rng.integers(-35, 36),
                (j + 0.5) * H / 5 + rng.integers(-32, 33),
            )
            sl = np.s_[
                max(0, int(gy) - 157) : int(gy) + 158,
                max(0, int(gx) - 157) : int(gx) + 158,
            ]
            theta = rng.uniform(0, np.pi)
            dx, dy = x[sl] - gx, y[sl] - gy
            u = dx * np.cos(theta) + dy * np.sin(theta)
            v = dy * np.cos(theta) - dx * np.sin(theta)
            dist = np.hypot(u, v * rng.uniform(1.05, 1.72))
            d = dist - rng.uniform(39, 66) - 5 * np.cos(np.arctan2(v, u) * 3 + theta)
            glands[sl] = np.minimum(glands[sl], d)
    mat = blur((tissue & (glands > -6)).astype("f"), 3)
    mask = np.zeros((H, W), np.uint32)
    occupied = np.zeros_like(tissue)
    stains = np.zeros((10, H, W), "f")
    dna, ck, cd45, cd31, cd3, cd8, ki67, cd20, cd68, sma = stains
    cd31[:] = np.exp(-(((vessel - 8) / 3.1) ** 2)) * 22500 * mat
    sma[:] = np.exp(-(((vessel - 17) / 5) ** 2)) * 18200 * mat
    ck[:] = mat * 6500 * ((glands >= 0) & (glands < 37))
    yy, xx = np.mgrid[-14:15, -14:15].astype("f")
    types = []
    for cy, cx in rng.integers([30, 30], [H - 30, W - 30], size=(28000, 2)):
        if (
            not tissue[cy, cx]
            or occupied[cy, cx]
            or glands[cy, cx] < 2
            or vessel[cy, cx] < 5
        ):
            continue
        dg, dv = glands[cy, cx], vessel[cy, cx]
        cluster = min(
            np.hypot(cx - 910, cy - 590),
            np.hypot(cx - 380, cy - 515),
            np.hypot(cx - 1060, cy - 990),
        )
        if dv < 12:
            kind = "vascular"
        elif dg < 37:
            kind = "epithelial"
        elif rng.random() < (0.82 if cluster < 106 else 0.37):
            kind = rng.choice(["T8", "T", "B", "myeloid"], p=[0.29, 0.25, 0.26, 0.2])
        elif rng.random() < 0.25:
            kind = "stromal"
        else:
            continue
        sl = np.s_[cy - 14 : cy + 15, cx - 14 : cx + 15]
        ang = rng.uniform(0, np.pi)
        a, b = (
            (rng.uniform(5.9, 8.1), rng.uniform(3.3, 4.5))
            if kind in ["vascular", "stromal"]
            else (rng.uniform(4.8, 6.7), rng.uniform(4.2, 5.6))
        )
        u = xx * np.cos(ang) + yy * np.sin(ang)
        v = yy * np.cos(ang) - xx * np.sin(ang)
        rr = np.hypot(u / a, v / b)
        nuc = rr <= 1
        if mask[sl][nuc].any():
            continue
        types.append(kind)
        mask[sl][nuc] = len(types)
        occupied[sl] |= (xx**2 + yy**2) < (12.5 if kind == "epithelial" else 15.2) ** 2
        chrom = np.exp(-0.95 * rr**3) * rng.uniform(0.65, 1.32, rr.shape)
        dna[sl] += chrom * rng.uniform(15000, 39500)
        ring = np.exp(-(((rr - 1.37) / 0.35) ** 2))
        signal = 0.35 * np.exp(-0.33 * rr**2) + ring
        if kind == "epithelial":
            ck[sl] += signal * rng.uniform(13000, 31000)
        elif kind == "stromal":
            sma[sl] += np.exp(-(((rr - 1.22) / 0.48) ** 2)) * rng.uniform(5000, 15500)
        elif kind == "vascular":
            cd31[sl] += signal * 12500
        else:
            cd45[sl] += signal * rng.uniform(12500, 33000)
            if kind in ("T", "T8"):
                cd3[sl] += signal * rng.uniform(11000, 34000)
            if kind == "T8":
                cd8[sl] += signal * rng.uniform(12000, 27500)
            if kind == "B":
                cd20[sl] += signal * rng.uniform(15500, 33000)
            if kind == "myeloid":
                cd68[sl] += np.exp(-(((rr - 1.25) / 0.62) ** 2)) * 26500
        if rng.random() < (0.28 if kind == "epithelial" else 0.06):
            ki67[sl] += chrom * rng.uniform(11500, 35000)
    for field in stains:
        blur(field, 0.85, output=field)
    background = mat * (195 + 56 * np.cos(x / 44) * np.sin(y / 37))
    # Simulate spatially consistent fields with quantized read noise and gain changes.
    arrays = []
    for j, channels in enumerate(
        [(dna, ck, cd45, cd31), (dna, cd3, cd8, ki67), (dna, cd20, cd68, sma)]
    ):
        a = np.zeros((4, H, W), np.uint16)
        for i, c in enumerate(channels):
            raw = c * ([1, 0.88, 1.08][j] if i == 0 else 1) + background + 155
            raw += rng.normal(0, 19 + np.sqrt(raw) * 0.37, raw.shape)
            a[i] = np.clip(np.rint(raw / 16), 0, 4095) * 16
        arrays.append(a)
    x0, y0, x1, y1 = LOSS
    arrays[2][:, y0:y1, x0:x1] = 0
    return arrays, mask, types


def ome(path, a, names, seed, key, nominal=None):
    uid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"mosaic-prep/append-demo/1/{seed}/{key}"))
    meta = dict(
        axes="CYX",
        PhysicalSizeX=PIXEL,
        PhysicalSizeY=PIXEL,
        PhysicalSizeXUnit="µm",
        PhysicalSizeYUnit="µm",
        Channel={"Name": names},
        UUID=uid,
        Name=key,
    )
    if nominal is not None:
        y, x = nominal
        meta["Plane"] = dict(
            PositionX=[x * PIXEL] * 4,
            PositionY=[-y * PIXEL] * 4,
            PositionXUnit=["µm"] * 4,
            PositionYUnit=["µm"] * 4,
        )
    tf.imwrite(
        path,
        a,
        ome=True,
        photometric="minisblack",
        tile=(128, 128),
        compression="deflate",
        metadata=meta,
        byteorder="<",
        maxworkers=2,
    )


def measurements(images, lab, types, out):
    """Independent exact means on the fixed grid, before registration or interpolation."""
    ids = lab.ravel()
    counts = np.bincount(ids)[1:]

    def means(a):
        return np.bincount(ids, weights=a.ravel())[1:] / counts

    y, x = np.indices(lab.shape)
    X, Y = means(x), means(y)
    values = [means(a) for stack in images for a in stack]
    x0, y0, x1, y1 = LOSS

    def fraction(margin):
        return means(
            (x >= x0 + margin)
            & (x < x1 - margin)
            & (y >= y0 + margin)
            & (y < y1 - margin)
        )

    loss = fraction(0)
    core = (fraction(18) == 1).astype(int)
    idx = range(1, len(counts) + 1)
    write_csv(
        out / "reference/cells.csv",
        ["CellID", *NAMES[0], "X_centroid", "Y_centroid", "Area"],
        zip(idx, *values[:4], X, Y, counts),
    )
    write_csv(
        out / "truth/means.csv",
        ["CellID", *sum(NAMES, []), "loss_core", "loss_fraction", "pattern"],
        zip(idx, *values, core, loss, types),
    )
    return dict(
        nuclei=len(counts),
        lost_core=int(core.sum()),
        fully_in_patch=int((loss == 1).sum()),
        partially_in_patch=int(((loss > 0) & (loss < 1)).sum()),
    )


def generate(out, seed):
    out.mkdir(parents=True, exist_ok=False)
    for folder in ["reference", "tiles/cycle02", "tiles/cycle03", "truth"]:
        (out / folder).mkdir(parents=True)
    images, lab, types = slide(seed)
    print("Nuclei", len(types), flush=True)
    # Assemble cycle 1 from the same nominal field grid, with no tile sources retained.
    base = np.zeros_like(images[0], dtype=np.uint32)
    coverage = np.zeros((H, W), np.uint8)
    positions = []
    for j, (dx, dy) in enumerate(SHIFTS):
        padded = np.pad(images[j], ((0, 0), (20, 20), (20, 20)))
        for row, col in np.ndindex(ROWS, COLS):
            y, x = row * STRIDE + dy, col * STRIDE + dx
            tile = padded[:, y + 20 : y + 20 + TILE, x + 20 : x + 20 + TILE]
            if j == 0:
                base[:, y : y + TILE, x : x + TILE] += tile
                coverage[y : y + TILE, x : x + TILE] += 1
            else:
                dest = f"tiles/cycle{j + 1:02d}/r{row:02d}_c{col:02d}.ome.tiff"
                ome(
                    out / dest, tile, NAMES[j], seed, dest, (row * STRIDE, col * STRIDE)
                )
                positions.append([j + 1, row, col, y, x])
        if j:
            # All nuclei must lie inside the support of each shifted acquisition.
            ys, xs = np.nonzero(lab)
            assert (
                xs.min() >= dx
                and xs.max() < W + dx
                and ys.min() >= dy
                and ys.max() < H + dy
            )
    assert coverage.min() > 0
    base = (base // coverage).astype(np.uint16)
    assert np.array_equal(base, images[0])
    ome(
        out / "reference/slide.ome.tiff",
        base,
        NAMES[0],
        seed,
        "Synthetic reference, cycle 1",
    )
    m = tf.memmap(
        out / "reference/nuclei.tif",
        shape=lab.shape,
        dtype="uint32",
        mode="r+",
        photometric="minisblack",
        bigtiff=False,
    )
    m[:] = lab
    m.flush()
    del m
    counts = measurements(images, lab, types, out)
    write_csv(out / "truth/positions.csv", ["cycle", "row", "col", "y", "x"], positions)
    write_csv(
        out / "tiles/markers.csv",
        ["marker_name", "cycle", "channel"],
        ([name, j + 1, i + 1] for j in (1, 2) for i, name in enumerate(NAMES[j])),
    )
    config = dict(
        seed=seed,
        size_xy=[W, H],
        microns_per_pixel=PIXEL,
        channels=NAMES,
        grid_rows_cols=[ROWS, COLS],
        tile_px=TILE,
        overlap_percent=25,
        offsets_xy_px=SHIFTS,
        cycle3_blank_xyxy_half_open=LOSS,
        core_inset_px=18,
        **counts,
    )
    dump(out / "truth/design.json", config)
    slide_plan = dict(
        id="Demo",
        kind="stitched",
        path="reference/slide.ome.tiff",
        options=dict(
            anchor=0,
            mask="reference/nuclei.tif",
            table="reference/cells.csv",
            kind="nuclei",
        ),
        append=[
            dict(
                path=f"tiles/cycle{j:02d}",
                moving_anchor=0,
                overlap=25,
                correction="none",
                reuse=True,
            )
            for j in (2, 3)
        ],
        story=dict(title="Synthetic tissue · 3 cycles", scale=2),
        ome=True,
    )
    dump(out / "batch.json", dict(version=1, slides=[slide_plan]))
    for name in ("generate.py", "check_run.py", "README.txt"):
        f = Path(__file__).resolve().with_name(name)
        if f.exists():
            shutil.copy2(f, out / name)
    files = sorted(
        [
            out / "batch.json",
            *(
                f
                for d in ["reference", "tiles", "truth"]
                for f in (out / d).rglob("*")
                if f.is_file()
            ),
        ]
    )
    (out / "SHA256SUMS.txt").write_text(
        "".join(
            hashlib.sha256(f.read_bytes()).hexdigest()
            + "  "
            + f.relative_to(out).as_posix()
            + "\n"
            for f in files
        ),
        encoding="utf8",
    )
    print(json.dumps(config, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path, help="New directory for sample data")
    p.add_argument("--seed", type=int, default=SEED)
    args = p.parse_args()
    generate(args.out, args.seed)
