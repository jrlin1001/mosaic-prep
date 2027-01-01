"""Fresh-process timing harness. Run from the experiment root, see README."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

from source import save

BASE = Path(__file__).resolve().parent
root = Path.cwd()


def timed(name, args):
    t = time.perf_counter()
    env = dict(os.environ)
    env.update(
        PYTHONPATH=os.pathsep.join(
            [str(root / "reference"), str(BASE.parents[1]), env.get("PYTHONPATH", "")]
        ),
        MKL_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
    )
    with (root / (name + ".log")).open("w") as f:
        p = subprocess.Popen(
            [sys.executable, "-u", *map(str, args)],
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
        )
        proc = psutil.Process(p.pid)
        peak = 0
        while p.poll() is None:
            try:
                peak = max(peak, proc.memory_info().rss)
            except psutil.NoSuchProcess:
                break
            time.sleep(0.05)
        if p.wait():
            raise RuntimeError("Check " + name + ".log")
    result = dict(
        elapsed_seconds=round(time.perf_counter() - t, 3),
        peak_rss_MiB=round(peak / 2**20, 1),
    )
    print(name, result, flush=True)
    save(name + ".json", result)


class Disk:
    def __init__(self):
        import pandas as pd
        import tifffile as tf

        self.image = tf.memmap("stock/original.ome.tif", mode="r")
        self.names = pd.read_csv("exemplar-002/markers.csv")["marker_name"].tolist()
        _, self.h, self.w = self.image.shape

    def read(self, ch, x, y, w, h):
        return self.image[ch, y : y + h, x : x + w]


def stage(task):
    import tifffile as tf

    from quant import measure, quantify
    from virtual import VirtualImage
    from workflow import append, copy_mask, current, publish

    if task == "initial":
        v = VirtualImage("eight")
        # A staged inference run may have finished before the final seam filter.
        # This step is idempotent for masks prepared by the packaged segmenter.
        from segment import finish_mask, sha

        segfile = v.folder / "analysis" / "segmentation.json"
        seg = json.loads(segfile.read_text())
        if "removed_after_merge" not in seg:
            path = segfile.parent / "labels.tif"
            if sha(path) != seg["mask_sha256"]:
                raise ValueError("Raw label file changed")
            start = time.perf_counter()
            kept = finish_mask(path, seg["min_size"])
            seg.update(
                removed_after_merge=seg["count"] - kept,
                count=kept,
                mask_sha256=sha(path),
            )
            seg["seconds"] = round(seg["seconds"] + time.perf_counter() - start, 3)
            save(segfile, seg)
        out = v.folder / "Cells-First"
        if not out.exists():
            copy_mask(v.folder / "analysis", out)
        quantify(v, out, workers=2)
        publish(v, out)
    if task == "incremental":
        v = VirtualImage("eight")
        append(v, "last2", "extended")
    if task == "fresh":
        v = VirtualImage("ten")
        out = v.folder / "Cells-Full"
        if not out.exists():
            copy_mask(Path("eight/analysis"), out)
        quantify(v, out, workers=2)
        publish(v, out)
    if task == "same":
        data = measure(
            Disk(), tf.memmap("eight/analysis/labels.tif", mode="r"), workers=2
        )
        data.to_csv("stock/reducer.csv", index=False)
    if task == "summary":
        import numpy as np
        import pandas as pd

        a, b, c = [VirtualImage(d) for d in ("eight", "extended", "ten")]
        results = {}

        def read(p):
            return pd.read_csv(p, float_precision="round_trip")

        def table(v):
            return read(current(v) / "cells.csv")

        first, extended, fresh = map(table, (a, b, c))
        baseline = read("stock/original_labels.csv")
        reducer = read("stock/reducer.csv")
        assert (
            fresh.columns.tolist()
            == extended.columns.tolist()
            == baseline.columns.tolist()
            == reducer.columns.tolist()
        )
        assert first.equals(extended[first.columns])
        assert extended.equals(fresh)
        seg = json.loads(Path("eight/analysis/segmentation.json").read_text())
        from segment import sha

        for v in (a, b, c):
            assert sha(current(v) / "labels.tif") == seg["mask_sha256"]
        assert np.array_equal(np.array(b.positions), np.array(c.positions))
        original_positions = np.array(
            json.loads(Path("stock/positions.json").read_text())
        )
        results["max_ashlar_position_error_px"] = float(
            np.max(np.abs(original_positions - np.array(c.positions)))
        )
        results["max_same_pixels_abs_error"] = float(
            np.max(np.abs(reducer.to_numpy() - baseline.to_numpy()))
        )
        assert np.allclose(reducer, baseline, rtol=1e-12, atol=1e-10)
        assert np.allclose(fresh.drop(columns=c.names), baseline.drop(columns=c.names))
        results.update(
            count=len(fresh),
            intensities=len(fresh) * len(c.names),
            old_markers_preserved=len(a.names),
            added=len(c.names) - len(a.names),
            all_appended_equal_fresh=True,
            mask_unchanged=True,
            earlier_columns_preserved=True,
        )
        stats = []
        for name in c.names:
            x = fresh[name].to_numpy()
            y = baseline[name].to_numpy()
            d = np.abs(x - y)
            stats.append(
                dict(
                    marker=name,
                    pearson=np.corrcoef(x, y)[0, 1],
                    mean_absolute_error=d.mean(),
                    median_absolute_error=np.median(d),
                    p95_absolute_error=np.percentile(d, 95),
                    mean_virtual=x.mean(),
                    mean_ashlar=y.mean(),
                    normalized_mae=d.mean() / max(y.mean(), 1e-12),
                )
            )
        df = pd.DataFrame(stats)
        df.to_csv("per_marker.csv", index=False)
        results.update(
            pearson_median=df.pearson.median(),
            pearson_min=df.pearson.min(),
            pearson_max=df.pearson.max(),
            least_correlated=stats[df.pearson.idxmin()]["marker"],
            normalized_mae_median=df.normalized_mae.median(),
        )
        for n in ("initial", "incremental", "fresh", "original", "same"):
            results[n] = json.loads(Path(n + ".json").read_text())
        results["registration_s"] = {
            k: VirtualImage(k).meta["seconds"]
            for k in ["eight", "appended", "extended", "ten"]
        }
        results["stock"] = json.loads(Path("stock/stock.json").read_text())
        results["segmentation"] = seg
        save("comparison.json", results)
        print(results)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        for task in sys.argv[2:] or [
            "initial",
            "incremental",
            "fresh",
            "original",
            "same",
        ]:
            if task == "original":
                timed(
                    "original",
                    [
                        "-m",
                        "mcquant.cli",
                        "--image",
                        "stock/original.ome.tif",
                        "--output",
                        "stock",
                        "--channel_names",
                        "exemplar-002/markers.csv",
                        "--masks",
                        "eight/analysis/labels.tif",
                    ],
                )
            else:
                timed(task, [__file__, task])
    else:
        stage(sys.argv[1])
