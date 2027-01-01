"""Exercise the extracted Windows executable with complete Exemplar-002 cycles 9 and 10.

Run from the bundle: runtime\\python.exe -I app\\validation\\v05\\windows_exemplar.py --cellpose
For development only, use --source to launch app.py instead of testing the executable.
The temporary label plane is a deterministic measurement control. The independent
--cellpose check runs the nuclei network on a separate 512 x 512 field of tissue.
"""

import argparse
import csv
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
import tifffile as tf
from scipy import ndimage

APP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP))
from get_example import digest, download


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def prepare(work, cache):
    preserve = cache is not None
    cache = cache or work / "cache"
    manifest = read(APP / "exemplar-002-sha256.json")
    entries = [
        (key, sha)
        for key, sha in manifest.items()
        if key == "markers.csv" or "cycle-09" in key or "cycle-10" in key
    ]
    require(len(entries) == 7, "Unexpected input manifest")
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda item: download(cache, item), entries))
    with (cache / "markers.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    for cycle in (9, 10):
        folder = work / str(cycle)
        folder.mkdir()
        for key, _ in entries:
            if f"cycle-{cycle:02}" in key:
                (folder / key).parent.mkdir(exist_ok=True)
                if preserve:
                    shutil.copyfile(cache / key, folder / key)
                else:
                    (cache / key).replace(folder / key)
        with (folder / "markers.csv").open("w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(rows[0])
            writer.writerows(r for r in rows[1:] if int(r[1]) == cycle)


class Client:
    def __init__(self, url):
        parsed = urlsplit(url)
        require(
            parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port,
            "Expected a local session URL",
        )
        self.url = url
        self.origin = "http://" + parsed.netloc
        self.local = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, route, payload=None, html=False):
        body = None if payload is None else json.dumps(payload, default=str).encode()
        req = urllib.request.Request(
            self.url + route,
            body,
            headers={"Origin": self.origin, "Content-Type": "application/json"},
        )
        with self.local.open(req, timeout=120) as response:
            if html:
                return response.read()
            obj = json.load(response)
        if obj.get("failure"):
            raise RuntimeError(obj["failure"])
        return obj

    def job(self, name, **options):
        print("Prep", name, flush=True)
        self.request(name, options)
        start = time.monotonic()
        while time.monotonic() - start < 600:
            status = self.request("status", {})
            if not status["running"]:
                require(not status["error"], status["error"])
                return status
            time.sleep(0.4)
        raise TimeoutError(name)


@contextmanager
def launch(work, source):
    if source:
        cmd = [sys.executable, str(APP / "app.py")]
    else:
        cmd = [str(APP.parent / "Start Mosaic Prep.exe")]
    # Never emit the local capability URL to Actions or to the report.
    log = work / "private.log"
    with log.open("wb") as out:
        p = subprocess.Popen(cmd + ["--no-browser"], cwd=work, stdout=out)
    try:
        start = time.monotonic()
        while time.monotonic() - start < 120:
            require(p.poll() is None, "Prep exited during startup")
            for line in log.read_bytes().splitlines():
                if line.startswith(b"http://127.0.0.1:") and line.endswith(b"/"):
                    client = Client(line.decode("ascii"))
                    require(
                        b"v2.0.0-beta.1" in client.request("", html=True)
                        and all(
                            client.request(asset, html=True)
                            for asset in (
                                "desk.js",
                                "qcdesk.js",
                                "importdesk.js",
                                "pairview.js",
                                "400Regular.woff",
                                "700Bold.woff",
                            )
                        ),
                        "Prep UI missing",
                    )
                    require(
                        b"qcpreview" in client.request("qc.js", html=True),
                        "QC controls missing",
                    )
                    require(
                        b"#qMap" in client.request("qc.css", html=True),
                        "QC stylesheet missing",
                    )
                    require(
                        b"batchrun" in client.request("batch.js", html=True),
                        "Batch controls missing",
                    )
                    yield client
                    return
            time.sleep(0.25)
        raise TimeoutError("No Prep startup address in stdout")
    finally:
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(p.pid), "/T", "/F"], check=False
                )
            else:
                p.terminate()
        p.wait(timeout=30)
        log.unlink(missing_ok=True)


def control(image, path):
    # Connected bright regions exercise label preservation and grouped reductions.
    dna = tf.imread(image, key=0)
    threshold = np.percentile(dna[::4, ::4], 96)
    regions, n = ndimage.label(dna > threshold)
    areas = np.bincount(regions.ravel(), minlength=n + 1)
    keep = (areas >= 25) & (areas <= 400)
    keep[0] = False
    require(keep.sum() > 200, "Too few test regions")
    mapping = np.where(keep, np.cumsum(keep), 0).astype(np.uint32)
    tf.imwrite(path, mapping[regions], photometric="minisblack")
    return int(keep.sum())


