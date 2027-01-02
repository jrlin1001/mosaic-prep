"""Local, single-user Mosaic Prep application."""

import os

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"
import argparse
import base64
import io
import json
import math
import secrets
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image

import desk
from project import build, overview
from story import PALETTE, make_story
from virtual import VirtualImage, display
from workflow import analyze, append, current

root = Path.home() / "Mosaic Prep"
prefix = "/" + secrets.token_urlsafe(24) + "/"
lock = threading.RLock()
state = dict(running=False, stage="Ready", message="", view=None, error="", story=None)
active = None
batch_pause = threading.Event()
sessions = []


def uid():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def report(stage, message):
    with lock:
        state.update(stage=stage, message=message)


def reopen(folder, device=None):
    global active
    folder = Path(folder).expanduser().resolve()
    if folder.is_file():
        if folder.name != "project.json":
            raise ValueError("Choose project.json or its containing folder.")
        folder = folder.parent
    v = VirtualImage(folder, device=device)
    a = v.meta["alignment"][0]
    cells = current(v)
    info = None
    if cells:
        info = json.loads((folder / "analysis.json").read_text(encoding="utf8"))
        info["path"] = str(cells)

        # Surface recorded devices, even when reopening the analysis on another host.
        def record(name):
            path = cells / (name + ".json")
            return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}

        seg = record("segmentation")
        info["kind"] = seg.get("kind", seg["model"])
        info["mask_compression"] = seg.get("mask_compression", "none")
        info["mask_bytes"] = seg.get("mask_bytes")
        info["engine"] = seg.get("engine", seg["model"])
        info["expansion"] = seg.get("expansion_px", 0)
        stats = record("measurements")
        info["execution"] = {
            "model": seg.get("model_device", seg.get("device")),
            "batch": seg.get("max_forward_batch"),
            "measurement": stats.get("device"),
            "channels": stats.get("reduction", {}).get("max_batch_channels"),
        }
    from review import latest

    last = latest(v)
    matches = []
    from registration_qc import anchors

    suggested = anchors(v)
    for i, (g, registration) in enumerate(
        zip(v.groups[1:], v.meta["alignment"][1:]), 1
    ):
        if "rotation" in registration:
            r = registration["rotation"]
            angle = r["angle_deg"]
            measure = (
                ""
                if angle is None
                else f" · correction estimate {angle:+.4f}° · {r['corner_px']:.2f} px at corner"
            )
            matches.append(
                f"Cycle {i + 1} · rotation {r['status']}{measure} · {r['valid']}/{r['sampled']} usable tiles"
            )
        if registration.get("method") == "stitched-translation":
            y, x = registration["positions_yx"][0]
            mode = "manual" if registration["manual"] else "registered"
            matches.append(
                f"{v.names[suggested[i]]} · {mode} · X {x:+.2f}, Y {y:+.2f} px · original NCC {registration['ncc'][0]:.3f}"
            )
        elif "ncc" in registration and "estimated" in registration:
            matched = len(registration["ncc"]) - len(registration["estimated"])
            scores = [
                s
                for i, s in enumerate(registration["ncc"])
                if i not in registration["estimated"]
            ]
            matches.append(
                f"{v.names[suggested[i]]} · {matched}/{len(registration['ncc'])} direct matches · minimum correlation {min(scores, default=0):.3f} · correction {g['correction']}"
            )
            if registration.get("batch_sizes"):
                matches[-1] += (
                    f" · CUDA groups up to {max(registration['batch_sizes'])} fields"
                )
    from adaptive import latest as latest_adaptive

    from optional_models import availability

    adaptive_summary = latest_adaptive(v)
    from paired import history

    summary = dict(
        survey=desk.image_report(v),
        pairs=history(v),
        parent=bool(v.meta.get("appended_to")),
        optional_models=availability(),
        adaptive=adaptive_summary,
        can_refresh=bool(info and (folder / "adaptive" / "summary.json").is_file()),
        background=v.settings.get("background", []),
        matches=matches,
        anchors=suggested,
        kinds=[g.get("kind", "raw") for g in v.groups],
        device=v.settings.get("device", "cpu"),
        can_raw=bool(v.background)
        or any(
            g.get("correction", v.settings["correction"]) != "none" for g in v.groups
        ),
        cells=info,
        stitched=v.stitched,
        review=str(last) if last else None,
        anchor=suggested[0],
        w=v.w,
        h=v.h,
        names=v.names,
        cycles=[j + 1 for j, c in v.channels],
        pixel=v.settings["pixel"],
        bytes_per_pixel=v.dtype.itemsize,
        positions=v.positions[0].tolist(),
        tile=v.groups[0]["size"],
        correction=v.settings["correction"],
        folder=str(folder),
        warnings=v.meta["warnings"],
        edges=a.get("edges"),
        accepted=a.get("accepted"),
        seconds=v.meta["seconds"],
        title=Path(v.groups[0]["files"][0]).name
        if v.stitched
        else Path(v.groups[0]["files"][0]).parent.name,
    )
    if summary["title"] == "raw" or "rc" in v.groups[0]:
        summary["title"] = Path(v.groups[0]["files"][0]).parent.parent.name
    with lock:
        active = v
        layer.cache_clear()
        state.update(view=summary, story=None)


