"""Independent paired Cellpose runs at the same four seam intersections."""

import json
import sys
from pathlib import Path

import numpy as np
import tifffile as tf

from source import save
from virtual import VirtualImage

centers = [(1238, 1245), (4953, 1245), (1238, 4980), (4953, 4980)]


def match(a, b):
    # The >0.5 IoU condition gives a one-to-one matching for disjoint instances.
    a = np.unique(a, return_inverse=True)[1].reshape(a.shape).astype("int64")
    b = np.unique(b, return_inverse=True)[1].reshape(b.shape).astype("int64")
    base = int(b.max() + 1)
    valid = (a > 0) & (b > 0)
    keys, n = np.unique(a[valid] * base + b[valid], return_counts=True)
    x, y = np.divmod(keys, base)
    ratios = n / (np.bincount(a.ravel())[x] + np.bincount(b.ravel())[y] - n)
    matched = int((ratios > 0.5).sum())
    return dict(
        objects_a=int(a.max()),
        objects_b=int(b.max()),
        pairs_iou_gt_05=matched,
        dice=float(2 * valid.sum() / max(1, (a > 0).sum() + (b > 0).sum())),
        object_f1=2 * matched / max(1, int(a.max() + b.max())),
    )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        import torch

        torch.set_num_threads(3)
        from cellpose import models

        v = VirtualImage("eight")
        image = tf.memmap("stock/original.ome.tif", mode="r")
        print(image.shape, flush=True)
        net = models.CellposeModel(gpu=False, model_type="nuclei")
        # Same clipping values for each paired comparison, calculated once from the virtual DNA.
        arr = []
        for y in range(0, v.h, 1536):
            for x in range(0, v.w, 1536):
                arr.append(
                    v.read(0, x, y, min(1536, v.w - x), min(1536, v.h - y))[::8, ::8]
                    .copy()
                    .ravel()
                )
        lo, hi = np.percentile(np.concatenate(arr), [1, 99.8])
        for i, (cx, cy) in enumerate(centers):
            x, y = cx - 256, cy - 256
            a = v.read(0, x, y, 512, 512)
            b = image[0, y : y + 512, x : x + 512].copy()

            def infer(u):
                img = np.clip((u.astype("float32") - lo) / (hi - lo), 0, 1)
                m = net.eval(
                    img,
                    normalize=False,
                    channels=[0, 0],
                    diameter=17,
                    flow_threshold=0.4,
                    cellprob_threshold=0,
                    min_size=15,
                    batch_size=8,
                )[0]
                return m

            am, bm = infer(a), infer(b)
            np.savez_compressed(
                f"crop{i}.npz",
                virtual=a,
                original=b,
                virtual_mask=am,
                original_mask=bm,
                limits=[lo, hi],
            )
            print(i, match(am, bm), flush=True)
    else:
        canvas = tf.memmap("eight/analysis/labels.tif", mode="r")
        rows = []
        for i, (cx, cy) in enumerate(centers):
            d = np.load(f"crop{i}.npz")
            full = canvas[cy - 256 : cy + 256, cx - 256 : cx + 256]
            assert np.allclose(
                json.loads(Path("eight/analysis/segmentation.json").read_text())[
                    "normalization"
                ][0],
                d["limits"],
            )
            rows.append(
                dict(
                    center_xy=[cx, cy],
                    compare_renderers=match(d["virtual_mask"], d["original_mask"]),
                    compare_tiling=match(d["virtual_mask"], full),
                )
            )
        save("crops.json", rows)
        print(rows)