def verify_means(base, combined, mask, table, names):
    labels = tf.imread(mask)
    counts = np.bincount(labels.ravel())[1:]
    np.testing.assert_array_equal(counts, table["Area"])
    with tf.TiffFile(base) as old, tf.TiffFile(combined) as new:
        require(
            new.series[0].shape == (8, *labels.shape), "Unexpected combined image shape"
        )
        for i, name in enumerate(names):
            plane = new.pages[i].asarray()
            if i < 4:
                np.testing.assert_array_equal(plane, old.pages[i].asarray())
            means = np.bincount(labels.ravel(), weights=plane.ravel())[1:] / counts
            np.testing.assert_array_equal(means, table[name])


def check_adaptive(client, view, table, extra):
    """Check the QC report and compare every review value to the unfiltered table."""
    summary = view["adaptive"]
    prior_channels = len(view["names"]) - len(extra)
    cycle_number = view["cycles"][-1]
    require(
        summary
        and summary == client.request("adaptive/summary.json")
        and len(summary["cycles"]) == 1
        and summary["reused_channels"] == prior_channels
        and summary["measured_channels"] == len(extra)
        and summary["review_table"] == "cells_review.csv",
        "Missing or inconsistent adaptive report",
    )
    require(
        b"cells_review.csv" in client.request("adaptive/index.html", html=True),
        "Missing adaptive review link",
    )
    record = summary["cycles"][0]
    root = Path(view["folder"]) / "adaptive"
    cycle = root / f"cycle-{cycle_number:03d}"
    require(
        record["cycle"] == cycle_number
        and record["reference"] == 0
        and record["moving"] == prior_channels
        and record["marker"] == extra[0]
        and record["fields"] == 30
        and record["reference_samples"] > 0
        and sum(record["cell_counts"].values()) == len(table)
        and record["mask_sha256"] == digest(Path(view["cells"]["path"]) / "labels.tif"),
        "Adaptive cycle, mask or field mismatch",
    )
    for filename, expected in record["files"].items():
        require(digest(cycle / filename) == expected, "QC file changed")
    flags = pd.read_csv(cycle / "tissue" / "cells.csv")
    review = pd.read_csv(root / "cells_review.csv", float_precision="round_trip")
    np.testing.assert_array_equal(flags["CellID"], table["CellID"])
    np.testing.assert_array_equal(review[record["status_column"]], flags["status"])
    exclude = flags["status"].isin(["candidate", "uncovered"])
    expected = table.copy()
    expected.loc[exclude, extra] = np.nan
    pd.testing.assert_frame_equal(
        review[table.columns], expected, check_exact=True, check_dtype=False
    )
    require(
        summary["blanked_values"] == int(exclude.sum()) * len(extra),
        "Incorrect review exclusions",
    )
    return dict(
        fields=record["fields"],
        fractions=record["fractions"],
        cell_counts=record["cell_counts"],
        blanked_values=summary["blanked_values"],
    )