def start(task, d):
    with lock:
        if state["running"]:
            raise ValueError("Wait for the active job to finish.")
        if task == "batchrun":
            batch_pause.clear()
        state.update(
            task=task,
            batch=None,
            trial=None,
            followup=None,
            comparison=None,
            qc=None,
            review=None,
            imageqc=None,
            generalqc=None,
            ome=None,
            mask_copy=None,
            running=True,
            stage=task,
            message="Starting…",
            error="",
            story=None,
        )

    def run():
        try:
            if task in (
                "pairinspect",
                "pairfit",
                "pairload",
                "pairexport",
                "revisit",
                "refreshqc",
                "background",
                "imageqc",
                "generalqc",
                "seamfix",
                "qcscan",
                "qcrevise",
                "append",
                "analyze",
                "compare",
                "preview",
                "review",
                "ome",
                "maskcopy",
                "export",
            ) and (active is None or d["folder"] != str(active.folder)):
                raise ValueError("Active project changed. Reload this page.")
            if task == "batchrun":
                from batch import run as run_batch

                output = d.get("output", "").strip()
                if not output:
                    raise ValueError("Choose a batch output directory.")
                if not d.get("resume") and not d.get("manifest"):
                    raise ValueError("Add a slide or choose a JSON manifest.")
                extra = {}
                if not d.get("resume") and d.get("revision"):
                    from batch_revision import run as run_batch
                    rev = d["revision"]
                    extra = dict(source=rev["source"], restart=rev.get("restart","auto"),
                                 keep_complete=rev.get("keep_complete") is True)
                result = run_batch(
                    None if d.get("resume") else d["manifest"],
                    output,
                    log=report,
                    stop=batch_pause.is_set,
                    schedule=d.get("schedule"),
                    **extra,
                )
                with lock:
                    state["batch"] = result
            elif task in (
                "pairinspect",
                "pairfit",
                "pairload",
                "pairexport",
                "revisit",
            ):
                import paired
                import revisit

                actions = {
                    "pairinspect": paired.inspect_pair,
                    "pairfit": paired.fit,
                    "pairload": paired.load,
                    "pairexport": paired.export,
                }
                if task == "revisit":
                    result = revisit.plan(
                        active, d["boxes"], d["markers"], d["reference_channel"]
                    )
                else:
                    result = actions[task](active, **d["options"], log=report)
                with lock:
                    state["followup"] = result
                    if task == "pairfit":
                        state["view"]["pairs"] = paired.history(active)
            elif task == "refreshqc":
                from adaptive import refresh

                new = refresh(
                    active, active.folder.parent / ("QC-" + uid()), log=report
                )
                reopen(new.folder, active.settings.get("device", "cpu"))
            elif task == "background":
                from background import apply

                corrected = apply(
                    active,
                    active.folder.parent / ("Background-" + uid()),
                    d["rules"],
                    reuse=d.get("reuse", False),
                    log=report,
                )
                reopen(corrected.folder, active.settings.get("device", "cpu"))
            elif task == "generalqc":
                from general_qc import scan

                dest = active.folder / ("GeneralQC-" + uid())
                result = scan(active, dest, grid=d.get("grid", 4), size=d.get("size", 256), log=report)
                with lock:
                    state["generalqc"] = dict(result, url=dest.name + "/index.html")
            elif task == "seamfix":
                from seams import revise

                dest = active.folder.parent / ("Seams-" + uid())
                revise(active, dest, log=report)
                reopen(dest, active.settings.get("device", "cpu"))
            elif task == "imageqc":
                from image_qc import scan

                dest = active.folder / ("ImageQC-" + uid())
                qc = scan(
                    active,
                    dest,
                    anchor=d.get("anchor"),
                    grid=d.get("grid", 6),
                    size=d.get("size", 256),
                    compare=d.get("compare", True),
                    log=report,
                )
                with lock:
                    state["view"]["survey"] = desk.image_report(active)
                    state["imageqc"] = dict(
                        url=dest.name + "/index.html",
                        **{
                            k: qc[k]
                            for k in (
                                "path",
                                "sampled_windows",
                                "tissue_fraction",
                                "flagged_channels",
                                "sampled_fraction",
                            )
                        },
                    )
            elif task == "qcscan":
                from registration_qc import scan

                qc = scan(active, d["reference"], d["moving"], log=report)
                if d.get("loss", False):
                    from tissue_loss import detect

                    cells = current(active)
                    out = active.folder / ("Loss-" + uid())
                    loss = detect(
                        active,
                        d["reference"],
                        d["moving"],
                        out,
                        labels=cells / "labels.tif" if cells else None,
                        log=report,
                    )
                    qc["loss"] = dict(loss, folder=str(out))
                desk.save_scan(active, qc)
                with lock:
                    state["qc"] = qc
            elif task == "qcrevise":
                dest = active.folder.parent / ("Revision-" + uid())
                args = (active, dest, d["reference"], d["moving"])
                coords = dict(
                    field=d.get("field"), dx=d.get("dx", 0), dy=d.get("dy", 0)
                )
                if d.get("reuse") or d.get("recheck"):
                    from adaptive import correct

                    correct(
                        *args,
                        **coords,
                        points=d.get("points"),
                        radius=d.get("radius", 1536),
                        reuse=d.get("reuse", False),
                        log=report,
                    )
                elif "points" in d:
                    from local_registration import revise

                    revise(*args, d["points"], d["radius"], log=report)
                else:
                    from registration_qc import revise

                    revise(*args, **coords, auto=d.get("auto", False), log=report)
                reopen(dest, active.settings.get("device", "cpu"))
            elif task == "stitched":
                from stitched import import_stitched

                folder = (
                    Path(d["output"]).expanduser() if d.get("output") else root
                ) / ("Run-" + uid())
                import_stitched(d["path"], folder, log=report, **d["options"])
                reopen(folder)
            elif task == "maskcopy":
                from segment import sha
                from tiff_storage import write_mask

                run_folder = current(active)
                if not run_folder:
                    raise ValueError("Run segmentation first.")
                mask = run_folder / "labels.tif"
                seg = json.loads(
                    (run_folder / "segmentation.json").read_text(encoding="utf8")
                )
                if sha(mask) != seg["mask_sha256"]:
                    raise ValueError("The saved mask has changed.")
                report("export", "Writing lossless label mask")
                output = write_mask(
                    mask,
                    active.folder / ("Labels-" + uid() + ".tif"),
                    d.get("compression", "compact"),
                )
                with lock:
                    state["mask_copy"] = dict(
                        path=str(output), size=output.stat().st_size
                    )
            elif task == "ome":
                from stitched import export_ome

                fmt = d.get("format", "tiff")
                suffix = ".ome.zarr" if fmt == "zarr" else ".ome.tiff"
                output = export_ome(
                    active,
                    active.folder / ("Combined-" + uid() + suffix),
                    report,
                    format=fmt,
                    compression=d.get("compression", "fast"),
                )
                size = (sum(f.stat().st_size for f in output.rglob("*") if f.is_file())
                        if fmt == "zarr" else output.stat().st_size)
                with lock:
                    state["ome"] = str(output)
                    state["ome_bytes"] = size
            elif task == "review":
                from review import prepare, launch

                if d.get("resume"):
                    from review import latest

                    where = latest(active)
                    if not where:
                        raise ValueError("No review for the active analysis.")
                    if where.is_symlink():
                        raise ValueError("Use a local Review folder.")
                else:
                    where = prepare(
                        active,
                        d["scale"],
                        d["channels"],
                        d["title"],
                        report,
                        d.get("native", False),
                        compression=d.get("compression", "fast"),
                        inherit_columns=d.get("inherit_columns", False),
                        table_mode=d.get("table_mode", "auto"),
                    )
                source = json.loads((where / "source.json").read_text(encoding="utf8"))
                running = launch(where)
                sessions.append(running)
                with lock:
                    state["view"]["review"] = str(where)
                    state["review"] = dict(
                        url=running.url,
                        path=str(where),
                        table_mode=source.get("table_mode", "measured"),
                        blanked_values=source.get("blanked_values", 0),
                        valid_counts=source.get("valid_counts", {}),
                    )
            elif task == "compare":
                from comparison import compare

                result = compare(active, d["points"], d["candidates"], log=report)
                with lock:
                    state["comparison"] = result
            elif task == "preview":
                from preview import preview

                result = preview(active, d.get("point"), d["segmentation"], report)
                with lock:
                    state["trial"] = result
            elif task == "analyze":
                analyze(active, d, report)
                reopen(active.folder, active.settings.get("device", "cpu"))
            elif task == "append":
                dest = active.folder.parent / ("Run-" + uid())
                operation = append
                if d.get("adaptive", False):
                    from adaptive import extend as operation
                operation(
                    active,
                    d["path"],
                    dest,
                    names=d["names"],
                    reuse=d["reuse"],
                    log=report,
                    **d.get("options", {}),
                )
                reopen(dest)
            elif task == "build":
                folder = (
                    Path(d["output"]).expanduser() if d.get("output") else root
                ) / ("Run-" + uid())
                build(d["path"], folder, d["settings"], report)
                reopen(folder)
            elif task == "open":
                reopen(d["path"], d.get("device"))
            else:
                title = d["title"].strip()
                if not title or len(title) > 160:
                    raise ValueError("Enter a short story title.")
                path = active.folder / ("Mosaic-" + uid() + ".html")
                indices = d["channels"]
                if any(
                    type(i) != int or i < 0 or i >= len(active.names) for i in indices
                ):
                    raise ValueError("Invalid channels")
                result = make_story(active, path, title, indices, d["scale"], report)
                with lock:
                    state["story"] = dict(path=str(path), **result)
            report("Ready", "")
        except Exception as e:
            traceback.print_exc()
            with lock:
                state.update(stage="Stopped", error=str(e) or type(e).__name__)
        finally:
            with lock:
                state["running"] = False

    threading.Thread(target=run).start()
    return {}


