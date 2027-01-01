"""Generate and validate a fully synthetic two-cycle Orion-style slide with H&E.

From an extracted Windows bundle, run:
runtime\\python.exe -I app\\validation\\v16\\orion_demo.py NEW_DIRECTORY --report results.json --package demo.zip
"""

import argparse
import json
import os
import platform
import sys
import zipfile
from pathlib import Path

for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[var] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2
import numpy as np
import pandas as pd
import tifffile as tf

import adaptive
import paired
from batch import VERSION
from modality_io import transform_points
from segment import sha
from source import save
from stitched import import_stitched
from workflow import analyze, current

W, H = 1024, 768
PIXEL = 0.325
SEED = 1600123
NAMES = ["DNA_1", "PanCK", "CD45", "Ki67", "DNA_2", "CD8", "CD20", "SMA"]
RING = [[250, 220], [670, 190], [756, 431], [325, 530], [250, 220]]


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write_tiff(path, data, names):
    rgb = data.ndim == 3 and data.shape[-1] == 3
    tf.imwrite(
        path,
        data,
        ome=True,
        tile=(128, 128),
        compression="deflate",
        photometric="rgb" if rgb else "minisblack",
        metadata={
            "axes": "YXS" if rgb else "CYX",
            "Channel": {"Name": names},
            "PhysicalSizeX": PIXEL,
            "PhysicalSizeY": PIXEL,
        },
    )


def generate(
    folder, *, seed=SEED, cycle_xy=(13, -9), he_angle=7, he_xy=(8, -5), he_scale=1
):
    """Use the same synthetic tissue for two independent IF renderings and a stain proxy."""
    folder.mkdir()
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:H, :W].astype(np.float32)
    edge = (
        ((xx - 508) / 433) ** 2
        + ((yy - 388) / 309) ** 2
        + 0.08 * np.sin(xx / 41) * np.sin(yy / 31)
    )
    ducts = np.full_like(xx, 99.0)
    for x, y, rx, ry in [
        (335, 236, 82, 43),
        (549, 176, 63, 28),
        (605, 429, 99, 56),
        (362, 522, 52, 39),
        (755, 340, 50, 36),
    ]:
        d = np.sqrt(((xx - x) / rx) ** 2 + ((yy - y) / ry) ** 2)
        ducts = np.minimum(ducts, d)
    tissue = (edge < 1) & (ducts > 0.69)
    bg = cv2.GaussianBlur(tissue.astype(np.float32), (0, 0), 3)
    labels = np.zeros((H, W), np.uint16)
    occupied = np.zeros_like(labels)
    signal = np.zeros((7, H, W), np.float32)
    count = 0
    for x, y in rng.integers([50, 55], [W - 50, H - 55], (6500, 2)).tolist():
        if not tissue[y, x] or occupied[y, x]:
            continue
        count += 1
        axes = (int(rng.integers(5, 9)), int(rng.integers(4, 7)))
        angle = float(rng.uniform(0, 180))
        cv2.circle(occupied, (x, y), 18, 1, -1)
        cv2.ellipse(labels, (x, y), axes, angle, 0, 360, count, -1)
        epithelial = ducts[y, x] < 1.55 or (x < 480 and y > 300 and rng.random() < 0.56)
        immune = not epithelial and rng.random() < 0.48
        cd8 = immune and rng.random() < 0.43
        expressions = [
            1,
            epithelial,
            immune,
            rng.random() < 0.19,
            cd8,
            immune and not cd8 and rng.random() < 0.45,
            not (epithelial or immune),
        ]
        for j, expressed in enumerate(expressions):
            if expressed:
                a, b = axes
                size = (a, b) if j in (0, 3) else (a + 3, b + 3)
                cv2.ellipse(
                    signal[j],
                    (x, y),
                    size,
                    angle,
                    0,
                    360,
                    float(rng.uniform(0.42, 1)),
                    -1 if j in (0, 1, 3) else 3,
                )
    for i, plane in enumerate(signal):
        signal[i] = cv2.GaussianBlur(plane, (0, 0), 1.2)

    def expose(indices):
        data = signal[indices] * 24000 + bg * 500 + rng.normal(150, 75, (4, H, W))
        return np.clip(data, 0, 65535).astype(np.uint16)

    first = expose([0, 1, 2, 3])
    second = expose([0, 4, 5, 6])
    second[0] = (second[0] * 0.83).astype(np.uint16)
    # Known cycle 2 motion. Only the fixture truth uses the inverse.
    shift = np.array([[1.0, 0, cycle_xy[0]], [0, 1, cycle_xy[1]]])
    second = np.stack([cv2.warpAffine(a, shift, (W, H)) for a in second])
    eosin = (
        0.5 * bg
        + 0.35 * signal[1]
        + 0.24 * signal[6]
        + bg * 0.08 * np.sin(xx / 17 + yy / 21)
    )
    od = signal[0, ..., None] * [1.30, 1.54, 0.51] + eosin[..., None] * [
        0.10,
        0.61,
        0.34,
    ]
    color = np.uint8(np.clip(249 * np.exp(-od) + rng.normal(0, 1.4, (H, W, 3)), 0, 255))
    he = cv2.getRotationMatrix2D(((W - 1) / 2, (H - 1) / 2), he_angle, he_scale)
    he[:, 2] += he_xy
    companion = cv2.warpAffine(color, he, (W, H), borderValue=(249, 249, 249))
    write_tiff(folder / "cycle1.ome.tif", first, NAMES[:4])
    write_tiff(folder / "cycle2.ome.tif", second, NAMES[4:])
    write_tiff(folder / "HE.ome.tif", companion, ["H&E"])
    tf.imwrite(folder / "labels.tif", labels, compression="deflate")
    save(
        folder / "regions.geojson",
        dict(
            type="FeatureCollection",
            features=[
                dict(
                    type="Feature",
                    properties={"name": "Test region"},
                    geometry=dict(type="Polygon", coordinates=[RING]),
                )
            ],
        ),
    )
    save(
        folder / "batch.json",
        dict(
            version=1,
            slides=[
                dict(
                    id="OrionDemo",
                    kind="stitched",
                    path="cycle1.ome.tif",
                    options=dict(anchor=0, mask="labels.tif", kind="nuclei"),
                    analysis=dict(mode="quant", measurement=dict(detail=False)),
                    append=[
                        dict(
                            path="cycle2.ome.tif",
                            stitched_input=True,
                            reference_channel=0,
                            moving_anchor=0,
                            reuse=True,
                        )
                    ],
                    story=dict(title="Synthetic two-cycle IF", scale=1),
                )
            ],
        ),
    )
    truth = dict(
        synthetic=True,
        seed=seed,
        objects=count,
        channels=NAMES,
        pixel_um=PIXEL,
        shape_yx=[H, W],
        fixed_to_cycle2_xy=shift.tolist(),
        fixed_to_he_xy=he.tolist(),
        coordinates="Native pixel centers, zero-based. Each 2 by 3 matrix maps [x,y,1].",
    )
    save(folder / "truth.json", truth)
    (folder / "README.md").write_text(GUIDE, encoding="utf8")
    return truth


