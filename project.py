import importlib.metadata
import time
from pathlib import Path

from pixels import profile
from source import discover, labels, save, stamp

DEFAULT = dict(
    overlap=25.0,
    pixel=0.5,
    shift=30.0,
    rotation="off",
    anchor=0,
    workers=4,
    correction="fit",
    fit_dark=False,
    samples=16,
    device="cpu",
)


def new_groups(path, parent=None):
    groups = discover(path)
    if parent is None:
        return groups
    old = parent.groups
    if len(groups) > len(old) and all(
        a["files"] == b["files"] for a, b in zip(old, groups)
    ):
        groups = groups[len(old) :]
    return groups


def overview(path, parent=None):
    groups = new_groups(path, parent)
    proposed = labels(groups)
    if parent:
        used = set(parent.names)
        for i, n in enumerate(proposed):
            while n in used:
                n += "_new"
            proposed[i] = n
            used.add(n)
    return dict(
        names=proposed,
        counts=[len(g["names"]) for g in groups],
        fields=[len(g["files"]) for g in groups],
        size=groups[0]["size"],
        pixel=groups[0]["pixel"],
        dtype=groups[0]["dtype"],
        grid="rc" in groups[0],
        supplied=all("ffp" in g and "dfp" in g for g in groups),
    )


def build(path, folder, options, log=print, parent=None, *, moving_anchor=None):
    start = time.perf_counter()
    groups = new_groups(path, parent)
    if parent:
        import os

        parent.verify()
        if len(parent.groups[0]["files"]) < 2:
            raise ValueError("Append requires a tiled reference.")
        old = parent.groups[0]
        if moving_anchor is None:
            moving_anchor = parent.settings["anchor"]
        if type(moving_anchor) is not int or any(
            not 0 <= moving_anchor < len(g["names"]) for g in groups
        ):
            raise ValueError(
                "Select a matching channel present in every incoming cycle."
            )
        seen = {
            (os.stat(f).st_dev, os.stat(f).st_ino)
            for g in parent.groups
            for f in g["files"]
        }
        for g in groups:
            if (
                len(g["files"]) < 2
                or g["size"] != old["size"]
                or g["dtype"] != old["dtype"]
                or ("rc" in g) != ("rc" in old)
                or abs((g["pixel"] or 0) - (old["pixel"] or 0)) > 1e-6
            ):
                raise ValueError(
                    "New cycles need matching field size, layout, dtype and calibration."
                )
            for f in set(g["files"]):
                stat = os.stat(f)
                key = (stat.st_dev, stat.st_ino)
                if key in seen:
                    raise ValueError("Cycle already included. Select only new files.")
                seen.add(key)
        # Freeze names, correction policy and reference settings for the old channels.
        newnames = options.get("names", labels(groups))
        if len(newnames) != len(labels(groups)):
            raise ValueError("Check new marker count.")
        groups = parent.groups + groups
        options = {
            **parent.settings,
            "names": parent.names + newnames,
            "device": options.get("device", parent.settings.get("device", "cpu")),
        }
    files = stamp(groups)
    cfg = {**DEFAULT, "pixel": groups[0]["pixel"], "names": labels(groups), **options}
    for k, lo, hi in [
        ("pixel", 0.001, 1000),
        ("overlap", 1, 45),
        ("workers", 1, 12),
        ("samples", 4, 128),
        ("shift", 0.1, 500),
        (
            "anchor",
            0,
            (
                len(groups[0]["names"])
                if parent
                else min(len(g["names"]) for g in groups)
            )
            - 1,
        ),
    ]:
        if (
            cfg[k] is None
            or not lo <= cfg[k] <= hi
            or (type(DEFAULT[k]) == int and not isinstance(cfg[k], int))
        ):
            raise ValueError(f"{k} must be within {lo} to {hi}.")
    names = cfg["names"]
    if (
        len(names) != len(labels(groups))
        or len(set(names)) != len(names)
        or any(not n.strip() for n in names)
    ):
        raise ValueError("Provide a distinct name for every channel.")
    if cfg["rotation"] not in ("off", "check", "auto"):
        raise ValueError("Choose off, check or auto for rotation.")
    if cfg["correction"] not in ("none", "fit", "supplied") or cfg["device"] not in (
        "cpu",
        "cuda",
    ):
        raise ValueError("Invalid mode")
    if len(groups[0]["files"]) == 1:
        cfg["correction"] = "none"
    if type(cfg["fit_dark"]) is not bool or (
        cfg["fit_dark"] and cfg["correction"] != "fit"
    ):
        raise ValueError("Dark-field fitting requires BaSiCPy fit mode on raw tiles.")
    if cfg["correction"] == "supplied":
        for g in groups[len(parent.groups) if parent else 0 :]:
            for k in ["ffp", "dfp"]:
                if not g.get(k):
                    raise ValueError("Missing paired profiles.")
                for i in range(len(g["names"])):
                    field = profile(g[k], i, g["size"])
                    if k == "ffp" and field.min() <= 0:
                        raise ValueError("Flat field must be positive.")
    if cfg["device"] == "cuda":
        from accelerate import require_device

        require_device("cuda")
    folder = Path(folder)
    folder.mkdir(exist_ok=False, parents=True)
    warnings = list(parent.meta["warnings"]) if parent else []
    if parent:
        import shutil

        for f in parent.folder.glob("flat_*.tif"):
            shutil.copy2(f, folder / f.name)

    def emit(stage, msg):
        if stage == "warning":
            warnings.append(msg)
        log(stage, msg)

    if len(groups[0]["files"]) > 1:
        from stitch import align

        shape, audit = align(
            groups, cfg, folder, emit, parent, moving_anchor=moving_anchor
        )
    else:
        shape = groups[0]["size"]
        audit = [dict(positions_yx=[[0, 0]])]
    if files != stamp(groups):
        raise ValueError("Files changed during registration.")
    meta = dict(
        version="1.6.0",
        shape=shape,
        groups=groups,
        settings=cfg,
        alignment=audit,
        warnings=warnings,
        sources=files,
        seconds=round(time.perf_counter() - start, 3),
        packages={
            k: importlib.metadata.version(k)
            for k in ["ashlar", "basicpy", "torch", "tifffile", "numpy", "scikit-image"]
        },
    )
    meta["fitted_profiles"] = {
        p.name: [p.stat().st_size, p.stat().st_mtime_ns]
        for p in folder.glob("flat_*.tif")
    }
    if parent:
        parent.verify()
        meta["appended_to"] = str(parent.folder.resolve())
        meta["registration_edits"] = parent.meta.get("registration_edits", [])
        meta["background_edits"] = parent.meta.get("background_edits", [])
        meta["previous_channels"] = len(parent.names)
    save(folder / "project.json", meta)
    return meta


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("correction", choices=["fit", "supplied", "none"])
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument(
        "--fit-dark",
        action="store_true",
        help="Estimate dark and flat fields together in fit mode",
    )
    p.add_argument("--rotation", choices=["off", "check", "auto"], default="off")
    args = p.parse_args()
    m = build(
        args.source,
        args.output,
        dict(
            correction=args.correction,
            rotation=args.rotation,
            fit_dark=args.fit_dark,
            device=args.device,
            workers=args.workers,
        ),
    )
    print(m["shape"], m["seconds"], m["warnings"])
