"""Launch a local Mosaic Data session with an independent working CSV."""

import argparse
import json
import shutil
import sys
import threading
import webbrowser
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import pandas as pd

from segment import sha
from source import save
from story import make_story
from virtual import VirtualImage
from workflow import current, key

# Keep Data as a separate application, including its own local token and API.
sys.path.insert(0, str(Path(__file__).resolve().parent / "mosaic_data"))
try:
    from bridge import LocalServer
finally:
    sys.path.pop(0)


TABLE_MODES = ("auto", "qc", "measured")


def _quality(v, mode):
    if mode not in TABLE_MODES:
        raise ValueError("Select auto, qc or measured for the review table.")
    if mode == "measured" or (mode == "auto" and not (v.folder / "adaptive").exists()):
        return None
    import adaptive

    report = adaptive.latest(v)
    if (
        not report
        or not report.get("cycles")
        or report.get("review_table") != "cells_review.csv"
    ):
        raise ValueError(
            "Adaptive QC is missing, incomplete or stale. Refresh adaptive QC or "
            "explicitly choose the measured table to review all measurements."
        )
    return report


def _verify_tables(v, raw, copy, info, report):
    """Reconstruct each QC row from the measured table and independent cycle flags."""
    import adaptive
    from tissue_loss import STATES

    counts = dict.fromkeys(v.names, 0)
    rows = 0
    flags = {}
    with ExitStack() as stack:

        def read(path, usecols=None):
            return stack.enter_context(
                pd.read_csv(
                    path,
                    chunksize=8192,
                    usecols=usecols,
                    float_precision="round_trip",
                    keep_default_na=False,
                    na_values=[""],
                )
            )

        readers = [read(raw if report else copy)]
        if report:
            readers.append(read(copy))
            for record in report["cycles"]:
                j = record["cycle"] - 1
                ref, mov = record["reference"], record["moving"]
                name = record["status_column"]
                path = (
                    adaptive._group_dir(v.folder / "adaptive", j)
                    / "tissue"
                    / "cells.csv"
                )
                if (
                    j <= 0
                    or not 0 <= mov < len(v.names)
                    or not 0 <= ref < len(v.names)
                    or v.channels[mov][0] != j
                    or v.channels[ref][0] == j
                    or record["marker"] != v.names[mov]
                    or record["signature"] != adaptive._signature(v, ref, mov)
                    or record["mask_sha256"] != info["mask_sha256"]
                    or name in flags
                    or not name.startswith(f"QC_cycle_{j + 1:03d}")
                    or not path.is_file()
                    or sha(path) != record["files"]["tissue/cells.csv"]
                ):
                    raise ValueError(
                        "Adaptive QC cycle metadata or cell flags changed."
                    )
                markers = [v.names[i] for i in adaptive._cycle_indices(v, j)]
                flags[name] = (markers, dict.fromkeys(STATES, 0))
                readers.append(read(path, ["CellID", "status"]))

        for expected, *tables in zip(*readers, strict=True):
            ids = np.arange(rows + 1, rows + len(expected) + 1)
            if (
                not np.array_equal(expected["CellID"], ids)
                or not np.isfinite(expected[v.names].to_numpy(float)).all()
            ):
                raise ValueError("Invalid measured CellIDs or marker values.")
            rows += len(expected)
            if report:
                actual, *cycles = tables
                for (name, (markers, totals)), cells in zip(
                    flags.items(), cycles, strict=True
                ):
                    status = cells["status"]
                    if (
                        name in expected
                        or not np.array_equal(cells["CellID"], ids)
                        or not status.isin(STATES).all()
                    ):
                        raise ValueError(
                            "Adaptive QC statuses do not match the measured CellIDs."
                        )
                    for state, n in status.value_counts().items():
                        totals[state] += int(n)
                    expected[name] = status
                    expected.loc[status.isin(["candidate", "uncovered"]), markers] = (
                        np.nan
                    )
                if not expected.equals(actual):
                    raise ValueError(
                        "Adaptive QC table differs from measurements and cycle flags."
                    )
            for marker, n in expected[v.names].count().items():
                counts[marker] += int(n)
    if rows != info["objects"]:
        raise ValueError("Measured CellID count differs from the mask.")
    blanks = rows * len(counts) - sum(counts.values())
    if report and (
        blanks != report["blanked_values"]
        or any(
            flags[r["status_column"]][1] != r["cell_counts"] for r in report["cycles"]
        )
    ):
        raise ValueError("Adaptive QC counts differ from the cycle report.")
    return {
        "valid_counts": counts,
        "blanked_values": blanks,
        "status_columns": list(flags),
    }