GUIDE = """# Synthetic two-cycle Orion-style IF and H&E

This entirely simulated same-section example contains no patient data. Both IF images are
four-channel prestitched OME-TIFFs. All three images are 1,024 × 768 pixels at 0.325 µm/px.

1. In Mosaic Prep 1.9, select **Batch → JSON manifest** and open **batch.json**. Use a new output folder outside this example.
2. Open the project at **OrionDemo/append-001/project** in the batch output. Check DNA_1 and DNA_2 with **Review → Registration QC**. Registration should shift cycle 2 left 13 px and down 9 px.
3. Select **Assemble → Pair H&E / IHC**, use DNA_1, choose **HE.ome.tif** and select the same section. Inspect the images and run automatic affine registration.
4. Check the overlay at native scale. A 7° rotation with a translation of +8, −5 px was applied to produce H&E. Inspect **truth.json** for the precise coordinate maps.
5. After review, save a linked comparison story. To test transfers, choose **Use IF analysis**, select **regions.geojson** for an IF-to-companion transfer and verify the direction before exporting.

For manual IF import use **Stitched / Orion** with **cycle1.ome.tif** and **labels.tif** as nuclei. Quantify the current mask.
Append **cycle2.ome.tif** as a stitched image, using DNA_1 as the reference and DNA_2 as the repeated marker. Use automatic registration, adaptive QC and mask reuse.

This exercise tests software consistency on a known transform. Real Orion scans and H&E tissue can differ substantially.
"""


def project(xy, matrix):
    return np.asarray(xy) @ matrix[:, :2].T + matrix[:, 2]