def exercise(client, work, cellpose):
    before = ["DNA_9", "CD4", "KERATIN", "CD14"]
    extra = ["DNA_10", "IBA1", "CD1B", "CD8A"]
    result = {
        "dataset": "MCMICRO Exemplar-002",
        "cycles": [9, 10],
        "checked_input_hashes": 7,
    }
    for n, names in [(9, before), (10, extra)]:
        info = client.request("inspect", {"path": work / str(n)})
        require(
            info["names"] == names and info["fields"] == [30] and info["supplied"],
            "Unexpected channels or tile count",
        )
    raw = client.job(
        "build",
        path=work / "9",
        output=work,
        settings={"correction": "supplied", "workers": 2},
    )["view"]
    base = Path(client.job("ome", folder=raw["folder"])["ome"])
    # Remove all cycle 9 files recorded in the raw project before importing its TIFF.
    shutil.rmtree(work / "9")
    mask = work / "control.tif"
    count = control(base, mask)
    imported = client.job(
        "stitched", path=base, output=work, options={"mask": mask, "kind": "nuclei"}
    )["view"]
    require(
        imported["stitched"] and imported["names"] == before,
        "Failed to open stitched image",
    )
    if cellpose:
        trial = client.job(
            "preview",
            folder=imported["folder"],
            point=[imported["w"] * 3 // 4, imported["h"] // 4],
            segmentation={
                "channel": 0,
                "model": "nuclei",
                "device": "cpu",
                "diameter": 17,
            },
        )["trial"]
        require(
            trial["objects"] > 0 and trial["rect"][2:] == [512, 512],
            "Cellpose crop was empty",
        )
        result["cellpose_preview"] = {
            "rect_xywh": trial["rect"],
            "objects": trial["objects"],
        }
        comparison = client.job(
            "compare",
            folder=imported["folder"],
            points=[[imported["w"] * 3 // 4, imported["h"] // 4]],
            candidates=[
                dict(model="watershed", channel=0, expansion=r) for r in [0, 4]
            ],
        )["comparison"]["regions"][0]
        a, b = comparison["results"]
        require(
            a["objects"] == b["objects"] > 0
            and a["coverage"] < b["coverage"]
            and not a["error"]
            and not b["error"],
            "Watershed or expansion failed",
        )
        result["watershed_preview"] = {
            "objects": a["objects"],
            "coverage": a["coverage"],
            "expanded_coverage": b["coverage"],
        }
    prior = client.job(
        "analyze",
        folder=imported["folder"],
        mode="quant",
        measurement={"workers": 2, "detail": False},
    )["view"]
    view = client.job(
        "append",
        folder=prior["folder"],
        path=work / "10",
        reuse=True,
        adaptive=True,
        names=extra,
        options={"correction": "supplied"},
    )["view"]
    require(
        view["names"] == before + extra
        and view["cycles"] == [1] * 4 + [2] * 4
        and view["cells"]["count"] == count,
        "Appended dataset inconsistent",
    )
    project = read(Path(view["folder"]) / "project.json")
    require(
        len(project["sources"]) == 4
        and all("cycle-09" not in s for s in project["sources"]),
        "Unexpected source dependencies",
    )
    audit = project["alignment"][1]
    require(
        len(audit["ncc"]) == 30 and not audit["estimated"],
        "Some fields could not be matched directly",
    )
    device = client.request("hardware", {})
    require(not device["cuda"], "Expected CPU runtime")
    pair = dict(folder=view["folder"], reference=0, moving=4)
    preview = client.request(
        "qcpreview", dict(pair, point=[view["w"] // 2, view["h"] // 2])
    )
    require(
        preview["scale"] == 1 and len(preview["moving"]) > 100, "Missing QC overlay"
    )
    qc = client.job("qcscan", **pair)["qc"]
    require(
        qc["editable"] and len(qc["rows"]) == 30 and Path(qc["csv"]).is_file(),
        "QC scan incomplete",
    )
    result["registration_qc"] = dict(
        regions=len(qc["rows"]),
        median_shift_px=qc["median_shift"],
        flagged=qc["flagged"],
    )
    original = Path(prior["cells"]["path"])
    current = Path(view["cells"]["path"])
    require(
        digest(original / "labels.tif") == digest(current / "labels.tif"),
        "Labels changed",
    )
    measurements = read(current / "measurements.json")
    require(
        measurements["reused_channels"] == 4 and measurements["measured_channels"] == 4,
        "Expected four new columns",
    )
    old = pd.read_csv(original / "cells.csv", float_precision="round_trip")
    table = pd.read_csv(current / "cells.csv", float_precision="round_trip")
    pd.testing.assert_frame_equal(old, table[old.columns], check_exact=True)
    result["adaptive"] = check_adaptive(client, view, table, extra)
    report = client.job("imageqc", folder=view["folder"], grid=2, size=128)["imageqc"]
    require(
        report["sampled_windows"] == 4
        and b"html" in client.request(report["url"], html=True),
        "Image QC unavailable",
    )
    result["image_qc_windows"] = report["sampled_windows"]
    combined = client.job("ome", folder=view["folder"])["ome"]
    verify_means(base, combined, current / "labels.tif", table, view["names"])
    review = client.job(
        "review",
        folder=view["folder"],
        scale=4,
        channels=list(range(8)),
        title="Exemplar-002",
    )["review"]
    data = Client(review["url"])
    require(b"Mosaic Data" in data.request("", html=True), "Data UI missing")
    cfg = data.request("config")
    require(
        set(cfg["inputs"]) == {"table", "story", "nuclei"}
        and cfg["bounds"] == [0, 0, view["w"], view["h"]]
        and cfg["idColumn"] == "CellID"
        and cfg["writableCsv"],
        "Unexpected Data configuration",
    )
    copy = Path(review["path"]) / "cells.csv"
    require(
        not copy.samefile(current / "cells.csv")
        and not copy.samefile(Path(view["folder"]) / "adaptive" / "cells_review.csv")
        and digest(copy)
        == digest(Path(view["folder"]) / "adaptive" / "cells_review.csv")
        and review["table_mode"] == "qc",
        "Data review copy incorrect",
    )
    result.update(
        shape_yx=project["shape"],
        channels=view["names"],
        direct_matches=len(audit["ncc"]),
        minimum_correlation=min(audit["ncc"]),
        control_regions=count,
        means_checked=8 * count,
        unchanged_channels=4,
        review_api_version=data.request("version")["version"],
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Optional verified download cache")
    parser.add_argument("--report", type=Path, default=Path("exemplar.json"))
    parser.add_argument("--source", action="store_true")
    parser.add_argument("--cellpose", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="Prep test ") as folder:
        work = Path(folder).resolve()
        prepare(work, args.cache)
        with launch(work, args.source) as client:
            result = exercise(client, work, args.cellpose)
    result.update(
        platform=platform.platform(),
        executable="app.py" if args.source else "Start Mosaic Prep.exe",
    )
    summary = json.dumps(result, indent=2)
    args.report.write_text(summary + "\n", encoding="utf8")
    print(summary)


if __name__ == "__main__":
    main()