@lru_cache(maxsize=32)
def layer(v, ch, x, y, w, h, s, corrected, locked=False):
    if locked and (x, y, w, h) != (0, 0, v.w, v.h):
        _, limits = layer(v, ch, *desk.geometry(v, {}), corrected)
        return display(v.read(ch, x, y, w, h, s, corrected), limits)
    # Use native pyramid levels only for display, never for the mask or table.
    j, c = v.channels[ch]
    if (
        j == 0
        and v.stitched
        and ch not in v.background
        and s > 1
        and (x, y, w, h) == (0, 0, v.w, v.h)
    ):
        from orion import _overview

        return display(_overview(v.groups[0], c, s, lambda *r: v.read(ch, *r)))
    return display(v.read(ch, x, y, w, h, s, corrected))


def render(d):
    v = active
    if v is None or d["folder"] != str(v.folder):
        raise ValueError("Reload this page to see the active project.")
    v.verify()
    x, y, w, h, scale = desk.geometry(v, d)
    markers = desk.styles(v, d, PALETTE)
    rgb = np.zeros((math.ceil(h / scale), math.ceil(w / scale), 3), np.uint16)
    limits = []
    for ch, color, gain in markers:
        if d.get("lock") and (x, y, w, h) != (0, 0, v.w, v.h):
            a, lim = layer(v, ch, x, y, w, h, scale, d["corrected"], True)
        else:
            a, lim = layer(v, ch, x, y, w, h, scale, d["corrected"])
        limits.append(lim)
        if gain != 1:
            a = (a.astype(np.float32) * gain).clip(0, 255).astype("uint8")
        rgb += (
            a.astype("uint16")[:, :, None]
            * np.array(list(bytes.fromhex(color)), np.uint16)
            // 255
        )
    if d.get("outlines") and current(v):
        from tiff_storage import mask_region

        labels = mask_region(
            current(v) / "labels.tif", slice(y, y + h, scale), slice(x, x + w, scale)
        )
        if scale == 1:
            from scipy.ndimage import maximum_filter, minimum_filter

            outline = (labels > 0) & (
                minimum_filter(labels, 3) != maximum_filter(labels, 3)
            )
            rgb[outline] = [255, 248, 138]
        else:
            rgb[labels > 0] = (rgb[labels > 0] // 2) + [98, 89, 22]
    buf = io.BytesIO()
    Image.fromarray(rgb.clip(0, 255).astype("uint8")).save(
        buf, "JPEG", quality=94, subsampling=0
    )
    return dict(
        data=base64.b64encode(buf.getvalue()).decode(),
        rect=[x, y, w, h],
        scale=scale,
        limits=limits,
    )


def api(task, d):
    if task == "status":
        with lock:
            return dict(state, root=str(root), palette=PALETTE)
    if task == "detectInput":
        from importdesk import detect

        return detect(d["path"])
    if task in ("deskReview", "deskPresets", "pairPreview"):
        with lock:
            v = active
            if state["running"] or not v or str(v.folder) != d.get("folder"):
                raise ValueError("Wait for processing or reopen the current project.")
            v.verify()
            if task == "deskReview":
                return desk.review(v, d)
            if task == "deskPresets":
                return desk.presets(v, d)
        from pairview import preview as pair_preview

        return pair_preview(v, d)
    if task in (
        "batchInputs", "batchSheet", "batchTemplates", "batchCapacity",
        "batchCards", "batchPlan", "batchReport",
    ):
        from batch_manager import request

        return request(task, d)
    if task in ("batchDecision", "batchStory"):
        from batch_decisions import request
        return request(task, d)
    if task == "batchResources":
        import batch_resources
        return batch_resources.snapshot(d["output"])
    if task == "batchSelect":
        from batch_revision import select
        return select(d["output"], d["ids"])
    if task in ("gpuStatus", "gpuInstall", "gpuCancel"):
        import gpu_runtime
        return gpu_runtime.request(task, d)
    if task == "batchpause":
        with lock:
            if state.get("task") != "batchrun" or not state["running"]:
                raise ValueError("There is no active batch.")
            batch_pause.set()
        return {}
    if task == "batchstatus":
        from batch import status

        if not d.get("output"):
            raise ValueError("Choose the saved batch folder.")
        return status(d["output"])
    if task in ("scanincoming", "suggestions", "pairdetail"):
        import revisit

        with lock:
            v = active
            if state["running"] or not v or str(v.folder) != d["folder"]:
                raise ValueError("Open the current project first.")
            if task == "scanincoming":
                return dict(rows=revisit.scan(v, d["path"]))
            if task == "suggestions":
                return dict(rows=revisit.suggestions(v))
            from paired import detail

            return detail(v, d["id"], d["digest"], d["x"], d["y"])
    if task == "bgpreview":
        from background import preview

        with lock:
            v = active
            if state["running"] or not v or str(v.folder) != d["folder"]:
                raise ValueError("Open the current project first.")
            v.verify()
            cx, cy = d.get("point") or (v.w // 2, v.h // 2)
            w, h = min(512, v.w), min(512, v.h)
            x, y = (
                max(0, min(v.w - w, int(cx) - w // 2)),
                max(0, min(v.h - h, int(cy) - h // 2)),
            )
            return preview(v, d["rule"], x, y, w, h)
    if task == "hardware":
        from accelerate import capabilities

        import gpu_runtime
        info = capabilities()
        setup = gpu_runtime.status()
        if setup["bundled"] and not info["cuda"]:
            info["reason"] = setup.get("reason") or info["reason"]
        info["automatic"] = bool(info["cuda"] and setup.get("active"))
        return info
    if task == "qcsuggest":
        from registration_qc import _auto

        with lock:
            qc = state.get("qc")
            if (
                state["running"]
                or not qc
                or not active
                or str(active.folder) != d["folder"]
                or any(qc[k] != d[k] for k in ("reference", "moving"))
            ):
                raise ValueError("Scan the current pair first.")
            if d.get("local"):
                from local_registration import suggest

                return dict(
                    points=suggest(
                        active, d["reference"], d["moving"], qc["rows"], d["radius"]
                    )
                )
            f = d.get("field")
            dx, dy = _auto([r for r in qc["rows"] if f is None or r["id"] == f])
        return dict(dx=dx, dy=dy)
    if task == "qcpreview":
        from registration_qc import preview

        with lock:
            target = active
            if (
                state["running"]
                or target is None
                or str(target.folder) != d.get("folder")
            ):
                raise ValueError("Wait for processing or reload the active project.")
            result = state.get("qc")
        if "points" in d:
            from local_registration import preview as preview_local

            reply = preview_local(
                target,
                d["reference"],
                d["moving"],
                d["points"],
                d["radius"],
                point=d.get("point"),
            )
        else:
            reply = preview(
                target,
                d["reference"],
                d["moving"],
                point=d.get("point"),
                field=d.get("field"),
                dx=d.get("dx", 0),
                dy=d.get("dy", 0),
            )
        if (
            not d.get("points")
            and not (d.get("dx") or d.get("dy"))
            and result
            and result.get("loss")
            and all(result[k] == d[k] for k in ("reference", "moving"))
        ):
            from tissue_loss import overlay

            reply["loss"] = overlay(
                result["loss"]["folder"], reply["rect"], reply["width"], reply["height"]
            )
        return reply
    if task == "inspect_base":
        from stitched import inspect_base
        from source import labels

        g = inspect_base(d["path"], series=d.get("series"))
        return dict(
            size=g["size"],
            pixel=g["pixel"],
            names=labels([g]),
            marker_names=g["marker_names"],
            anchor=g["anchor"],
            series=g.get("series"),
            series_options=g.get("series_options", []),
        )
    if task in [
        "pairinspect",
        "pairfit",
        "pairload",
        "pairexport",
        "revisit",
        "batchrun",
        "compare",
        "refreshqc",
        "background",
        "imageqc",
        "generalqc",
        "seamfix",
        "qcscan",
        "qcrevise",
        "stitched",
        "ome",
        "maskcopy",
        "review",
        "build",
        "open",
        "export",
        "analyze",
        "append",
        "preview",
    ]:
        return start(task, d)
    if task in ["demo", "inspect"]:
        if task == "demo":
            from sample import generate

            path = root / ("Demo-" + uid())
            generate(path)
        else:
            path = Path(d["path"].strip().strip('"')).expanduser().resolve()
        return dict(
            path=str(path), **overview(path, active if d.get("extending") else None)
        )
    if task == "render":
        return render(d)
    if task == "browse":
        cmd = "askopenfilename" if d["file"] else "askdirectory"
        code = f'import tkinter as t; from tkinter import filedialog;w=t.Tk();w.withdraw();w.attributes("-topmost",True);print(filedialog.{cmd}(parent=w))'
        try:
            return dict(
                path=subprocess.check_output([sys.executable, "-X", "utf8", "-c", code])
                .decode("utf8")
                .strip()
            )
        except Exception:
            raise ValueError(
                "Paste the full path instead. Native picker needs Tk and a local desktop."
            )
    raise ValueError("Unknown command.")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def valid(self):
        return self.headers.get("Host") == host and self.path.startswith(prefix)

    def headers_for(self, mime, n):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(n))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        if not self.valid():
            return self.send_error(404)
        mime = "text/html"
        image_report = re.fullmatch(
            r"((?:ImageQC|GeneralQC)-[0-9]{8}-[0-9]{6}-[a-f0-9]{4})/(index[.]html|channels[.]csv|windows[.]csv|summary[.]json|cycles[.]csv|regions[.]csv|seams[.]csv)",
            self.path[len(prefix) :],
        )
        if (
            image_report or self.path.startswith(prefix + "adaptive/")
        ) and active is not None:
            from adaptive import latest as latest_adaptive

            obj = active
            rel = self.path[len(prefix + "adaptive/") :]
            if not image_report and not re.fullmatch(
                r"(?:index[.]html|summary[.]json|review_fields[.]csv|cells_review[.]csv|cycle-[0-9]{3,}/(?:registration[.]csv|tissue/(?:regions|cells)[.]csv))",
                rel,
            ):
                return self.send_error(404)
            if image_report:
                folder = obj.folder / image_report[1]
                rel = image_report[2]
            else:
                folder = obj.folder / "adaptive"
            item = folder / rel
            if (
                (not image_report and not latest_adaptive(obj))
                or folder.is_symlink()
                or not item.resolve().is_relative_to(folder.resolve())
                or not item.is_file()
            ):
                return self.send_error(404)
            self.send_response(200)
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
            )
            self.send_header(
                "Content-Type",
                {
                    "html": "text/html; charset=utf-8",
                    "json": "application/json",
                    "csv": "text/csv; charset=utf-8",
                }[item.suffix[1:]],
            )
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            if item.suffix == ".csv":
                self.send_header(
                    "Content-Disposition", 'attachment; filename="' + item.name + '"'
                )
            self.send_header("Content-Length", str(item.stat().st_size))
            self.end_headers()
            with item.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
            return
        if self.path in (
            prefix + "desk.css",
            prefix + "desk.js",
            prefix + "importdesk.css",
            prefix + "importdesk.js",
            prefix + "qcdesk.css",
            prefix + "qcdesk.js",
            prefix + "pairview.css",
            prefix + "pairview.js",
            prefix + "qc.js",
            prefix + "qc.css",
            prefix + "gpu.js",
            prefix + "gpu.css",
            prefix + "resources.css",
            prefix + "resources.js",
            prefix + "batch.js",
            prefix + "batch.css",
            prefix + "quality.js",
            prefix + "comparison.js",
            prefix + "followup.js",
            prefix + "followup.css",
        ):
            path = Path(__file__).with_name(self.path[len(prefix) :])
            mime = "text/javascript" if path.suffix == ".js" else "text/css"
        elif self.path in (prefix + "400Regular.woff", prefix + "700Bold.woff"):
            path = (
                Path(__file__).parent / "mosaic_data" / "src" / self.path[len(prefix) :]
            )
            mime = "font/woff"
        elif self.path == prefix:
            path = Path(__file__).with_name("gui.html")
        elif (self.path == prefix + "download" and state["story"]) or (
            self.path in [prefix + "cells.csv", prefix + "labels.tif"]
            and active
            and current(active)
        ):
            path = (
                Path(state["story"]["path"])
                if self.path == prefix + "download"
                else current(active) / self.path[len(prefix) :]
            )
            if not path.is_file() or path.is_symlink():
                return self.send_error(404)
            self.send_response(200)
            self.send_header(
                "Content-Disposition", 'attachment; filename="' + path.name + '"'
            )
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            with path.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
            return
        else:
            return self.send_error(404)
        data = path.read_bytes()
        self.headers_for(mime + "; charset=utf-8", len(data))
        self.wfile.write(data)

    def do_POST(self):
        if (
            not self.valid()
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            if n < 0 or n > 1000000:
                raise ValueError("Invalid request size.")
            data = json.dumps(
                api(self.path[len(prefix) :], json.loads(self.rfile.read(n))),
                allow_nan=False,
            )
        except Exception as e:
            data = json.dumps({"failure": str(e) or type(e).__name__})
        try:
            self.headers_for("application/json", len(data))
            self.wfile.write(data.encode("ascii"))
        except (BrokenPipeError, ConnectionResetError):
            # Reloading the monitor can close an outstanding status request.
            return


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--project")
    ap.add_argument("--device", choices=["cpu", "cuda"])
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if args.project:
        reopen(args.project, args.device)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host = "127.0.0.1:" + str(server.server_port)
    url = "http://" + host + prefix
    print(url, flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for session in sessions:
            session.shutdown()
        server.server_close()
