"""Prepare a reviewable H&E fit on an isolated batch project snapshot."""

import base64
import io
from html import escape
from pathlib import Path

from PIL import Image

import multimodal
import paired
from source import save


def validate(opts):
    """Require explicit local companion data. Approval is never a batch option."""
    if not isinstance(opts, dict) or set(opts) - {"path", "channel", "mode", "section"}:
        raise ValueError("Histology accepts path, channel, mode and section.")
    if not isinstance(opts.get("path"), str) or not opts["path"].strip():
        raise ValueError("Specify the H&E image path.")
    if type(opts.get("channel", 0)) is not int or opts.get("channel", 0) < 0:
        raise ValueError("Choose a zero-based DNA channel for H&E registration.")
    if opts.get("section", "same") not in ("same", "serial"):
        raise ValueError("Choose same or serial section for H&E.")
    if opts.get("mode", "affine") not in multimodal.MODES:
        raise ValueError("Choose rigid, similarity, affine or deformable registration.")


def _page(s):
    rms = s["landmark_rms_px"]
    residual = "Unavailable" if rms is None else f"{rms:.2f} thumbnail px"
    messages = "".join("<li>" + escape(msg) + "</li>" for msg in s["warnings"])
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>H&amp;E review · Mosaic Prep</title>
<style>
body{{margin:auto;max-width:62rem;background:#191b23;color:#f6f6fc;font:16px/1.5 system-ui;padding:1rem}}
a,strong{{color:#67e4cf}} h1{{line-height:1.2}} p{{margin:.65rem 0}} img{{width:100%;display:block}}
figure{{margin:1em 0;position:relative}} figure img+img{{position:absolute;inset:0;opacity:.5}}
input{{width:100%;accent-color:#bfaaff}} label{{display:flex;justify-content:space-between}}
</style>
<h1>{escape(s["marker"])} and H&amp;E</h1>
<p><strong>Automatic fit · Awaiting review</strong> &nbsp; {escape(s["section"].capitalize())} section</p>
<p>{escape(s["method"])} · Structural agreement {s["score"]:.3f} · Overlap {s["overlap_fraction"]:.1%}
· {s["matches"]} matches · RMS residual {residual}</p>
<ul>{messages}</ul>
<label for="blend"><span>DNA</span><span>Registered H&amp;E</span></label>
<input id="blend" type="range" min="0" max="100" value="50" aria-label="Registered H&amp;E opacity">
<figure><img src="fixed.png" alt="Fixed nuclear marker"><img id="he" src="aligned.png" alt="Registered H&amp;E"></figure>
<p><a href="moving.png">Original H&amp;E thumbnail</a> · <a href="summary.json">Fit summary</a></p>
<p>These images are previews. The landmark residual measures agreement at the fitted points.
Open the <strong>project</strong> folder in Mosaic Prep, choose <strong>Assemble → Pair H&amp;E / IHC</strong>
and inspect native crops across the slide before export.</p>
<script>document.getElementById('blend').oninput=function(){{document.getElementById('he').style.opacity=this.value/100}}</script>
</html>"""


def run(v, folder, opts, log=print):
    """Register on a copy. Never write to a prior checkpoint or approve transfers."""
    from batch import _copy

    validate(opts)
    folder = Path(folder)
    if any(folder.iterdir()):
        raise FileExistsError("Use an empty histology stage folder.")
    channel = opts.get("channel", v.settings["anchor"])
    if channel >= len(v.names):
        raise ValueError("Choose a DNA channel present in this slide.")
    # Use the normal pair workflow so the fit can be reopened, independently
    # verified and, after human review, exported from the slide workspace.
    project = _copy(v, folder / "project", True)
    args = (project, opts["path"], channel)
    identity = paired.inspect_pair(*args, log=log)["identity"]
    result = paired.fit(
        *args,
        identity=identity,
        mode=opts.get("mode", "affine"),
        kind="H&E",
        section=opts.get("section", "same"),
        log=log,
    )
    summary = dict(
        schema="mosaic-prep.batch-histology/1",
        reviewed=False,
        fit_id=result["id"],
        digest=result["digest"],
        channel=channel,
        marker=result["marker"],
        section=result["section"],
        matches=result["matches"],
        residual_units="fixed thumbnail pixels",
        **result["fit"],
    )
    for name in ("fixed", "moving", "aligned"):
        data = base64.b64decode(result[name].split(",", 1)[1], validate=True)
        (folder / f"{name}.png").write_bytes(data)
        if name == "aligned":
            with Image.open(io.BytesIO(data)) as thumb:
                thumb.thumbnail((320, 320), Image.Resampling.LANCZOS)
                thumb.convert("RGB").save(folder / "thumb.jpg", quality=88)
    save(folder / "summary.json", summary)
    (folder / "index.html").write_text(_page(summary), encoding="utf8")
    log("Pair images", "Saved automatic H&E fit for visual review")
