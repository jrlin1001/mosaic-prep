"""Adaptive cycle revisions. Quantitative values are always retained in the analysis snapshot."""

import argparse
import csv
import hashlib
import html
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

import registration_qc as qc
from segment import sha
from source import save
from virtual import VirtualImage
from workflow import append, copy_mask, current, key, publish


def _read(p):
    return json.loads(p.read_text(encoding="utf8"))


def _signature(v, ref, mov):
    indices = [v.channels[i][0] for i in (ref, mov)]
    data = [v.h, v.w, v.settings["pixel"], v.settings["correction"], ref, mov]
    for j in indices:
        data.extend([v.groups[j], v.meta["alignment"][j]])
    if getattr(v, "background", None):
        from background import dependencies

        correction = dependencies(v, [ref, mov])
        if correction:
            data.append(correction)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _cycle_indices(v, j):
    """Include corrected targets that depend on a blank from this acquisition."""
    indices = [i for i, (group, _) in enumerate(v.channels) if group == j]
    if getattr(v, "background", None):
        from background import affected

        indices = affected(v, indices)
    return indices


def _project_summary(v):
    path = v.folder / "adaptive" / "summary.json"
    if not path.is_file():
        return None
    s = _read(path)
    if s.get("project_sha256") != sha(v.folder / "project.json"):
        return None
    return s


def latest(v):
    s = _project_summary(v)
    if s is None:
        return None
    pointer = v.folder / "analysis.json"
    if s.get("analysis_sha256") != (sha(pointer) if pointer.is_file() else None):
        return None
    return s


def _check_pair(v, ref, mov, path, labels, log):
    from tissue_loss import detect

    path.mkdir()
    quality = qc.scan(v, ref, mov, log=log)
    Path(quality["csv"]).rename(path / "registration.csv")
    loss = detect(v, ref, mov, path / "tissue", labels=labels, log=log)
    return dict(
        cycle=v.channels[mov][0] + 1,
        reference=ref,
        moving=mov,
        marker=v.names[mov],
        signature=_signature(v, ref, mov),
        fields=len(quality["rows"]),
        flagged=quality["flagged"],
        median_shift=quality["median_shift"],
        fractions=loss["fractions"],
        reference_samples=loss["reference_samples"],
        coverage_mode=loss["coverage_mode"],
        cell_counts=loss["cell_counts"],
        warnings=loss["warnings"],
        mask_sha256=loss["labels_sha256"],
        files={
            p.relative_to(path).as_posix(): sha(p)
            for p in path.rglob("*")
            if p.is_file()
        },
    )


def _group_dir(root, j):
    return root / f"cycle-{j + 1:03d}"


def _carry(previous, folder, record):
    for name, digest in record["files"].items():
        p = previous / name
        if (
            p.is_symlink()
            or not p.resolve().is_relative_to(previous.resolve())
            or not p.is_file()
            or sha(p) != digest
        ):
            raise ValueError("Earlier cycle QC changed. Check the source project.")
        q = folder / name
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, q)


def _report(root, summary):
    rows = []
    for r in summary["cycles"]:
        f = r["fractions"]
        tag = f"cycle-{r['cycle']:03d}"
        shift = "n/a" if r["median_shift"] is None else f"{r['median_shift']:.3f}"
        rows.append(f"""<tr><th>{r["cycle"]} · {html.escape(r["marker"])}</th><td>{r["reference_cycle"]} · {html.escape(r["reference_marker"])}</td><td>{shift}</td>
<td><a href="{tag}/registration.csv">{r["flagged"]} / {r["fields"]}</a></td>
<td>{f["candidate"]:.2%}</td><td>{f["uncovered"]:.2%}</td><td>{f["uncertain"]:.2%}</td>
<td><a href="{tag}/tissue/regions.csv">Regions</a>{' · <a href="' + tag + '/tissue/cells.csv">Cells</a>' if r["cell_counts"] else ""}</td></tr>""")
    table = (
        '<p><a href="cells_review.csv">Review table</a> · '
        + str(summary["blanked_values"])
        + " marker values left empty for candidate loss or missing coverage. Uncertain values are kept and flagged. The quantitative analysis table is unchanged.</p>"
        if summary["review_table"]
        else ""
    )
    warning = "".join("<li>" + html.escape(w) + "</li>" for w in summary["warnings"])
    (root / "index.html").write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Adaptive cycling · Mosaic Prep</title>