def _transfer(v, run, folder, seg, info, table_mode):
    report = _quality(v, table_mode)
    raw = run / "cells.csv"
    copy = folder / "cells.csv"
    mask = folder / "labels.tif"
    shutil.copyfile(run / "labels.tif", mask)
    if (
        sha(mask) != info["mask_sha256"]
        or seg["mask_sha256"] != info["mask_sha256"]
        or info["channels"] != v.names
        or info["objects"] != seg["count"]
    ):
        raise ValueError("Mask or measurement metadata changed since quantification.")
    if report:
        if (
            report["mask_sha256"] != info["mask_sha256"]
            or sha(raw) != info["table_sha256"]
            or report.get("measured_sha256", info["table_sha256"])
            != info["table_sha256"]
        ):
            raise ValueError("Adaptive QC does not match the measured table or mask.")
        shutil.copyfile(v.folder / "adaptive" / report["review_table"], copy)
        digest = sha(copy)
        # v0.9 and v1.0 do not store a review digest. Check every row in all versions.
        if report.get("review_sha256", digest) != digest:
            raise ValueError("Adaptive QC table changed since assessment.")
    else:
        shutil.copyfile(raw, copy)
        digest = sha(copy)
        if digest != info["table_sha256"]:
            raise ValueError("Analysis files changed since quantification.")
    stats = _verify_tables(v, raw, copy, info, report)
    return dict(
        run=run.name,
        mask_sha256=info["mask_sha256"],
        measured_sha256=info["table_sha256"],
        table_sha256=digest,
        table_mode="qc" if report else "measured",
        **stats,
    )


def prepare(
    v,
    scale=4,
    channels=None,
    title=None,
    log=print,
    native=False,
    table_mode="auto",
    *,
    inherit_columns=False,
    compression="fast",
):
    v.verify()
    run = current(v)
    if not run or not (run / "measurements.json").exists():
        raise ValueError("Quantify the mask before opening Mosaic Data.")
    info = json.loads((run / "measurements.json").read_text(encoding="utf8"))
    seg = json.loads((run / "segmentation.json").read_text(encoding="utf8"))
    folder = v.folder / ("Review-" + key())
    folder.mkdir()
    if channels is None:
        channels = list(range(len(v.names)))
    try:
        source = _transfer(v, run, folder, seg, info, table_mode)
        if inherit_columns:
            from revisit import inherit

            inherit(v, folder, source)
        if native:
            from stitched import export_ome

            image = "image.ome.tif"
            export_ome(v, folder / image, log, compression=compression)
        else:
            image = "story.html"
            make_story(v, folder / image, title or v.folder.name, channels, scale, log)
        role = "nuclei" if seg.get("kind", seg["model"]) == "nuclei" else "mask"
        config = {
            "story": image,
            role: "labels.tif",
            "table": "cells.csv",
            "idColumn": "CellID",
            "colorBy": "CD45" if "CD45" in v.names else v.names[0],
            "bounds": [0, 0, v.w, v.h],
        }
        v.verify()
        if current(v) != run:
            raise ValueError("Analysis changed while preparing Mosaic Data. Retry.")
        save(folder / "source.json", source)
        save(folder / "session.json", config)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder


def latest(v):
    run = current(v)
    if not run:
        return None
    for f in sorted(
        v.folder.glob("Review-*/session.json"),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    ):
        try:
            if (
                not f.parent.is_symlink()
                and json.loads((f.parent / "source.json").read_text(encoding="utf8"))[
                    "run"
                ]
                == run.name
            ):
                return f.parent
        except (OSError, KeyError, ValueError):
            continue
    return None


def server(folder):
    folder = Path(folder).resolve()
    cfg = json.loads((folder / "session.json").read_text(encoding="utf8"))
    source = json.loads((folder / "source.json").read_text(encoding="utf8"))
    for k in ("story", "table", "nuclei", "mask"):
        if k in cfg:
            path = (folder / cfg[k]).resolve(strict=True)
            if path.parent != folder:
                raise ValueError("Session files must be inside the review folder.")
            # Saving gates legitimately changes the working CSV, never the mask.
            if k in ("nuclei", "mask") and sha(path) != source["mask_sha256"]:
                raise ValueError("The review mask changed. Start a new review.")
            cfg[k] = str(path)
    return LocalServer(cfg)


def launch(folder):
    s = server(folder)

    def run():
        with s:
            s.serve_forever(0.2)

    threading.Thread(target=run, daemon=True).start()
    return s


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument(
        "--resume", action="store_true", help="Open an existing Review folder"
    )
    p.add_argument(
        "--native",
        action="store_true",
        help="Export a native OME-TIFF instead of a display story",
    )
    p.add_argument("--scale", type=int, default=4)
    p.add_argument(
        "--table-mode",
        choices=TABLE_MODES,
        default="auto",
        help="Use adaptive QC when available (auto), require QC (qc), or copy every measurement (measured).",
    )
    p.add_argument("--device", choices=["cpu", "cuda"])
    a = p.parse_args()
    if a.resume and a.table_mode != "auto":
        p.error("--table-mode only applies to new reviews.")
    folder = (
        a.folder
        if a.resume
        else prepare(
            VirtualImage(a.folder, device=a.device),
            scale=a.scale,
            native=a.native,
            table_mode=a.table_mode,
        )
    )
    print("Review folder", folder)
    with server(folder) as s:
        webbrowser.open(s.url)
        try:
            s.serve_forever(0.2)
        except KeyboardInterrupt:
            pass
