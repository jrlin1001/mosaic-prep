"""Offline cohort QC snapshots. Exports never include source paths or error logs."""

import csv
import io
import re
from datetime import UTC, datetime
from html import escape

import batch
import batch_manager


def _utc(stamp):
    if stamp is None:
        return ""
    return datetime.fromtimestamp(stamp, tz=UTC).isoformat(timespec="seconds")


def _label(value):
    # A user-supplied marker may itself be a filename or a formula.
    name = " ".join(str(value).split())
    if re.search(r"[/\\]", name):
        return "[redacted]"
    return name[:160]


def _summary(slide, card, stamp):
    he = card.get("he") or {}
    decision = card.get("review") or {}
    review = ""
    if he:
        review = {"approved": "Approved", "revisit": "Revisit"}.get(
            decision.get("he"), "Reviewed" if he.get("reviewed") else "Awaiting review"
        )
    elif "histology" in slide.get("steps", []):
        review = "Unavailable" if "histology" in slide.get("done", []) else "No fit yet"
    markers = []
    for channel in card.get("markers", []):
        if channel["flags"]:
            markers.append(f"{_label(channel['marker'])} ({_label(channel['flags'])})")
    row = {
        "slide_id": _label(slide["id"]),
        "status": _label(slide["status"]),
        "started_utc": _utc(slide.get("started_at")),
        "elapsed_s": slide.get("elapsed_s") if slide.get("started_at") else None,
        "cycles": card.get("cycles"),
        "channels": card.get("channels"),
        "objects": card.get("objects"),
        "registration_fields": card.get("fields"),
        "registration_flags": card.get("flagged"),
        "max_candidate_loss_fraction": card.get("loss"),
        "excluded_measurements": card.get("excluded"),
        "sampled_windows": card.get("windows"),
        "flagged_channels": card.get("flagged_channels"),
        "channel_flags": " | ".join(markers),
        "qc_notices": len(card.get("warnings", [])),
        "slide_qc": decision.get("qc", "").capitalize(),
        "qc_reviewed_utc": decision.get("saved_utc", ""),
        "he_fit": review,
        "he_section": _label(he.get("section") or ""),
        "he_reference": _label(he.get("marker") or ""),
        "he_score": he.get("score"),
        "he_overlap_fraction": he.get("overlap_fraction"),
        "he_landmark_rms_thumbnail_px": he.get("landmark_rms_px"),
        "he_matches": he.get("matches"),
        "exported_utc": stamp,
    }
    return row


def _csv(rows):
    f = io.StringIO(newline="")
    writer = csv.writer(f)
    writer.writerow(rows[0])
    for row in rows:
        writer.writerow(
            "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
            for v in row.values()
        )
    return f.getvalue().encode("utf-8-sig")


_STYLE = """
* {box-sizing:border-box}
body {margin:2rem auto;padding:0 1rem;max-width:72rem;font:15px/1.5 system-ui,sans-serif;color:#20223a}
h1,h2,p {margin:.3rem 0} h1 {font-size:1.8rem;letter-spacing:-.03em}
header {padding:1.2rem 1.5rem;background:#212038;color:#f9faff;border-radius:14px}
header small {color:#71f0d6;font-weight:650} h2 {font-size:1.15rem;overflow-wrap:anywhere}
article {border:1px solid #d8dae7;border-radius:12px;break-inside:avoid;padding:1rem;margin:1rem 0}
b {background:#e8f6f4;color:#116658;padding:.25rem .55rem;border-radius:5px;font-size:.83rem}
b.warn {background:#ffefce;color:#754100} b.fail {background:#ffe5eb;color:#a21646}
div {display:flex;align-items:center;flex-wrap:wrap;gap:.55rem}
figure {margin:.5rem 0 0;flex:1 1 10rem;overflow-wrap:anywhere}
img {display:block;object-fit:contain;max-width:100%;width:100%;height:145px;background:#141827;border-radius:6px}
small,figcaption,footer {font-size:.84rem;color:#545870}
section {flex:2 1 20rem;overflow-wrap:anywhere}
@media print {body {margin:0;font-size:11pt}header {background:#fff;color:#151528}header small {color:#116658}}
"""


