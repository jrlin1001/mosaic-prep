"""Planning, reusable processing settings and read-only cohort summaries for Prep."""

import base64
import copy
import io
import threading
from functools import lru_cache
from pathlib import Path

from PIL import Image

import batch
from tiff_storage import PRESETS

_LOCK = threading.Lock()
DEFAULT = dict(
    analysis="off",
    diameter=17,
    grid=2,
    size=256,
    story=8,
    ome=False,
    ome_compression="fast",
    ome_format="tiff",
    mask_compression="none",
    rotation="input",
    correction="input",
    fit="input",
    image_qc=True,
    general_qc=False,
)
_CHOICES = dict(
    ome_compression=PRESETS,
    ome_format=("tiff","pyramid","zarr"),
    mask_compression=PRESETS,
    rotation=("input", "check", "auto", "off"),
    analysis=("off", "quant", "nuclei", "cyto3", "watershed"),
    correction=("input", "fit", "none", "supplied"),
    fit=("input", "off", "rigid", "similarity", "affine", "deformable"),
    story=(0, 1, 2, 4, 8, 16, 32, 64, 128),
)


def recipe(data):
    """Keep saved templates independent of slide identity, paths and hardware."""
    batch._fields(data, DEFAULT)
    cfg = {**DEFAULT, **data}
    for name, choices in _CHOICES.items():
        if cfg[name] not in choices or type(cfg[name]) != type(choices[0]):
            raise ValueError(f"Invalid template value for {name}.")
    for name, low, high in (("grid", 1, 12), ("size", 64, 512), ("diameter", 5, 100)):
        if type(cfg[name]) is not int or not low <= cfg[name] <= high:
            raise ValueError(f"Choose {name} between {low} and {high}.")
    if any(type(cfg[k]) is not bool for k in ("ome", "image_qc", "general_qc")):
        raise ValueError("Invalid export or QC selection.")
    if cfg["ome"]:
        from multiscale import validate
        validate(cfg["ome_format"],cfg["ome_compression"])
    return cfg


def templates(data, directory=None):
    folder = Path(directory) if directory else Path.home() / ".mosaic-prep"
    path = folder / "batch-templates.json"
    with _LOCK:
        if batch._linked(path):
            raise ValueError("Unexpected link in the template store.")
        items = batch._read(path) if path.is_file() else {}
        action = data.get("action", "list")
        if action != "list":
            name = str(data.get("name", "")).strip()
            if not 1 <= len(name) <= 70 or not name.isprintable():
                raise ValueError("Use a template name of 1 to 70 characters.")
            if action == "save":
                if name in items and not data.get("replace"):
                    raise ValueError("Choose a new name or confirm replacement.")
                items[name] = recipe(data["settings"])
            elif action == "delete":
                items.pop(name, None)
            else:
                raise ValueError("Unknown template action.")
            folder.mkdir(parents=True, exist_ok=True)
            batch._write(path, items)
    return {
        "items": [{"name": k, "settings": recipe(v)} for k, v in sorted(items.items())]
    }


def configure(slides, settings=None, device="cpu"):
    """Apply shared settings explicitly. No settings means exact JSON passthrough."""
    slides = copy.deepcopy(slides)
    if settings is not None:
        cfg = recipe(settings)
        if device not in ("cpu", "cuda"):
            raise ValueError("Choose CPU or CUDA.")
        for row in slides:
            opts = row.setdefault("options", {})
            opts["device"] = device
            if row["kind"] == "raw" and cfg["correction"] != "input":
                opts["correction"] = cfg["correction"]
            if row["kind"] == "raw" and cfg["rotation"] != "input":
                opts["rotation"] = cfg["rotation"]
            for name in ("analysis", "image_qc", "story", "ome", "ome_compression", "ome_format"):
                row.pop(name, None)
            method = cfg["analysis"]
            if method == "quant":
                row["analysis"] = dict(mode="quant", measurement={"detail": False})
            elif method != "off":
                row["analysis"] = dict(
                    mode="both",
                    segmentation=dict(model=method, diameter=cfg["diameter"]),
                )
                if cfg["mask_compression"] != "none":
                    row["analysis"]["segmentation"]["mask_compression"] = cfg[
                        "mask_compression"
                    ]
            if cfg["image_qc"]:
                row["image_qc"] = dict(grid=cfg["grid"], size=cfg["size"])
                if cfg["general_qc"]:
                    row["image_qc"]["general"] = True
            if cfg["story"]:
                row["story"] = dict(scale=cfg["story"])
            if cfg["ome"]:
                row["ome"] = True
                if cfg["ome_format"] != "tiff":
                    row["ome_format"] = cfg["ome_format"]
                if cfg["ome_compression"] != "fast":
                    row["ome_compression"] = cfg["ome_compression"]
            if cfg["fit"] == "off":
                row.pop("histology", None)
            elif cfg["fit"] != "input" and "histology" in row:
                row["histology"]["mode"] = cfg["fit"]
    return batch._manifest(dict(slides=slides))


