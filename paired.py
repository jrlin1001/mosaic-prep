"""Reviewable histology registration with immutable fits and separate exports."""

import base64
import hashlib
import io
import json
import math
import re
import shutil
from datetime import datetime, timezone
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

import multimodal
from modality_io import Slide, export_bundle, export_image, warp_region
from segment import sha
from source import save
from story import make_story
from virtual import display
from workflow import key

PAIR = re.compile(r"Pair-\d{8}-\d{6}-[a-f0-9]{6}")
SCHEMA = "mosaic-prep.pair/1"


def history(v):
    return [
        p.name
        for p in sorted(v.folder.glob("Pair-*"), reverse=True)
        if PAIR.fullmatch(p.name)
        and not p.is_symlink()
        and (p / "transform.json").is_file()
    ]


def _rgb(a):
    if a.ndim == 2:
        return cv2.cvtColor(display(a)[0], cv2.COLOR_GRAY2RGB)
    if a.dtype == np.uint8:
        return a
    # One scale for all color channels preserves stain balance.
    return np.clip(
        a.astype(np.float32) * (255 / max(1, np.percentile(a, 99.95))), 0, 255
    ).astype(np.uint8)


def _encode(a):
    out = io.BytesIO()
    Image.fromarray(a).save(out, format="PNG", compress_level=2)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def _identity(v):
    v.verify()
    payload = (v.folder / "project.json").read_bytes()
    if json.loads(payload) != v.meta:
        raise ValueError("The active project changed. Reopen it before registration.")
    return hashlib.sha256(payload).hexdigest()


@lru_cache(maxsize=1)
def _fixed(v, channel, project):
    # Match Slide.thumbnail's pixel-center convention even at partial tile edges.
    ratio = max(max(v.w, v.h) / 1500, 1)
    h, w = [max(1, round(n / ratio)) for n in (v.h, v.w)]
    step = max(1, int(1536 / max(v.h / h, v.w / w)))
    out = np.empty((h, w), v.dtype)
    for y in range(0, h, step):
        y1 = min(h, y + step)
        t, b = round(y * v.h / h), round(y1 * v.h / h)
        for x in range(0, w, step):
            x1 = min(w, x + step)
            l, r = round(x * v.w / w), round(x1 * v.w / w)
            out[y:y1, x:x1] = cv2.resize(
                v.read(channel, l, t, r - l, b - t),
                (x1 - x, y1 - y),
                interpolation=cv2.INTER_AREA,
            )
    return out


@lru_cache(maxsize=1)
def _moving(path, size, mtime_ns):
    return Slide(path).thumbnail()


def _inputs(v, path, channel, pixel, log):
    if type(channel) is not int or not 0 <= channel < len(v.names):
        raise ValueError("Choose a fixed DNA marker.")
    slide = Slide(path)
    project = _identity(v)
    moving_pixel = slide.pixel if pixel is None else pixel
    if moving_pixel is not None and (
        type(moving_pixel) not in (float, int) or not 0 < moving_pixel < 1e4
    ):
        raise ValueError("Use a positive pixel size in micrometers.")
    log("Pair images", "Reading the DNA and companion thumbnails")
    a, b = _fixed(v, channel, project), _moving(**slide.stamp)
    slide.verify()
    if _identity(v) != project:
        raise ValueError("The source changed while preparing thumbnails.")
    record = dict(
        schema=SCHEMA,
        project_sha256=project,
        source=slide.stamp,
        channel=channel,
        marker=v.names[channel],
        fixed_shape=[v.h, v.w],
        moving_shape=[slide.h, slide.w],
        fixed_thumb_shape=list(a.shape),
        moving_thumb_shape=list(b.shape[:2]),
        fixed_pixel=v.settings["pixel"],
        moving_pixel=moving_pixel,
    )
    record["identity"] = hashlib.sha256(
        json.dumps(record, sort_keys=True).encode()
    ).hexdigest()
    return record, a, b


def _preview(record, a, b):
    result = dict(
        fixed=_encode(display(a)[0]),
        moving=_encode(_rgb(b)),
        **{
            k: record[k]
            for k in (
                "source",
                "channel",
                "marker",
                "fixed_shape",
                "moving_shape",
                "moving_pixel",
                "fixed_pixel",
                "identity",
            )
        },
    )
    if "transform" in record:
        t = record["transform"]
        result.update(
            aligned=_encode(multimodal.warp(t, _rgb(b))),
            fit={
                k: t[k]
                for k in (
                    "mode",
                    "method",
                    "score",
                    "overlap_fraction",
                    "landmark_rms_px",
                    "confidence",
                    "warnings",
                )
            },
            section=record["section"],
            kind=record["kind"],
            matches=len(t["fixed_points"]),
        )
    return result


def inspect_pair(v, path, channel, *, pixel=None, log=print):
    return _preview(*_inputs(v, path, channel, pixel, log))


