"""Use the pixels of a stitched OME-TIFF as an immutable level-zero reference."""

import argparse
from pathlib import Path
import shutil
import time
import numpy as np
import tifffile as tf
from source import labels, save, stamp
from orion import inspect_base, region  # noqa: F401
from project import DEFAULT
from tiff_storage import writer_options, PRESETS
from virtual import VirtualImage
from segment import sha
from prep_io import ordered_map, read_workers


def import_cells(v, mask, table, kind, log):
    from workflow import key, publish
    import pandas as pd
    from quant import SHAPE, morphology

    if kind not in ("nuclei", "cells"):
        raise ValueError("Choose nuclei or cells.")
    log("quant", "Checking native label IDs and geometry")
    out = v.folder / ("Cells-" + key())
    out.mkdir()
    with tf.TiffFile(mask) as f:
        s = f.series[0]
        if s.shape != (v.h, v.w) or s.dtype.kind not in "iu":
            raise ValueError(
                "Expected a single integer label plane matching the stitched image."
            )
        lab = s.asarray(out="memmap")
    n = int(lab.max())
    if lab.min() < 0 or n < 1 or n > min(lab.size, 2**32 - 1):
        raise ValueError("Empty or invalid ID range.")
    path = out / "labels.tif"
    dst = tf.memmap(
        path,
        mode="r+",
        shape=lab.shape,
        dtype="uint32",
        photometric="minisblack",
        bigtiff=lab.size * 4 > 4000000000,
    )
    counts = np.zeros(n + 1, dtype="int64")
    for y in range(0, v.h, 512):
        part = dst[y : y + 512]
        part[:] = lab[y : y + 512]
        counts += np.bincount(part.ravel(), minlength=n + 1)
    if not counts[1:].all():
        raise ValueError("Use consecutive labels 1 through N, with 0 for background.")
    del part, lab
    dst.flush()
    digest = sha(path)
    save(
        out / "segmentation.json",
        dict(count=n, model="Imported " + kind, kind=kind, mask_sha256=digest),
    )
    if table:
        csv = pd.read_csv(table, float_precision="round_trip")
        ids = np.arange(1, n + 1)
        required = ["CellID"] + v.names + SHAPE[:3]
        if not set(required) <= set(csv.columns) or not np.array_equal(csv.CellID, ids):
            raise ValueError(
                "Expected sorted CellID 1…N, all original markers, X_centroid, Y_centroid and Area. You can import the mask alone."
            )
        if not np.isfinite(csv[required].to_numpy(float)).all():
            raise ValueError("Invalid measurement.")
        for col, expected in morphology(dst, ids, False).items():
            if not np.allclose(
                csv[col].to_numpy(float),
                expected,
                rtol=0,
                atol=0 if col == "Area" else 0.001,
            ):
                raise ValueError(col + " differs from the label image.")
        if set(csv.columns) - set(required + SHAPE):
            raise ValueError(
                "Use an unannotated measurements CSV or import the mask only."
            )
        shutil.copyfile(table, out / "cells.csv")
        save(
            out / "measurements.json",
            dict(
                objects=n,
                channels=v.names,
                detail=set(SHAPE) <= set(csv),
                rounding=None,
                mask_sha256=digest,
                table_sha256=sha(out / "cells.csv"),
                imported=True,
            ),
        )
    del dst
    publish(v, out)


def check_names(names, num):
    from quant import SHAPE

    if (
        num != len(names)
        or len(set(names)) != num
        or any(not n.strip() for n in names)
        or set(names) & set(["CellID"] + SHAPE)
    ):
        raise ValueError(
            "Provide one unique marker per channel, distinct from cell table columns."
        )