def check(folder, destination):
    truth = read(folder / "truth.json")
    he = np.asarray(truth["fixed_to_he_xy"])
    base = import_stitched(
        folder / "cycle1.ome.tif",
        destination / "first",
        anchor=0,
        mask=folder / "labels.tif",
    )
    analyze(base, dict(mode="quant", measurement=dict(detail=False)))
    second = adaptive.extend(
        base,
        folder / "cycle2.ome.tif",
        destination / "second",
        stitched_input=True,
        moving_anchor=0,
        reference_channel=0,
        reuse=True,
    )
    expected = -np.asarray(truth["fixed_to_cycle2_xy"])[:, 2]
    actual = second.positions[-1][0][::-1]
    cycle_error = float(np.linalg.norm(actual - expected))
    require(cycle_error < 0.5, "Incorrect automatic IF translation")
    require(second.names == NAMES, "Wrong IF channels")
    old, new = current(base), current(second)
    require(
        sha(old / "labels.tif") == sha(new / "labels.tif"),
        "Label file changed across IF cycles",
    )
    before, after = [
        pd.read_csv(p / "cells.csv", float_precision="round_trip") for p in (old, new)
    ]
    pd.testing.assert_frame_equal(before, after[before.columns], check_exact=True)
    ids = np.arange(1, truth["objects"] + 1)
    np.testing.assert_array_equal(after.CellID, ids)
    require(np.isfinite(after[NAMES]).all().all(), "Incomplete IF measurements")
    qc = adaptive.latest(second)
    require(
        qc["reused_channels"] == 4 and qc["measured_channels"] == 4,
        "Unexpected IF reuse",
    )
    companion = folder / "HE.ome.tif"
    pair = paired.inspect_pair(second, companion, 0)
    fit = paired.fit(
        second,
        companion,
        0,
        identity=pair["identity"],
        mode="affine",
        kind="H&E",
        section="same",
    )
    record = read(Path(fit["path"]) / "transform.json")
    probes = np.array(
        [(x, y) for y in range(128, 700, 128) for x in range(128, 1000, 128)]
    )
    err = np.linalg.norm(transform_points(record, project(probes, he)) - probes, axis=1)
    require(err.mean() < 1 and err.max() < 1.5, "Incorrect H&E alignment")
    # Only this generated control gets automated approval using its known transform.
    info = paired.export(
        second,
        fit["id"],
        digest=fit["digest"],
        reviewed=True,
        story=True,
        image=True,
        scale=1,
        channels=list(range(len(NAMES))),
        points=new / "cells.csv",
        rois=folder / "regions.geojson",
        mask=new / "labels.tif",
        inverse=True,
    )
    out = Path(info["path"])
    mapped = out / "mapped"
    pts = pd.read_csv(mapped / "points.csv")
    np.testing.assert_array_equal(pts.CellID, ids)
    columns = ["X_centroid", "Y_centroid"]
    cell_error = np.linalg.norm(
        pts[columns].to_numpy() - project(after[columns], he), axis=1
    )
    require(cell_error.max() < 1.5, "Cell transfer error")
    polygon = read(mapped / "rois.geojson")["features"][0]["geometry"]["coordinates"][0]
    roi_error = np.linalg.norm(polygon - project(RING, he), axis=1)
    require(roi_error.max() < 1, "Region transfer error")
    lab = tf.imread(folder / "labels.tif")
    expected_labels = cv2.warpAffine(lab, he, (W, H), flags=cv2.INTER_NEAREST)
    labels = tf.imread(mapped / "labels.tif")
    np.testing.assert_array_equal(np.unique(labels), np.arange(len(ids) + 1))
    overlap = np.count_nonzero((labels == expected_labels) & (labels > 0))
    dice = 2 * overlap / (np.count_nonzero(expected_labels) + np.count_nonzero(labels))
    require(dice > 0.96, "Label agreement too low")
    require(tf.imread(out / "registered.ome.tif").shape == (H, W, 3), "Bad H&E render")
    text = (out / "paired.html").read_text(encoding="utf8")
    exhibit = json.loads(
        text.split('<script id="payload" type="application/json">')[1].split(
            "</script>"
        )[0]
    )["exhibit"]
    waypoints = exhibit["Stories"][0]["Waypoints"]
    require(
        waypoints[0]["MosaicComparison"]["Group"]
        == waypoints[1]["Group"]
        == "H&E · registered"
        and exhibit["Channels"][-1]["Rendered"],
        "Missing linked H&E group",
    )
    return dict(
        passed=True,
        platform=platform.system(),
        version=VERSION,
        synthetic=True,
        seed=truth["seed"],
        cycles=2,
        channels=len(NAMES),
        objects=len(ids),
        cycle_error_px=cycle_error,
        cycle_translation_xy=actual.tolist(),
        he_mean_error_px=float(err.mean()),
        he_max_error_px=float(err.max()),
        he_matches=fit["matches"],
        he_method=fit["fit"]["method"],
        he_probe_count=len(err),
        cell_ids_preserved=True,
        cell_max_error_px=float(cell_error.max()),
        roi_max_error_px=float(roi_error.max()),
        prior_measurements_exact=True,
        mask_dice=dice,
        linked_story=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument("--package", type=Path)
    args = p.parse_args()
    dest = args.destination.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    folder = dest / "OrionDemo"
    cv2.setNumThreads(1)
    generate(folder)
    result = check(folder, dest)
    if args.package:
        archive = args.package.resolve()
        if archive.is_relative_to(folder):
            raise ValueError("Place the ZIP outside the input directory.")
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(folder.iterdir()):
                z.write(f, f.relative_to(dest).as_posix())
        with zipfile.ZipFile(archive) as z:
            require(z.testzip() is None, "Zip integrity check failed")
        result["package_sha256"] = sha(archive)
        archive.with_suffix(".zip.sha256").write_text(
            result["package_sha256"] + "  " + archive.name + "\n", encoding="ascii"
        )
    save(args.report or dest / "report.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
