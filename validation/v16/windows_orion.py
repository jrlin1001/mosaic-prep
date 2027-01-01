"""Drive the packaged executable on the exact Orion example ZIP to be released."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from validation.v05.windows_exemplar import launch, read, require


def exercise(client, folder, output):
    truth = read(folder / "truth.json")
    require(truth["synthetic"] is True, "Expected synthetic data")
    require(
        b"pairOpen" in client.request("", html=True)
        and b"pairfit" in client.request("followup.js", html=True)
        and b"pairViews" in client.request("followup.css", html=True),
        "Paired review assets missing",
    )
    result = client.job("batchrun", manifest=folder / "batch.json", output=output)[
        "batch"
    ]
    row = result["slides"][0]
    require(
        result["status"] == "complete" and row["status"] == "complete",
        row["error"] or "Batch failed",
    )
    view = client.job("open", path=row["project"], device="cpu")["view"]
    require(
        view["names"] == truth["channels"]
        and view["cells"]["count"] == truth["objects"],
        "Channel or label mismatch",
    )
    require(
        view["cycles"] == [1] * 4 + [2] * 4 and len(view["adaptive"]["cycles"]) == 1,
        "Incomplete adaptive QC",
    )
    project = view["folder"]
    options = dict(channel=0, path=folder / "HE.ome.tif")
    inspect = client.job("pairinspect", folder=project, options=options)["followup"]
    require(
        inspect["moving_pixel"] == inspect["fixed_pixel"] == truth["pixel_um"],
        "Pixel size changed",
    )
    fit = client.job(
        "pairfit",
        folder=project,
        options=dict(
            options,
            identity=inspect["identity"],
            mode="affine",
            section="same",
            kind="H&E",
        ),
    )["followup"]
    ident = dict(id=fit["id"], digest=fit["digest"])
    detail = client.request(
        "pairdetail", dict(ident, folder=project, x=view["w"] // 2, y=view["h"] // 2)
    )
    require(
        detail["rect"][2:] == [512, 512]
        and all(detail[n].startswith("data:image/png") for n in ("fixed", "aligned")),
        "Native pair preview is incomplete",
    )
    loaded = client.job("pairload", folder=project, options={"id": fit["id"]})[
        "followup"
    ]
    require(loaded["digest"] == fit["digest"], "Saved pair changed on reopening")
    base = Path(view["cells"]["path"])
    # This is a synthetic regression, so simulate the operator's reviewed export.
    export = client.job(
        "pairexport",
        folder=project,
        options=dict(
            ident,
            reviewed=True,
            story=True,
            channels=[0, 4],
            scale=1,
            inverse=True,
            points=base / "cells.csv",
            rois=folder / "regions.geojson",
            mask=base / "labels.tif",
        ),
    )["followup"]
    dest = Path(export["path"])
    story = read(dest / "paired.json")
    require(
        story["channels"][:2] == ["DNA_1", "DNA_2"]
        and story["companion"] == "H&E · registered"
        and b"MosaicComparison" in (dest / "paired.html").read_bytes(),
        "Expected linked IF and H&E story",
    )
    require(
        all(
            (dest / "mapped" / f).is_file()
            for f in ["points.csv", "labels.tif", "rois.geojson", "manifest.json"]
        ),
        "Mapped outputs missing",
    )
    return dict(
        batch=result["status"],
        objects=view["cells"]["count"],
        story_channels=story["channels"],
        native_crop=detail["rect"],
        fit_reopened=True,
        review_simulated=True,
        exported=export["files"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--source", action="store_true", help="Run app.py for local development only."
    )
    args = parser.parse_args()
    report = read(args.report)
    with args.demo.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    require(
        digest == report["package_sha256"] and report["passed"],
        "Demo verification failed",
    )
    with TemporaryDirectory(prefix="Orion test ") as tmp:
        root = Path(tmp)
        with ZipFile(args.demo) as data:
            data.extractall(root)
        with launch(root, args.source) as client:
            checks = exercise(client, root / "OrionDemo", root / "New results")
    checks["executable"] = "app.py" if args.source else "Start Mosaic Prep.exe"
    report["application"] = checks
    text = json.dumps(report, indent=2, allow_nan=False)
    args.report.write_text(text + "\n", encoding="utf8")
    print(text)


if __name__ == "__main__":
    main()