def import_stitched(
    path,
    folder,
    anchor=None,
    pixel=None,
    names=None,
    mask=None,
    table=None,
    kind="nuclei",
    log=print,
    series=None,
    device="cpu",
):
    from workflow import key

    start = time.perf_counter()
    target = Path(folder).expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new project directory.")
    from accelerate import require_device

    require_device(device)
    g = inspect_base(path, series)
    if anchor is None:
        anchor = g["anchor"]
    if pixel and g["pixel"] and abs(pixel - g["pixel"]) > 0.0001:
        raise ValueError("Pixel size differs from OME metadata.")
    pixel = g["pixel"] or pixel
    if not pixel or not 0.001 <= pixel <= 1000:
        raise ValueError("Supply the pixel size in µm.")
    if type(anchor) is not int or not 0 <= anchor < len(g["names"]):
        raise ValueError("Invalid reference channel.")
    if table and not mask:
        raise ValueError("The measurements CSV requires its original label mask.")
    if names is None:
        names = labels([g])
    check_names(names, len(g["names"]))
    g["names"] = names
    g["anchor"] = anchor
    cfg = dict(
        DEFAULT,
        names=names,
        anchor=anchor,
        pixel=pixel,
        correction="none",
        device=device,
    )
    stage = target.with_name("." + target.name + "-" + key())
    stage.mkdir(parents=True)
    try:
        save(
            stage / "project.json",
            dict(
                version="1.6.0",
                groups=[g],
                shape=g["size"],
                settings=cfg,
                alignment=[dict(positions_yx=[[0, 0]])],
                warnings=[],
                sources=stamp([g]),
                seconds=round(time.perf_counter() - start, 3),
            ),
        )
        v = VirtualImage(stage)
        v.read(anchor, 0, 0, min(v.w, 256), min(v.h, 256))
        if mask:
            import_cells(v, mask, table, kind, log)
        v.verify()
        stage.rename(target)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(target)


def export_ome(v, path, log=print, *, compression="fast"):
    from workflow import key

    target = Path(path)
    if target.exists():
        raise FileExistsError(target)
    tmp = target.with_name("." + key() + ".ome.tif")

    def coordinates():
        for c in range(len(v.names)):
            for y in range(0, v.h, 512):
                for x in range(0, v.w, 512):
                    yield c, x, y

    def read_one(index):
        c, x, y = index
        return index, v.read(c, x, y, min(512, v.w - x), min(512, v.h - y))

    def tiles():
        readers = read_workers(v.settings)
        # One TIFF writer owns all page offsets, regardless of read completion order.
        for (c, x, y), tile in ordered_map(read_one, coordinates(), readers, readers * 2):
            if not x and not y:
                log("ome", f"{c + 1}/{len(v.names)} · {v.names[c]}")
            yield tile

    v.verify()
    px = v.settings["pixel"]
    try:
        tf.imwrite(
            tmp,
            tiles(),
            ome=True,
            bigtiff=True,
            shape=(len(v.names), v.h, v.w),
            dtype=v.dtype,
            photometric="minisblack",
            tile=(512, 512),
            predictor=2 if compression == "compact" else None,
            **writer_options(compression),
            maxworkers=2,
            metadata={
                "axes": "CYX",
                "PhysicalSizeX": px,
                "PhysicalSizeY": px,
                "Channel": {"Name": v.names},
            },
        )
        v.verify()
        if target.exists():
            raise FileExistsError(target)
        tmp.rename(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    sub = a.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import")
    i.add_argument("path")
    i.add_argument("folder")
    i.add_argument("--anchor", type=int)
    i.add_argument("--series", type=int)
    i.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    i.add_argument("--pixel", type=float)
    i.add_argument("--names", nargs="+")
    i.add_argument("--kind", choices=["cells", "nuclei"], default="nuclei")
    i.add_argument("--mask")
    i.add_argument("--table")
    e = sub.add_parser("export")
    e.add_argument("folder")
    e.add_argument("path")
    e.add_argument("--compression", choices=PRESETS, default="fast")
    e.add_argument("--device", choices=["cpu", "cuda"])
    args = vars(a.parse_args())
    if args.pop("cmd") == "import":
        print(import_stitched(**args).folder)
    else:
        print(
            export_ome(
                VirtualImage(args["folder"], device=args["device"]),
                args["path"],
                compression=args["compression"],
            )
        )