def _tile(row, card):
    def value(key, fmt=""):
        v = row[key]
        return "—" if v is None else escape(format(v, fmt))

    state = value("status")
    badge = "fail" if state == "failed" else "warn" if state != "complete" else ""
    started = row["started_utc"].replace("T", " ").replace("+00:00", " UTC")
    html = [
        f'<article><div><h2>{value("slide_id")}</h2><b class="{badge}">{state}</b>',
    ]
    if row["he_fit"]:
        tone = "" if row["he_fit"] in ("Reviewed", "Approved") else "warn"
        html.append(f'<b class="{tone}">H&amp;E · {value("he_fit")}</b>')
    if row["slide_qc"]:
        tone = "" if row["slide_qc"] == "Approved" else "warn"
        html.append(f'<b class="{tone}">Slide QC · {value("slide_qc")}</b>')
    if row["qc_notices"]:
        html.append(f'<b class="warn">QC notices · {value("qc_notices")}</b>')
    html.append("</div><div>")
    for key, label in (("if_thumb", card.get("caption") or "IF"), ("he_thumb", "Registered H&E")):
        if card.get(key):
            caption = escape(_label(label))
            html.append(
                f'<figure><img alt="{caption}" src="data:image/jpeg;base64,{escape(card[key])}">'
                f'<figcaption>{caption}</figcaption></figure>'
            )
    html.append(
        f'<section><p>{value("cycles")} cycles · {value("channels")} channels · {value("objects", ",")} objects</p>'
        f'<p>Registration flags {value("registration_flags")} / {value("registration_fields")}<br>'
        f'Channel flags {value("flagged_channels")} · Excluded measurements {value("excluded_measurements")}<br>'
        f'Peak candidate tissue loss {value("max_candidate_loss_fraction", ".1%")}</p>'
    )
    if row["channel_flags"]:
        html.append(f'<p>{value("channel_flags")}</p>')
    if card.get("he"):
        html.append(
            f'<p>H&amp;E · {value("he_section")} section · {value("he_reference")}<br>'
            f'Overlap {value("he_overlap_fraction", ".1%")} · Landmark RMS '
            f'{value("he_landmark_rms_thumbnail_px", ".2f")} thumbnail px</p>'
        )
    if row["started_utc"]:
        html.append(f'<small>Started {started} · {value("elapsed_s", ".1f")} s</small>')
    html.append("</section></div></article>")
    return "".join(html)


def render(output, format):
    """Return a UTF-8 document from the last recorded state of a local queue."""
    kind = format.lower().lstrip(".")
    if kind not in ("csv", "html"):
        raise ValueError("Choose CSV or HTML for cohort QC.")
    state = batch.status(output)
    slides = state["slides"]
    if not slides:
        raise ValueError("No slides in this batch.")
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    data = batch_manager.cards(output, [s["id"] for s in slides], thumbs=kind == "html")
    cards = {c["id"]: c for c in data["cards"]}
    rows = [_summary(s, cards[s["id"]], stamp) for s in slides]
    if kind == "csv":
        return _csv(rows)
    complete = sum(r["status"] == "complete" for r in rows)
    waiting = sum(r["he_fit"] == "Awaiting review" for r in rows)
    flagged = sum(bool(r["flagged_channels"] or r["registration_flags"]) for r in rows)
    snapshot = stamp.replace("T", " ").replace("+00:00", " UTC")
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>Cohort QC · Mosaic Prep</title><style>{_STYLE}</style>
<header><small>MOSAIC PREP · {escape(state['version'])}</small><h1>Cohort quality control</h1>
<p>{complete} of {len(slides)} slides complete · {flagged} with registration or channel flags · {waiting} H&amp;E fits awaiting review</p>
<p>Snapshot {snapshot}</p></header>
<p>Missing values appear as —. Inspect flagged tissue regions and automatic H&amp;E fits in Prep.
Landmark errors are measured at fitted points. See the local project for full notices.</p>"""
    page += "".join(_tile(row, cards[s["id"]]) for row, s in zip(rows, slides))
    return (page + "<footer>Includes slide identifiers and available tissue previews. Review before sharing.</footer></html>").encode()
