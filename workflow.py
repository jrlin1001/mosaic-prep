"""Immutable analysis snapshots and cycle revisions for Mosaic Prep."""

import argparse
import json
import secrets
import shutil
import time
from pathlib import Path

from project import build
from segment import segment, sha
from source import save
from virtual import VirtualImage


def key():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def current(v):
    path = v.folder / "analysis.json"
    if not path.exists():
        return None
    info = json.loads(path.read_text(encoding="utf8"))
    name = info["run"]
    if (
        not name.startswith("Cells-")
        or Path(name).name != name
        or "/" in name
        or "\\" in name
    ):
        raise ValueError("Invalid analysis folder.")
    if sha(v.folder / "project.json") != info["project_sha256"]:
        raise ValueError("The assembly metadata changed. Check project.json.")
    return v.folder / name


def publish(v, out):
    v.verify()
    seg = json.loads((out / "segmentation.json").read_text(encoding="utf8"))
    info = dict(
        run=out.name,
        project_sha256=sha(v.folder / "project.json"),
        count=seg["count"],
        model=seg["model"],
        table=(out / "measurements.json").exists(),
    )
    save(v.folder / "analysis.json", info)
    return info


def copy_mask(src, dest):
    dest.mkdir(parents=True, exist_ok=False)
    for f in ("labels.tif", "segmentation.json"):
        shutil.copy2(src / f, dest / f)
    if (
        sha(dest / "labels.tif")
        != json.loads((dest / "segmentation.json").read_text())["mask_sha256"]
    ):
        raise ValueError("The saved mask has changed. Check the original run.")


def analyze(v, options, log=print):
    mode = options.get("mode", "both")
    if mode not in ("both", "segment", "quant"):
        raise ValueError("Choose an analysis operation.")
    out = v.folder / ("Cells-" + key())
    v.verify()
    if mode == "quant":
        prev = current(v)
        if not prev:
            raise ValueError("Run segmentation before quantification.")
        copy_mask(prev, out)
    else:
        settings = dict(options.get("segmentation", {}))
        settings.setdefault(
            "device",
            "cpu"
            if settings.get("model") == "watershed"
            else v.settings.get("device", "cpu"),
        )
        settings.setdefault("channel", v.settings.get("anchor", 0))
        segment(v, out, log=log, **settings)
    if mode != "segment":
        from quant import quantify

        quantify(v, out, log=log, **options.get("measurement", {}))
    return publish(v, out)