def fit(
    v,
    path,
    channel,
    *,
    identity,
    mode="affine",
    pixel=None,
    kind="H&E",
    section="same",
    fixed_points=None,
    moving_points=None,
    log=print,
):
    if section not in ("same", "serial") or kind not in ("H&E", "IHC", "Other"):
        raise ValueError("Specify the stain and section relationship.")
    record, a, b = _inputs(v, path, channel, pixel, log)
    if record["identity"] != identity:
        raise ValueError(
            "Images, channel or calibration changed. Inspect again before fitting."
        )
    ratio = (record["moving_pixel"] or record["fixed_pixel"]) / record["fixed_pixel"]
    for field, image in (("moving_shape", b), ("fixed_shape", a)):
        value = math.sqrt(math.prod(record[field]) / math.prod(image.shape[:2]))
        ratio = ratio * value if field == "moving_shape" else ratio / value
    t = multimodal.register(
        a,
        b,
        mode=mode,
        fixed_points=fixed_points,
        moving_points=moving_points,
        scale=ratio,
        log=log,
    )
    if record["moving_pixel"] is None:
        t["warnings"].append(
            "No companion calibration. Initial search assumes equal native pixel sizes."
        )
    if section == "serial":
        t["warnings"].append(
            "Adjacent sections contain different cells. Transfer regions for review only."
        )
    record.update(
        transform=t,
        section=section,
        kind=kind,
        created=datetime.now(timezone.utc).isoformat(),
    )
    result = _preview(record, a, b)
    dest = v.folder / ("Pair-" + key())
    dest.mkdir()
    try:
        file = dest / "transform.json"
        save(file, record)
        digest = sha(file)
        (dest / "transform.sha256").write_text(digest + "\n", encoding="ascii")
        _verified(v, dest.name, digest)
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return dict(result, id=dest.name, digest=digest, path=str(dest))


def _verified(v, id, digest=None):
    if not isinstance(id, str) or not PAIR.fullmatch(id):
        raise ValueError("Choose a saved fit.")
    folder = v.folder / id
    path = folder / "transform.json"
    checksum = folder / "transform.sha256"
    if any(p.is_symlink() for p in (folder, path, checksum)):
        raise ValueError("Choose local registration files.")
    data = path.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != checksum.read_text(encoding="ascii").strip() or (
        digest is not None and digest != actual
    ):
        raise ValueError("Fit changed. Refit and review before exporting.")
    record = json.loads(data)
    if record["schema"] != SCHEMA or _identity(v) != record["project_sha256"]:
        raise ValueError("Fit does not match the current project.")
    slide = Slide(record["source"]["path"])
    if slide.stamp != record["source"]:
        raise ValueError("Companion image changed. Inspect and refit.")
    return record, slide, actual


def load(v, id, log=print):
    r, s, digest = _verified(v, id)
    now, a, b = _inputs(v, s.path, r["channel"], r["moving_pixel"], log)
    if now["identity"] != r["identity"]:
        raise ValueError("Thumbnail geometry changed. Refit before review.")
    return dict(_preview(r, a, b), id=id, digest=digest, path=str(v.folder / id))


def detail(v, id, digest, x, y):
    """Show a native-resolution fixed crop and resampled companion for review."""
    record, slide, _ = _verified(v, id, digest)
    if any(type(i) is not int or not 0 <= i < n for i, n in ((x, v.w), (y, v.h))):
        raise ValueError("Click within the fixed image.")
    w, h = min(512, v.w), min(512, v.h)
    left, top = min(v.w - w, max(0, x - w // 2)), min(v.h - h, max(0, y - h // 2))
    a = v.read(record["channel"], left, top, w, h)
    b = warp_region(slide, record, left, top, w, h)
    return dict(
        fixed=_encode(display(a)[0]), aligned=_encode(_rgb(b)), rect=[left, top, w, h]
    )


def export(
    v,
    id,
    *,
    digest,
    reviewed=False,
    points=None,
    mask=None,
    rois=None,
    inverse=False,
    image=False,
    story=False,
    scale=4,
    channels=None,
    log=print,
):
    """Write only new files. The stored registration and source images remain untouched."""
    if reviewed is not True or not digest:
        raise ValueError(
            "Review the overlay, local agreement and native landmarks before export."
        )
    r, s, _ = _verified(v, id, digest)
    if r["section"] == "serial" and (mask or points):
        raise ValueError("Cell and label transfer is disabled across serial sections.")
    if not any((points, mask, rois, image, story)):
        raise ValueError("Choose a story, registered image, or files to map.")
    dest = v.folder / id / ("Export-" + key())
    dest.mkdir()
    files = []
    counts = {}
    try:
        if any((points, mask, rois)):
            mapped = export_bundle(
                r,
                dest / "mapped",
                points=points,
                mask=mask,
                rois=rois,
                inverse=inverse,
                log=log,
            )
            files.extend("mapped/" + n for n in mapped["files"])
            counts = mapped["counts"]
        if image:
            files.append(export_image(s, r, dest / "registered.ome.tif", log=log).name)
        if story:
            if (
                type(scale) is not int
                or scale not in (1, 2, 4, 8, 16, 32, 64, 128)
                or math.ceil(v.w / scale) * math.ceil(v.h / scale) > 18_000_000
            ):
                raise ValueError("Increase the story downsampling factor.")
            channels = channels or [r["channel"]]
            if any(
                type(ch) is not int or not 0 <= ch < len(v.names) for ch in channels
            ):
                raise ValueError("Choose IF channels from the active project.")
            companion = _rgb(warp_region(s, r, 0, 0, v.w, v.h, scale=scale))
            label = r["kind"] + (
                " · serial section" if r["section"] == "serial" else " · registered"
            )
            make_story(
                v,
                dest / "paired.html",
                "IF and " + label,
                channels,
                scale,
                log,
                companion=(label, companion),
            )
            files.append("paired.html")
        _verified(v, id, digest)
        result = dict(
            files=files,
            counts=counts,
            transform_sha256=digest,
            reviewed_at=datetime.now(timezone.utc).isoformat(),
            section=r["section"],
            mapping=("IF to companion" if inverse else "companion to IF")
            if any((points, mask, rois))
            else None,
            image_canvas="IF" if story or image else None,
        )
        save(dest / "review.json", result)
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return dict(result, path=str(dest))
