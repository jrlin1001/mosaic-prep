"""Display a saved histology fit on the virtual IF canvas without exporting it."""

from functools import partial
from types import SimpleNamespace

from modality_io import warp_region
from paired import _encode, _rgb, _verified


def _original(record):
    """Keep both origins at the upper left and match physical units only.

    With no companion calibration a pixel is treated as one IF pixel. Retain
    the half-pixel offset at the origin for different acquisition resolutions.
    """
    ratio = (record["moving_pixel"] or record["fixed_pixel"]) / record["fixed_pixel"]
    offset = (ratio - 1) / 2
    return dict(
        record,
        fixed_thumb_shape=record["fixed_shape"],
        moving_thumb_shape=record["moving_shape"],
        transform={"matrix": [[ratio, 0, offset], [0, ratio, offset], [0, 0, 1]]},
    )


def _display_level(slide, record, scale):
    """Use a suitable TIFF pyramid level, preserving the fitted thumbnail frame."""
    if scale == 1 or len(slide.levels) == 1:
        return slide, record
    spacing = record["moving_pixel"] or record["fixed_pixel"]
    step = scale * record["fixed_pixel"] / spacing
    level = max(
        (
            i
            for i, (h, w) in enumerate(slide.levels)
            if h * step >= slide.h and w * step >= slide.w
        ),
        default=0,
    )
    if level == 0:
        return slide, record
    h, w = slide.levels[level]
    # warp_region converts from thumbnail coordinates into the selected
    # source pixel centers. Its normal tile bounds and edge fill still apply.
    view = SimpleNamespace(
        h=h,
        w=w,
        rgb=slide.rgb,
        dtype=slide.dtype,
        _labels=False,
        _open=partial(slide._open, level),
    )
    return view, dict(record, moving_shape=[h, w])


def preview(v, d):
    """Return only the portion corresponding to the current IF preview."""
    rect, scale, aligned = d.get("rect"), d.get("scale"), d.get("aligned")
    if (
        not isinstance(rect, list)
        or len(rect) != 4
        or type(aligned) is not bool
        or type(scale) is not int
        or scale not in (1, 2, 4, 8, 16, 32, 64, 128)
    ):
        raise ValueError("Choose an IF crop, preview scale and alignment state.")
    record, slide, digest = _verified(v, d.get("id"), d.get("digest"))
    if record["fixed_shape"] != [v.h, v.w] or record["moving_shape"] != [
        slide.h,
        slide.w,
    ]:
        raise ValueError("Image geometry changed. Inspect the pair and refit.")
    source, geometry = _display_level(
        slide, record if aligned else _original(record), scale
    )
    # The existing sampler validates bounds and reads intersecting tiles only.
    pixels = warp_region(source, geometry, *rect, scale=scale)
    return {
        "data": _encode(_rgb(pixels)),
        "digest": digest,
        "name": slide.path.name,
        "kind": record["kind"],
        "section": record["section"],
        "marker": record["marker"],
        "calibrated": record["moving_pixel"] is not None,
    }