def append(
    v,
    src,
    dest,
    names=None,
    reuse=True,
    log=print,
    moving_anchor=None,
    correction="auto",
    overlap=10,
    stitched_input=False,
    series=None,
    offset_yx=None,
    device=None,
    fit_dark=False,
    reference_channel=None,
    origin_yx=None,
):
    """Keep the parent intact even on failure. Commit the revision at the end."""
    if not str(src).strip():
        raise ValueError("Choose a source for the added cycles.")
    if reference_channel is not None and (
        type(reference_channel) is not int
        or not 0 <= reference_channel < len(v.channels)
    ):
        raise ValueError("Choose an existing zero-based reference channel.")
    if offset_yx is not None and not stitched_input:
        raise ValueError(
            "Use an estimated origin for raw tiles. Fixed offsets require a stitched input."
        )
    if offset_yx is not None and origin_yx is not None:
        raise ValueError(
            "Use an estimated origin or a manual stitched offset, never both."
        )
    # Keep ASHLAR replay for legacy, same-layout tile acquisitions. A
    # changed grid, explicit anchor or ROI uses the already registered pixels.
    direct = v.stitched or reference_channel is not None or origin_yx is not None
    if not stitched_input and not direct:
        from project import new_groups

        base = v.groups[0]
        direct = (
            any(
                g["size"] != base["size"]
                or [list(rc) for rc in g.get("rc", [])] != base.get("rc", [])
                or len(g["files"]) != len(base["files"])
                for g in new_groups(src, v)
            )
            or len(base["files"]) == 1
        )
    dest = Path(dest).resolve()
    if dest.exists():
        raise FileExistsError("Choose a new output folder.")
    stage = dest.with_name("." + dest.name + "-building-" + key())
    opts = {} if names is None else dict(names=names)
    before = current(v) if reuse else None
    try:
        device = device or v.settings.get("device", "cpu")
        if stitched_input:
            from orion import extend

            extend(
                v,
                src,
                stage,
                names,
                log,
                moving_anchor=moving_anchor,
                series=series,
                offset_yx=offset_yx,
                device=device,
                reference_channel=reference_channel,
                origin_yx=origin_yx,
            )
        elif direct:
            from register_base import extend

            extend(
                v,
                src,
                stage,
                names,
                log,
                (0 if v.stitched else v.settings["anchor"])
                if moving_anchor is None
                else moving_anchor,
                correction,
                overlap,
                device=device,
                fit_dark=fit_dark,
                reference_channel=reference_channel,
                origin_yx=origin_yx,
            )
        else:
            opts["device"] = device
            build(src, stage, opts, log, parent=v, moving_anchor=moving_anchor)
        new = VirtualImage(stage)
        if before:
            out = stage / ("Cells-" + key())
            copy_mask(before, out)
            if (before / "measurements.json").exists():
                from quant import quantify

                log("quant", "Preserving the original mask and cell measurements")
                quantify(
                    new,
                    out,
                    prior=before,
                    workers=min(2, v.settings["workers"]),
                    log=log,
                )
            publish(new, out)
        new.verify()
        stage.rename(dest)
    except Exception:
        if stage.is_dir():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["both", "segment", "quant", "append"])
    p.add_argument("project")
    p.add_argument("--new-cycles")
    p.add_argument(
        "--stitched-input",
        action="store_true",
        help="Append a prestitched Orion image or channel folder",
    )
    p.add_argument("--series", type=int)
    p.add_argument("--offset-yx", nargs=2, type=float)
    p.add_argument(
        "--reference-channel",
        type=int,
        help="Global index of the registered marker used for matching, starting at zero",
    )
    p.add_argument(
        "--origin-yx",
        type=float,
        nargs=2,
        help="Approximate top left Y X of incoming tiles or stitched ROI on the fixed canvas, in native pixels",
    )
    p.add_argument(
        "--moving-anchor",
        type=int,
        help="Zero-based matching marker. For raw-to-raw append the reference index is used by default. For a stitched reference, raw tiles default to channel 0.",
    )
    p.add_argument("--overlap", type=float, default=10)
    p.add_argument(
        "--correction", choices=["auto", "supplied", "fit", "none"], default="auto"
    )
    p.add_argument("--destination")
    p.add_argument(
        "--fit-dark",
        action="store_true",
        help="Estimate a dark field with fitted incoming raw tiles on a stitched base",
    )
    p.add_argument(
        "--channel",
        type=int,
        help="Zero-based marker index. Uses project reference by default.",
    )
    p.add_argument("--secondary", type=int)
    p.add_argument(
        "--model",
        choices=["nuclei", "cyto3", "watershed", "mesmer", "unmicst", "custom"],
        default="nuclei",
    )
    p.add_argument("--device", choices=["cpu", "cuda"])
    p.add_argument(
        "--expansion",
        type=int,
        default=0,
        help="Grow each nucleus by this many native pixels",
    )
    p.add_argument("--diameter", type=float, default=17)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--round", type=int)
    p.add_argument("--basic", action="store_true")
    p.add_argument("--no-reuse", action="store_true")
    p.add_argument("--names", nargs="+")
    from tiff_storage import PRESETS

    p.add_argument("--mask-compression", choices=PRESETS, default="none")
    args = p.parse_args()
    v = VirtualImage(args.project, device=args.device)
    if args.mode == "append":
        if not args.new_cycles or not args.destination:
            p.error("Supply --new-cycles and --destination")
        print(
            append(
                v,
                args.new_cycles,
                args.destination,
                args.names,
                not args.no_reuse,
                moving_anchor=args.moving_anchor,
                correction=args.correction,
                fit_dark=args.fit_dark,
                overlap=args.overlap,
                stitched_input=args.stitched_input,
                series=args.series,
                offset_yx=args.offset_yx,
                reference_channel=args.reference_channel,
                origin_yx=args.origin_yx,
                device=args.device,
            ).folder
        )
    else:
        print(
            analyze(
                v,
                dict(
                    mode=args.mode,
                    segmentation=dict(
                        model=args.model,
                        expansion=args.expansion,
                        mask_compression=args.mask_compression,
                        device=args.device
                        or (
                            "cpu"
                            if args.model == "watershed"
                            else v.settings.get("device", "cpu")
                        ),
                        channel=v.settings["anchor"]
                        if args.channel is None
                        else args.channel,
                        diameter=args.diameter,
                        secondary=args.secondary,
                    ),
                    measurement=dict(
                        workers=args.workers, detail=not args.basic, rounding=args.round
                    ),
                ),
            )
        )
