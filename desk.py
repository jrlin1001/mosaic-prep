"""Display settings and review notes. No writes to image or analysis data."""

import json
import math
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from segment import sha


def geometry(v, d):
    """Keep the legacy point endpoint and accept bounded native-pixel windows."""
    if "window" in d:
        box = d["window"]
        if (
            not isinstance(box, list)
            or len(box) != 4
            or any(type(i) is not int for i in box)
        ):
            raise ValueError("Expected a pixel rectangle.")
        x, y, w, h = box
        if not (0 <= x < x + w <= v.w and 0 <= y < y + h <= v.h):
            raise ValueError("Outside the slide.")
    elif d.get("point"):
        w, h = min(v.w, 960), min(v.h, 800)
        x, y = [
            max(0, min(n - k, int(a) - k // 2))
            for n, k, a in zip((v.w, v.h), (w, h), d["point"])
        ]
    else:
        x = y = 0
        w, h = v.w, v.h
    scale = 2 ** min(7, max(0, math.ceil(math.log2(max(w, h) / 1152))))
    if math.ceil(w / scale) * math.ceil(h / scale) > 18_000_000:
        raise ValueError("Select a smaller region.")
    return x, y, w, h, scale


def styles(v, d, palette):
    ids = d["channels"]
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 4
        or any(type(i) is not int or not 0 <= i < len(v.names) for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Select 1 to 4 different channels.")
    colors = d.get("colors", palette[: len(ids)])
    gains = d.get("gains", [1] * len(ids))
    if (
        not isinstance(colors, list)
        or not isinstance(gains, list)
        or len(colors) != len(ids)
        or len(gains) != len(ids)
        or any(
            not isinstance(c, str) or not re.fullmatch("[a-fA-F0-9]{6}", c)
            for c in colors
        )
        or any(type(x) not in (int, float) or not 0.1 <= x <= 3 for x in gains)
    ):
        raise ValueError("Invalid marker color or display gain.")
    return zip(ids, colors, gains)


def _path(v, reviews):
    project = v.folder / "project.json"
    digest = sha(project)
    if reviews:
        analysis = v.folder / "analysis.json"
        digest += "-" + (sha(analysis) if analysis.is_file() else "none")
    return v.folder / (
        ".prep-" + ("review-" if reviews else "display-") + digest + ".json"
    )


def _write(path, content):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf8", delete=False
    ) as f:
        temp = Path(f.name)
        try:
            json.dump(content, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        except Exception:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _read(path, field):
    if path.is_symlink():
        raise ValueError("Choose a project with local display and review files.")
    if not path.exists():
        return {field: []}
    saved = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(saved, dict) or not isinstance(saved.get(field), list):
        raise ValueError(
            "Cannot read " + path.name + ". Keep a copy before repairing it."
        )
    return saved


def review(v, d):
    path = _path(v, True)
    obj = _read(path, "events")
    if "key" not in d:
        if not d.get("journalOnly"):
            obj["reports"] = list(saved_scans(v))
        return obj
    key, status, note = d["key"], d.get("status"), d.get("note", "")
    if (
        not isinstance(key, str)
        or not re.fullmatch(r"[a-zA-Z0-9:.+_-]{1,160}", key)
        or status not in ("accepted", "revisit", "pending")
        or not isinstance(note, str)
        or len(note) > 500
    ):
        raise ValueError("Check the field, decision and note (500 characters maximum).")
    obj["events"].append(
        {
            "key": key,
            "status": status,
            "note": note,
            "at": datetime.now(UTC).isoformat(timespec="milliseconds"),
        }
    )
    _write(path, obj)
    return obj


def presets(v, d):
    path = _path(v, False)
    obj = _read(path, "presets")
    if "name" not in d:
        return obj
    name = d["name"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        raise ValueError("Give the channel group a short name.")
    name = name.strip()
    groups = [g for g in obj["presets"] if g["name"] != name]
    if not d.get("remove"):
        if len(groups) >= 100:
            raise ValueError("Remove a group before adding another.")
        list(styles(v, d, []))
        groups.append(
            {
                "name": name,
                "channels": d["channels"],
                "colors": d["colors"],
                "gains": d["gains"],
                "lock": bool(d.get("lock")),
            }
        )
    obj["presets"] = groups
    _write(path, obj)
    return obj


def save_scan(v, report):
    """Bind the display cache to the project and the exact exported QC report."""
    reference, moving = report["reference"], report["moving"]
    path = Path(report["csv"])
    digest = sha(v.folder / "project.json")
    fields = ("reference", "moving", "rows", "median_shift")
    index = {
        "csv": path.name,
        "sha256": sha(path),
        "report": {k: report[k] for k in fields},
    }
    _write(v.folder / f".prep-scan-{digest}-{reference}-{moving}.json", index)


def saved_scans(v):
    digest = sha(v.folder / "project.json")
    for path in v.folder.glob(f".prep-scan-{digest}-*-*.json"):
        if path.is_symlink():
            continue
        try:
            saved = json.loads(path.read_text(encoding="utf8"))
            name = saved["csv"]
            if not re.fullmatch(r"Registration-[0-9a-f-]+\.csv", name):
                continue
            csv = v.folder / name
            if csv.is_symlink() or sha(csv) != saved["sha256"]:
                continue
            yield saved["report"]
        except (ValueError, OSError, TypeError, KeyError):
            # A deleted/moved report never prevents the user from rescanning.
            continue


def image_report(v):
    """Use only the most recent complete survey for this exact assembly."""
    digest = sha(v.folder / "project.json")
    for sub in sorted(v.folder.glob("ImageQC-*"), reverse=True):
        if not re.fullmatch(r"ImageQC-[0-9]{8}-[0-9]{6}-[a-f0-9]{4}", sub.name):
            continue
        path = sub / "summary.json"
        page = sub / "index.html"
        if (
            sub.is_symlink()
            or path.is_symlink()
            or page.is_symlink()
            or not page.is_file()
        ):
            continue
        try:
            report = json.loads(path.read_text(encoding="utf8"))
            if (
                report["project_sha256"] != digest
                or report["schema"] != "mosaic-prep.image-qc/1"
                or [c["marker"] for c in report["channels"]] != v.names
            ):
                continue
            return {
                "url": sub.name + "/index.html",
                "sampled": report["sampled_windows"],
                "box": report["preview_xywh"],
                "flags": [c["flags"] for c in report["channels"]],
            }
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return None
