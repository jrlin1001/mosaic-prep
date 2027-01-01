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
        self.names = pd.read_csv("source/markers.csv")["marker_name"].tolist()
        _, self.h, self.w = self.image.shape

    def read(self, ch, x, y, w, h):
        return self.image[ch, y : y + h, x : x + w]


def stage(task):
    import tifffile as tf

    from quant import measure
    from virtual import VirtualImage

    if task == "virtual_quant":
        v = VirtualImage("virtual")
        df = measure(v, tf.memmap("analysis/labels.tif", mode="r"), workers=2)
        df.to_csv("virtual.csv", index=False)
    if task == "same":
        df = measure(Disk(), tf.memmap("analysis/labels.tif", mode="r"), workers=2)
        df.to_csv("stock/reducer.csv", index=False)
    if task == "summary":
        import numpy as np
        import pandas as pd
        from segment import sha

        c = VirtualImage("virtual")
        results = {}

        def read(p):
            return pd.read_csv(p, float_precision="round_trip")

        fresh = read("virtual.csv")
        baseline = read("stock/original_labels.csv")
        reducer = read("stock/reducer.csv")
        assert (
            fresh.columns.tolist()
            == baseline.columns.tolist()
            == reducer.columns.tolist()
        )
        seg = json.loads(Path("analysis/segmentation.json").read_text())
        assert sha(Path("analysis/labels.tif")) == seg["mask_sha256"]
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
            mask_unchanged=True,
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

        for n in ("prep_setup", "virtual_quant", "stock_setup", "mcquant", "same"):
            results[n] = json.loads(Path(n + ".json").read_text())
        results["stock"] = json.loads(Path("stock/stock.json").read_text())
        results["virtual_project_bytes"] = Path("virtual/project.json").stat().st_size
        results["shape_yx"] = [c.h, c.w]
        results["prep_seconds"] = sum(
            results[n]["elapsed_seconds"] for n in ("prep_setup", "virtual_quant")
        )
        results["upstream_seconds"] = sum(
            results[n]["elapsed_seconds"] for n in ("stock_setup", "mcquant")
        )
        results["segmentation"] = {
            k: seg[k]
            for k in (
                "model",
                "version",
                "count",
                "mask_sha256",
                "diameter_px",
                "device",
                "seconds",
            )
            if k in seg
        }
        save("comparison.json", results)
        print(results)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        tasks = {
            "prep_setup": [
                BASE.parents[1] / "project.py",
                "source",
                "virtual",
                "supplied",
                "--workers",
                "2",
            ],
            "segment": [BASE.parents[1] / "segment.py", "virtual", "analysis"],
            "virtual_quant": [__file__, "virtual_quant"],
            "stock_setup": [BASE / "stock.py", "source", "stock"],
            "mcquant": [
                "-m",
                "mcquant.cli",
                "--image",
                "stock/original.ome.tif",
                "--output",
                "stock",
                "--channel_names",
                "source/markers.csv",
                "--masks",
                "analysis/labels.tif",
            ],
            "same": [__file__, "same"],
            "summary": [__file__, "summary"],
        }
        for name in sys.argv[2:] or tasks:
            timed(name, tasks[name])
    else:
        stage(sys.argv[1])