def check_inputs(manifest):
    """Check paths and marker indices before spending time on the first slide."""
    from orion import inspect_base
    from project import overview
    from virtual import VirtualImage

    problems = []
    for row in manifest["slides"]:
        try:
            opts = row["options"]
            kind = row["kind"]
            path = Path(row["path"])
            if not path.exists():
                raise ValueError("Input not found. " + str(path))
            if opts.get("table") and not opts.get("mask"):
                raise ValueError("Select the matching label mask for the cell table.")
            if "pixel" in opts and (
                type(opts["pixel"]) not in (int, float)
                or not 0.001 <= opts["pixel"] <= 1000
            ):
                raise ValueError("Supply a pixel size between 0.001 and 1000 µm.")
            for extra in ("mask", "table"):
                if opts.get(extra) and not Path(opts[extra]).is_file():
                    raise ValueError(f"Missing {extra} file.")
            if "histology" in row and not Path(row["histology"]["path"]).is_file():
                raise ValueError("H&E file not found.")
            if (
                row.get("analysis", {}).get("mode") == "quant"
                and not opts.get("mask")
                and not (kind == "project" and (path / "analysis.json").is_file())
            ):
                raise ValueError(
                    "Quantification requires a label mask. Supply one or choose segmentation."
                )
            if kind == "project":
                v = VirtualImage(path, device="cpu")
                v.verify()
                n = None
                total = len(v.names)
            elif kind == "stitched":
                meta = inspect_base(path, opts.get("series"))
                if not (meta["pixel"] or opts.get("pixel")):
                    raise ValueError("Supply the pixel size in µm.")
                n = total = len(meta["names"])
            else:
                meta = overview(path)
                if opts.get("correction") == "supplied" and not meta["supplied"]:
                    raise ValueError("Missing illumination profiles.")
                if not opts.get("pixel", meta.get("pixel")):
                    raise ValueError("Supply the raw pixel size in µm.")
                n = min(meta["counts"])
                total = sum(meta["counts"])
            anchor = opts.get("anchor", 0)
            if n is not None and (type(anchor) is not int or not 0 <= anchor < n):
                raise ValueError("Check the zero-based DNA index.")
            for a in row.get("append", []):
                later = Path(a["path"])
                if not later.exists():
                    raise ValueError(f"Missing acquisition {later}")
                if a.get("stitched_input"):
                    info = inspect_base(later, a.get("series"))
                    counts = [len(info["names"])]
                else:
                    counts = overview(later)["counts"]
                index = a.get("moving_anchor")
                if index is not None and (
                    type(index) is not int or not 0 <= index < min(counts)
                ):
                    raise ValueError(f"Check the DNA index for {later.name}.")
                total += sum(counts)
            if row.get("histology", {}).get("channel", 0) >= total:
                raise ValueError(
                    "H&E reference channel is outside the assembled slide."
                )
        except Exception as e:
            problems.append(f"{row['id']} · {e}")
    if problems:
        raise ValueError("\n".join(problems[:8]))


def _jpeg(image):
    image.thumbnail((252, 152), Image.Resampling.LANCZOS)
    b = io.BytesIO()
    image.convert("RGB").save(b, format="JPEG", quality=89)
    return base64.b64encode(b.getvalue()).decode("ascii")


@lru_cache(maxsize=128)
def preview(project, stamp):
    """One CPU overview per committed revision. Bound work on whole slides."""
    from virtual import VirtualImage, display

    v = VirtualImage(project, device="cpu")
    v.verify()
    anchor = v.settings.get("anchor", 0)
    # Avoid a level-zero scan of a gigapixel image just for the dashboard.
    w, h = min(v.w, 8192), min(v.h, 8192)
    x, y = (v.w - w) // 2, (v.h - h) // 2
    scale = next(s for s in (1, 2, 4, 8, 16, 32, 64) if max(w, h) / s <= 512)
    a, _ = display(v.read(anchor, x, y, w, h, scale))
    label = v.names[anchor] + (
        " · center crop" if w < v.w or h < v.h else " · overview"
    )
    return _jpeg(Image.fromarray(a)), label


def _under(root, path):
    p = Path(path).resolve()
    if not p.is_relative_to(root):
        raise ValueError("Unexpected path in saved batch.")
    return p


