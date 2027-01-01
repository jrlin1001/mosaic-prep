"""Non-destructive background subtraction on the registered native pixel grid.

Pass a JSON list of rules, e.g. [{"target": 2, "blank": 1, "exposure": 2,
"blank_exposure": 1, "offset": 10}]. Channel indices are zero-based. Exposures
must use the same units. A new list replaces all rules. Use [] to clear them.
"""

import argparse
import base64
import copy
import io
import json
import math
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from segment import sha
from source import save
from virtual import VirtualImage, display


def _factor(rule):
    return rule["exposure"] / rule["blank_exposure"] * rule["scale"]


def normalize(v, rules):
    """Reject typos, chaining and edits to the acquisition registration markers."""
    from registration_qc import anchors

    if not isinstance(rules, list):
        raise TypeError("Background rules must be a list.")
    result = {}
    protected = set(anchors(v))
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) - {
            "target",
            "blank",
            "scale",
            "offset",
            "exposure",
            "blank_exposure",
        }:
            raise ValueError("Invalid background rule or unknown field.")
        target, blank = rule.get("target"), rule.get("blank")
        indices = [target] if blank is None else [target, blank]
        if any(type(i) is not int or not 0 <= i < len(v.channels) for i in indices):
            raise ValueError("Check the zero-based target and blank channel indices.")
        if target in result:
            raise ValueError("Specify only one rule per target.")
        if target in protected:
            raise ValueError("Cannot subtract from a registration anchor.")
        item = {"target": target, "blank": blank}
        for name in ("scale", "exposure", "blank_exposure", "offset"):
            val = rule.get(name, 0 if name == "offset" else 1)
            if type(val) not in (int, float) or not 0 <= val < math.inf:
                raise ValueError(f"Enter a finite nonnegative {name}.")
            if name != "offset" and val <= 0:
                raise ValueError(f"Enter a positive {name}.")
            try:
                item[name] = float(val)
            except OverflowError as exc:
                raise ValueError(f"Out-of-range {name}.") from exc
        if item["offset"] > v.maxval:
            raise ValueError("Offset exceeds the image intensity range.")
        if blank is None:
            if not item["offset"]:
                raise ValueError("Select a blank or set a positive constant offset.")
            if any(item[k] != 1 for k in ("scale", "exposure", "blank_exposure")):
                raise ValueError("Scaling and exposure apply only to a blank channel.")
        if not 0 < _factor(item) <= np.finfo(float).max / v.maxval:
            raise ValueError("Invalid effective background scale.")
        result[target] = item
    if any(r["blank"] in result for r in result.values()):
        raise ValueError(
            "A blank cannot also be a target. Chained subtraction is unsupported."
        )
    return dict(sorted(result.items()))


def affected(v, indices):
    """Include all targets whose blank's registered pixels have changed."""
    changed = set(indices)
    return sorted(
        changed | {i for i, r in v.background.items() if r["blank"] in changed}
    )


def dependencies(v, indices):
    """JSON-safe dependencies for saved QC comparisons."""
    out = []
    for i in sorted(set(indices) & v.background.keys()):
        rule = v.background[i]
        out.append(rule)
        if rule["blank"] is not None:
            j, _ = v.channels[rule["blank"]]
            out.extend([v.groups[j], v.meta["alignment"][j]])
    return out


def _signed(v, rule, pixels, x, y):
    # Both planes have already been flat-field corrected, blended and registered.
    # Cast before arithmetic to prevent unsigned wraparound.
    result = pixels.astype(np.float64)
    result -= rule["offset"]
    if rule["blank"] is not None:
        h, w = pixels.shape
        blank = v._registered(rule["blank"], x, y, w, h, True)
        result -= blank * _factor(rule)
    return result


def _native(v, result):
    np.clip(result, 0, v.maxval, out=result)
    return np.rint(result, out=result).astype(v.dtype)


def subtract(v, rule, pixels, x, y):
    return _native(v, _signed(v, rule, pixels, x, y))