<style>body{{font:16px/1.55 system-ui;color:#212536;margin:auto;max-width:1050px;padding:5vh 5vw}}h1{{letter-spacing:-1px}}main{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{padding:14px 10px;text-align:right;border-bottom:1px solid #ddd}}th:first-child{{text-align:left}}thead{{background:#f2f0ff}}a,small{{color:#5542b4}}small{{font-weight:650;letter-spacing:1px}}li{{color:#924020}}</style>
<small>MOSAIC PREP &nbsp; / &nbsp; ADAPTIVE CYCLING</small><h1>Cycle review</h1>
<p>Fixed canvas · {summary["canvas_shape_yx"][1]} × {summary["canvas_shape_yx"][0]} px · original coordinates</p>
<p>{summary["reused_channels"]} channels retained · {summary["measured_channels"]} measured · {len(rows)} cycles assessed</p>
<main><table><thead><tr><th>Moving marker</th><th>Reference marker</th><th>Median shift (px)</th><th>Flagged fields</th><th>Possible loss</th><th>Uncovered</th><th>Uncertain</th><th>Details</th></tr></thead><tbody>{"".join(rows)}</tbody></table></main>
<p>Fractions use reference-supported image samples. Missing coverage, staining changes and misalignment can resemble tissue loss. Inspect the repeated markers before excluding cells.</p><ul>{warning}</ul>
{table}<p><a href="review_fields.csv">Fields for review</a> · <a href="summary.json">Run metadata</a></p></html>""",
        encoding="utf8",
    )


def _assess(old, v, new_pairs, log):
    root = v.folder / "adaptive"
    root.mkdir()
    analysis = current(v)
    labels = analysis / "labels.tif" if analysis else None
    table = analysis / "cells.csv" if analysis else None
    mask_hash = sha(labels) if labels else None
    # A reanalysis retires the displayed report, but retain the list of pairs
    # to reassess when the underlying assembly is still the same.
    old_summary = _project_summary(old) or {}
    records = {r["cycle"] - 1: r for r in old_summary.get("cycles", [])}
    # Carry an earlier map only when its image geometry and mask are unchanged.
    pairs = {j: (r["reference"], r["moving"]) for j, r in records.items()}
    pairs.update(new_pairs)
    res = []
    for j, (ref, mov) in sorted(pairs.items()):
        if j <= 0 or v.channels[mov][0] != j or v.channels[ref][0] == j:
            raise ValueError(
                "The reference and moving marker must belong to different acquisitions."
            )
        dst = _group_dir(root, j)
        r = records.get(j)
        if (
            j not in new_pairs
            and r
            and r["mask_sha256"] == mask_hash
            and r["signature"] == _signature(v, ref, mov)
        ):
            _carry(_group_dir(old.folder / "adaptive", j), dst, r)
        else:
            log(
                "adaptive",
                f"Cycle {j + 1} · checking {v.names[mov]} against {v.names[ref]}",
            )
            r = _check_pair(v, ref, mov, dst, labels, log)
        r.update(
            reference_marker=v.names[ref],
            reference_cycle=v.channels[ref][0] + 1,
            origin_yx=v.meta["alignment"][j].get("origin_yx"),
        )
        res.append(r)
    with (root / "review_fields.csv").open("x", encoding="utf8", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            ["cycle", "field", "x", "y", "width", "height", "shift_px", "ncc", "reason"]
        )
        for item in res:
            with (_group_dir(root, item["cycle"] - 1) / "registration.csv").open(
                encoding="utf8"
            ) as csvfile:
                for row in csv.DictReader(csvfile):
                    if row["flag"] == "True":
                        out.writerow(
                            [
                                item["cycle"],
                                int(row["id"]) + 1,
                                *[
                                    row[k]
                                    for k in [
                                        "x",
                                        "y",
                                        "w",
                                        "h",
                                        "shift",
                                        "ncc",
                                        "reason",
                                    ]
                                ],
                            ]
                        )
    measures = {}
    blanks = 0
    review = None
    if table and table.is_file():
        measures = _read(analysis / "measurements.json")
        if (
            sha(table) != measures["table_sha256"]
            or mask_hash != measures["mask_sha256"]
        ):
            raise ValueError("Saved table or mask has changed.")
        out = pd.read_csv(table, float_precision="round_trip")
        for item in res:
            j = item["cycle"] - 1
            flags = pd.read_csv(_group_dir(root, j) / "tissue" / "cells.csv")
            if not np.array_equal(out["CellID"], flags["CellID"]):
                raise ValueError("Cell flags do not match the current labels.")
            status = flags["status"]
            name = f"QC_cycle_{j + 1:03d}"
            while name in out.columns:
                name += "_"
            item["status_column"] = name
            out[name] = status
            columns = [v.names[c] for c in _cycle_indices(v, j)]
            exclude = status.isin(["candidate", "uncovered"])
            # A corrected marker may already be blank because its control failed QC.
            blanks += int(out.loc[exclude, columns].notna().sum().sum())
            out.loc[exclude, columns] = np.nan
        review = "cells_review.csv"
        out.to_csv(root / review, index=False)
    doc = dict(
        version="1.6.0.dev0",
        project_sha256=sha(v.folder / "project.json"),
        analysis_sha256=sha(v.folder / "analysis.json") if analysis else None,
        cycles=res,
        canvas_shape_yx=[v.h, v.w],
        reused_channels=measures.get("reused_channels", 0),
        measured_channels=measures.get("measured_channels", 0),
        mask_sha256=mask_hash,
        review_table=review,
        review_sha256=sha(root / review) if review else None,
        measured_sha256=measures.get("table_sha256"),
        blanked_values=blanks,
        warnings=list(
            dict.fromkeys(
                v.meta.get("warnings", []) + [w for r in res for w in r["warnings"]]
            )
        ),
    )
    save(root / "summary.json", doc)
    _report(root, doc)
    return doc


def _revision(old, dest, operation, log):
    old.verify()
    if _read(old.folder / "project.json") != old.meta:
        raise ValueError("Project changed. Reopen it before continuing.")
    target = Path(dest).expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new project folder.")
    stage = target.with_name("." + target.name + "-review-" + key())
    try:
        v, pairs = operation(stage)
        _assess(old, v, pairs, log)
        old.verify()
        v.verify()
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)
    except BaseException:
        if stage.is_dir():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(target, device=v.settings.get("device", "cpu"))


def refresh(v, dest, log=print):
    """Reassess the saved marker pairs against the active analysis in a new project."""
    summary = _project_summary(v)
    if not summary or not summary.get("cycles"):
        raise ValueError("Open a project with an adaptive cycle report to refresh QC.")
    run = current(v)
    if not run:
        raise ValueError("Segment or import a mask before refreshing adaptive QC.")
    pairs = {}
    for record in summary["cycles"]:
        ref, mov = record["reference"], record["moving"]
        j, _, editable = qc._pair(v, ref, mov)
        if not editable or j in pairs or record["cycle"] != j + 1:
            raise ValueError("Invalid marker pairs in the adaptive cycle report.")
        pairs[j] = ref, mov

    def operation(stage):
        stage.mkdir(parents=True)
        meta = _read(v.folder / "project.json")
        meta["version"] = "1.6.0.dev0"
        meta["settings"]["device"] = v.settings.get("device", "cpu")
        meta["adaptive_refresh"] = {
            "parent": str(v.folder.resolve()),
            "project_sha256": summary["project_sha256"],
            "run": run.name,
        }
        for name in meta.get("fitted_profiles", {}):
            if not re.fullmatch(r"flat_[0-9]+_[0-9]+(?:_dark)?\.tif", name):
                raise ValueError("Invalid fitted profile name.")
            shutil.copy2(v.folder / name, stage / name)
            stat = (stage / name).stat()
            meta["fitted_profiles"][name] = [stat.st_size, stat.st_mtime_ns]
        save(stage / "project.json", meta)
        new = VirtualImage(stage)
        out = stage / ("Cells-" + key())
        copy_mask(run, out)
        if _read(v.folder / "analysis.json")["table"]:
            for name in ("cells.csv", "measurements.json"):
                shutil.copy2(run / name, out / name)
        if current(v) != run:
            raise ValueError("Analysis changed while copying. Retry the QC refresh.")
        publish(new, out)
        # Explicitly remeasure every pair. Never carry a stale per-cell status.
        return new, pairs

    return _revision(v, dest, operation, log)


def extend(v, src, dest, log=print, **options):
    """Add later acquisitions and compare each repeated marker on the original canvas."""

    def operation(stage):
        new = append(v, src, stage, log=log, **options)
        anchors = qc.anchors(new)
        return new, {
            j: (
                new.meta["alignment"][j].get("reference_channel", anchors[0]),
                anchors[j],
            )
            for j in range(len(v.groups), len(new.groups))
        }

    return _revision(v, dest, operation, log)


def correct(
    v,
    dest,
    reference,
    moving,
    *,
    points=None,
    radius=1536,
    field=None,
    dx=0,
    dy=0,
    reuse=False,
    log=print,
):
    """Optionally retain a fixed mask and refresh all markers from the corrected acquisition."""

    def operation(stage):
        if points is None:
            new = qc.revise(
                v, stage, reference, moving, field=field, dx=dx, dy=dy, log=log
            )
        else:
            from local_registration import revise

            new = revise(v, stage, reference, moving, points, radius, log=log)
        j = new.channels[moving][0]
        prior = current(v) if reuse else None
        if prior:
            seg = _read(prior / "segmentation.json")
            indices = _cycle_indices(new, j)
            if set(seg.get("channels", [])) & {v.names[i] for i in indices}:
                raise ValueError(
                    "This correction affects a segmentation marker. Disable mask reuse and repeat segmentation."
                )
            out = stage / ("Cells-" + key())
            copy_mask(prior, out)
            if (prior / "measurements.json").exists():
                from quant import quantify

                quantify(new, out, prior=prior, refresh=indices, workers=2, log=log)
            publish(new, out)
        return new, {j: (reference, moving)}

    return _revision(v, dest, operation, log)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project")
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--stitched-input", action="store_true")
    p.add_argument("--moving-anchor", type=int)
    p.add_argument(
        "--reference-channel",
        type=int,
        help="Existing global reference marker, starting at zero",
    )
    p.add_argument(
        "--origin-yx",
        type=float,
        nargs=2,
        help="Approximate top-left Y X in native canvas pixels, refined by registration",
    )
    p.add_argument("--series", type=int)
    p.add_argument("--offset-yx", type=float, nargs=2)
    p.add_argument("--device", choices=["cpu", "cuda"])
    p.add_argument("--no-reuse", action="store_true")
    p.add_argument("--names", nargs="+")
    p.add_argument(
        "--correction", choices=["auto", "supplied", "fit", "none"], default="auto"
    )
    p.add_argument("--overlap", type=float, default=10)
    a = p.parse_args()
    args = vars(a)
    v = VirtualImage(args.pop("project"), device=a.device)
    print(
        extend(
            v,
            args.pop("source"),
            args.pop("destination"),
            reuse=not args.pop("no_reuse"),
            **args,
        ).folder
    )