def card(root, slide, thumbs=True):
    """Read only published stage outputs. Missing measurements stay missing."""
    root = Path(root).resolve()
    folder = _under(root, root / slide["id"])
    warnings = []
    result = dict(id=slide["id"], warnings=warnings)
    if not slide.get("project"):
        return result
    project = _under(folder, slide["project"])

    def read(path):
        return batch._read(_under(folder, path))

    data = read(project / "project.json")
    groups = data["groups"]
    result.update(
        channels=sum(len(g["names"]) for g in groups),
        cycles=len(groups),
        shape=data["shape"],
        pixel=data["settings"]["pixel"],
    )
    warnings.extend(data.get("warnings", []))
    if thumbs:
        try:
            stamp = (project / "project.json").stat().st_mtime_ns
            result["if_thumb"], result["caption"] = preview(project, stamp)
        except Exception as e:
            warnings.append(f"Thumbnail unavailable · {e}")
    if (project / "analysis.json").exists():
        result["objects"] = read(project / "analysis.json")["count"]
    if (project / "adaptive" / "summary.json").exists():
        a = read(project / "adaptive" / "summary.json")
        cycles = a["cycles"]
        result.update(
            fields=sum(c["fields"] for c in cycles),
            flagged=sum(c["flagged"] for c in cycles),
            excluded=a.get("blanked_values"),
            loss=max(
                (c["fractions"].get("candidate", 0) for c in cycles), default=None
            ),
        )
        warnings.extend(a.get("warnings", []))
        if result["flagged"]:
            warnings.append(f"{result['flagged']} flagged registrations")
        if result["excluded"]:
            warnings.append(f"{result['excluded']} excluded measurements")
    if slide.get("image_qc") and "image_qc" in slide["done"]:
        q = read(Path(slide["image_qc"]).with_name("summary.json"))
        result.update(
            windows=q["sampled_windows"],
            flagged_channels=q["flagged_channels"],
            markers=[
                dict(
                    marker=c["marker"],
                    flags=c["flags"],
                    focus=c["median_focus"],
                    saturation=c["saturated_fraction"],
                )
                for c in q["channels"]
            ],
        )
        if q.get("schema") == "mosaic-prep.general-qc/1":
            warnings.extend(note for note in q["review"] if note not in warnings)
        elif q["flagged_channels"]:
            warnings.append(
                f"{q['flagged_channels']} channel{'s' if q['flagged_channels'] != 1 else ''} flagged"
            )
    if slide.get("histology") and "histology" in slide["done"]:
        hp = _under(folder, slide["histology"])
        h = read(hp / "summary.json")
        result["he"] = {
            k: h.get(k)
            for k in (
                "score",
                "overlap_fraction",
                "landmark_rms_px",
                "marker",
                "matches",
                "method",
                "section",
                "fit_id",
                "reviewed",
            )
        }
        result["notes"] = []
        for message in h.get("warnings", []):
            if "strongest supported initial fit" in message:
                result["notes"].append(message)
            else:
                warnings.append(message)
        if thumbs:
            with Image.open(_under(hp, hp / "thumb.jpg")) as im:
                result["he_thumb"] = _jpeg(im)
    from batch_decisions import annotate

    annotate(folder, slide, result)
    result["warnings"] = list(dict.fromkeys(map(str, warnings)))
    return result


def cards(output, ids, thumbs=True):
    # Include checkpoint seals while looking up decisions. Never return the
    # internal queue or processing manifest to the dashboard.
    state = batch._load(Path(output).expanduser().resolve())
    rows = []
    for slide in state["slides"]:
        if slide["id"] not in ids:
            continue
        try:
            rows.append(card(output, slide, thumbs))
        except Exception as e:
            rows.append(dict(id=slide["id"], warnings=[f"QC unavailable · {e}"]))
    return {"cards": rows}


def request(action, d):
    import batch_inputs

    if action == "batchReport":
        import batch_report

        return dict(
            data=base64.b64encode(
                batch_report.render(d["output"], d["format"])
            ).decode()
        )
    if action == "batchInputs":
        if not d.get("path", "").strip():
            raise ValueError("Select a directory or file first.")
        path = Path(d["path"]).expanduser().resolve()
        if d["kind"] == "folder":
            return batch_inputs.discover(path)
        if d["kind"] == "sheet":
            return batch_inputs.read_sheet(path)
        return dict(slides=batch._manifest(path)["slides"], warnings=[])
    if action == "batchSheet":
        slides = d.get("slides", [])
        return dict(
            data=base64.b64encode(
                batch_inputs.sheet_bytes(slides, d["format"])
            ).decode()
        )
    if action == "batchTemplates":
        return templates(d)
    if action == "batchCapacity":
        return batch.resources(d["schedule"], d.get("slides"))
    if action == "batchCards":
        return cards(d["output"], d["ids"])
    if action == "batchPlan":
        manifest = configure(d["slides"], d.get("settings"), d.get("device", "cpu"))
        if d.get("check"):
            check_inputs(manifest)
        return manifest
    raise ValueError("Unknown batch manager action.")