def _png(pixels):
    data = io.BytesIO()
    Image.fromarray(pixels).save(data, format="PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode("ascii")


def preview(v, rule, x, y, w, h):
    """Compare a proposed rule with illumination-corrected input at fixed limits."""
    from tissue_loss import _coverage

    v.verify()
    if any(type(i) is not int for i in (x, y, w, h)) or max(w, h) > 2048:
        raise ValueError("Choose a native pixel region up to 2048 × 2048.")
    item = next(iter(normalize(v, [rule]).values()))
    target, blank = item["target"], item["blank"]
    rect = (x, y, w, h)
    before = v.read(target, *rect, background=False)
    valid = _coverage(v, target, rect)
    if not np.any(valid):
        raise ValueError("The selected region has no target coverage.")
    signed = _signed(v, item, before, x, y)
    below = float(np.mean(signed[valid] < 0))
    after = _native(v, signed)
    missing = (
        0.0 if blank is None else float(np.mean(~_coverage(v, blank, rect)[valid]))
    )
    _, limits = display(before[valid])
    return {
        "before": _png(display(before, limits)[0]),
        "after": _png(display(after, limits)[0]),
        "limits": limits,
        "mean_before": float(before[valid].mean()),
        "mean_after": float(after[valid].mean()),
        "suggested_offset": float(np.percentile(before[valid], 1)),
        "below_zero_fraction": below,
        "missing_blank_fraction": missing,
        "effective_scale": 0.0 if blank is None else _factor(item),
    }


def _reuse(v, new, changed, log):
    from quant import quantify
    from workflow import copy_mask, current, key, publish

    previous = current(v)
    if previous is None:
        raise ValueError("No fixed mask available. Disable reuse.")
    pointer = json.loads((v.folder / "analysis.json").read_text(encoding="utf8"))
    out = new.folder / ("Cells-" + key())
    copy_mask(previous, out)
    seg = json.loads((out / "segmentation.json").read_text(encoding="utf8"))
    inputs = seg.get("channels", [])
    if (
        not isinstance(inputs, list)
        or any(name not in v.names for name in inputs)
        or (not inputs and not seg["model"].startswith("Imported "))
        or set(inputs).intersection(v.names[i] for i in changed)
    ):
        raise ValueError(
            "Mask may depend on a changed marker. Disable reuse and repeat segmentation."
        )
    has_table = (previous / "measurements.json").is_file()
    if (
        pointer["run"] != previous.name
        or pointer["count"] != seg["count"]
        or pointer["model"] != seg["model"]
        or pointer["table"] != has_table
        or has_table != (previous / "cells.csv").is_file()
    ):
        raise ValueError(
            "The saved mask or table metadata changed. Check the original run."
        )
    if has_table:
        log("quant", f"Remeasuring {len(changed)} changed marker(s) on the fixed mask")
        quantify(
            new,
            out,
            prior=previous,
            refresh=changed,
            workers=min(2, v.settings.get("workers", 2)),
            log=log,
        )
    publish(new, out)


def apply(v, destination, rules, *, reuse=False, log=print):
    """Write an independent project snapshot, optionally refreshing a fixed-mask table."""
    from adaptive import _assess, _project_summary
    from workflow import key

    if type(reuse) is not bool:
        raise ValueError("Mask reuse must be explicitly enabled or disabled.")
    target = Path(destination).expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new folder for the background revision.")
    v.verify()
    parent = v.folder / "project.json"
    initial = sha(parent)
    if json.loads(parent.read_text(encoding="utf8")) != v.meta:
        raise ValueError("Parent project changed. Reopen it before editing.")
    active = normalize(v, rules)
    changed = sorted(
        i
        for i in active.keys() | v.background.keys()
        if active.get(i) != v.background.get(i)
    )
    if not changed:
        raise ValueError("No changes to the background rules.")
    meta = copy.deepcopy(v.meta)
    meta["version"] = "1.6.0.dev0"
    meta["settings"]["device"] = v.settings.get("device", "cpu")
    meta["settings"]["background"] = list(active.values())
    meta.setdefault("background_edits", []).append(
        {
            "parent": str(v.folder.resolve()),
            "parent_sha256": initial,
            "changed": changed,
            "rules": list(active.values()),
            "reuse_mask": reuse,
        }
    )
    warning = (
        "Cross-acquisition blank subtraction uses zero outside blank coverage. "
        "Check alignment and exclude missing or lost tissue before interpreting measurements."
    )
    warnings = meta.setdefault("warnings", [])
    if warning in warnings:
        warnings.remove(warning)
    if any(
        r["blank"] is not None and v.channels[r["blank"]][0] != v.channels[i][0]
        for i, r in active.items()
    ):
        warnings.append(warning)
        log("background", warning)
    stage = target.with_name("." + target.name + "-building-" + key())
    stage.mkdir(parents=True)
    try:
        for name in meta.get("fitted_profiles", {}):
            if not re.fullmatch(r"flat_[0-9]+_[0-9]+(?:_dark)?\.tif", name):
                raise ValueError("Invalid fitted profile name.")
            profile = stage / name
            shutil.copy2(v.folder / name, profile)
            stat = profile.stat()
            meta["fitted_profiles"][name] = [stat.st_size, stat.st_mtime_ns]
        save(stage / "project.json", meta)
        new = VirtualImage(stage)
        if reuse:
            _reuse(v, new, changed, log)
        if _project_summary(v):
            _assess(v, new, {}, log)
        new.verify()
        v.verify()
        if sha(parent) != initial:
            raise ValueError("Parent project changed while saving.")
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return VirtualImage(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("destination")
    parser.add_argument("rules", type=Path, help="JSON list of replacement rules")
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="Reuse a verified fixed mask and refresh its existing table",
    )
    parser.add_argument("--device", choices=["cpu", "cuda"])
    args = parser.parse_args()
    parent = VirtualImage(args.project, device=args.device)
    rules = json.loads(args.rules.read_text(encoding="utf8"))
    print(apply(parent, args.destination, rules, reuse=args.reuse).folder)
