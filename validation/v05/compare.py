"""Compare Exemplar-002 v0.5 to the saved v0.4 run. Paths relative to test root."""

import json
from pathlib import Path
import numpy as np
import pandas as pd
import tifffile as tf
from source import save
from virtual import VirtualImage
from workflow import current
from segment import sha


def read(f):
    return pd.read_csv(f, float_precision="round_trip")


old = Path("Exemplar-002_v0.4.0")
v = VirtualImage("Extended")
run = current(v)
assert not Path("exemplar-002").exists()
assert not any(
    "cycle-0" + str(i) in path for path in v.meta["sources"] for i in range(1, 9)
)
assert len(v.names) == 40 and len(v.meta["sources"]) == 7
before = read(old / "cycles_01-08.csv")
after = read(run / "cells.csv")
all10 = read(old / "cells.csv")
assert len(after) == 43175
assert np.array_equal(before.to_numpy(), after[before.columns].to_numpy())
assert np.array_equal(after.CellID, all10.CellID)
mask = tf.memmap(run / "labels.tif", mode="r")
assert np.array_equal(mask, tf.memmap(old / "labels.tif", mode="r"))
results = dict(
    sources=[Path(x).name for x in v.meta["sources"]],
    native_shape=[v.h, v.w],
    objects=len(after),
    old_channels_retained=32,
    identical_original_columns=len(before.columns),
    same_label_pixels=True,
)
rows = []
for j, (audit, orig) in enumerate(
    zip(
        v.meta["alignment"][1:],
        json.loads((old / "upstream_positions_yx.json").read_text())[8:],
    ),
    9,
):
    for i, (pos, ref, score) in enumerate(
        zip(audit["positions_yx"], orig, audit["ncc"])
    ):
        rows.append(
            dict(
                cycle=j,
                field=i + 1,
                y=pos[0],
                x=pos[1],
                ashlar_y=ref[0],
                ashlar_x=ref[1],
                delta_px=np.linalg.norm(np.subtract(pos, ref)),
                ncc=score,
                estimated=i in audit["estimated"],
            )
        )
df = pd.DataFrame(rows)
df.to_csv("registration.csv", index=False)
assert len(df) == 60
results.update(
    estimated=int(df.estimated.sum()),
    ncc_min=df.ncc.min(),
    delta_px_median=df.delta_px.median(),
    delta_px_p95=df.delta_px.quantile(0.95),
    delta_px_max=df.delta_px.max(),
)
rows = []
for k in v.names[32:]:
    d = abs(after[k] - all10[k])
    rows.append(
        dict(
            marker=k,
            pearson=after[k].corr(all10[k]),
            mean_abs_diff=d.mean(),
            median_abs_diff=d.median(),
            p95_abs_diff=d.quantile(0.95),
            max_abs_diff=d.max(),
        )
    )
cor = pd.DataFrame(rows)
cor.to_csv("measurements.csv", index=False)
results.update(
    pearson_min=cor.pearson.min(),
    pearson_max=cor.pearson.max(),
    registration_and_setup_seconds=v.meta["seconds"],
    quant_seconds=json.loads((run / "measurements.json").read_text())["seconds"],
)
print(results, flush=True)
save("validation.json", results)
if Path("Combined.ome.tif").exists():
    with tf.TiffFile("Combined.ome.tif") as f, tf.TiffFile("base.ome.tif") as base:
        assert f.series[0].shape == (40, v.h, v.w)
        counts = np.bincount(mask.ravel())[1:]
        for i, name in enumerate(v.names):
            x = f.pages[i].asarray(maxworkers=2)
            if i < 32:
                assert np.array_equal(base.pages[i].asarray(maxworkers=2), x)
            measured = np.bincount(mask.ravel(), weights=x.ravel())[1:] / counts
            assert np.array_equal(measured, after[name].values), name
            print(i + 1, name, flush=True)
    results.update(
        export_original_channels_pixel_identical=32,
        independent_means_exact=40 * len(after),
        base_sha256=sha("base.ome.tif"),
        combined_sha256=sha("Combined.ome.tif"),
    )
    save("validation.json", results)
