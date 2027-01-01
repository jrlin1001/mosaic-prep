"""Local, read-only batch input discovery and flat CSV / XLSX exchange."""

import csv
import io
import json
import math
import posixpath
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

COLUMNS = (
    "id",
    "kind",
    "path",
    "cycle",
    "anchor",
    "he",
    "he_channel",
    "section",
    "mode",
    "mask",
    "mask_kind",
    "table",
    "pixel",
    "correction",
)
ALIASES = {
    "sample": "id",
    "sample_id": "id",
    "slide": "id",
    "slide_id": "id",
    "type": "kind",
    "input": "path",
    "image": "path",
    "round": "cycle",
    "dna": "anchor",
    "dna_channel": "anchor",
    "he_path": "he",
    "histology": "he",
    "mask_path": "mask",
    "table_path": "table",
}
_MAX_SIZE = 16 * 1024 * 1024
_MAX_ROWS = 10000
_IF = {".tif", ".tiff"}
_COMPANION = _IF | {".jpeg", ".jpg", ".png", ".svs", ".ndpi"}
_CYCLE = re.compile(
    r"(?:^|[ ._-])(?:cycle|round|cyc|c)[ ._-]?(\d{1,6})$", re.IGNORECASE
)
_SIDE = re.compile(
    r"(?:^|[ ._-])(h[&_ -]?e|histology|labels?|masks?|nuclei|cells|measurements)$",
    re.IGNORECASE,
)
_DNA = re.compile(
    r"Hoechst|DAPI|(?:^|[^a-z])DNA(?:[^a-z]|$)|Nucle(us|i)", re.IGNORECASE
)
_TILE = re.compile(r"r\d+[_\- ]*c\d+(?!\d)", re.IGNORECASE)
_LIMIT_MSG = "Use a sample sheet of at most 10,000 rows and 16 MiB uncompressed."


def _id(value):
    if (
        not re.fullmatch(r"[a-zA-Z\d][a-zA-Z0-9_.-]{0,63}", value, re.ASCII)
        or value.endswith(".")
        or value.lower() == "batch.json"
        or re.fullmatch(
            r"con|prn|aux|nul|com[0-9]|lpt[0-9]", value.split(".")[0], re.IGNORECASE
        )
    ):
        raise ValueError(
            f"Invalid slide ID {value!r}. Use 1–64 letters, digits, dots, underscores or hyphens."
        )
    return value


def _integer(value, field):
    if not re.fullmatch(r"[0-9]{1,8}(?:\.0+)?", str(value)):
        raise ValueError(f"Use a nonnegative integer for {field}.")
    return int(str(value).split(".")[0])


def _slide(tag, items, opts, pair=None):
    items.sort(key=lambda item: item[0])
    if len({n for n, *_ in items}) < len(items):
        raise ValueError(
            "Duplicate acquisition number. Specify one unique cycle per input."
        )
    if len({path for _, _, path, _ in items}) < len(items):
        raise ValueError("The same acquisition was selected more than once.")
    _, kind, path, anchor = items[0]
    if kind != "project":
        opts["anchor"] = anchor
    slide = {"id": _id(tag), "kind": kind, "path": path, "options": opts, "append": []}
    for _, k, p, a in items[1:]:
        if k == "project":
            raise ValueError("Only the first acquisition can be an existing project.")
        slide["append"].append(
            {"path": p, "stitched_input": k == "stitched", "moving_anchor": a}
        )
    if pair:
        if pair["path"] in {p for _, _, p, _ in items}:
            raise ValueError("Select a separate H&E image.")
        slide["histology"] = pair
    return slide


def _inspect(p, kind):
    """Read headers without materializing tissue images."""
    if kind == "project":
        with (p / "project.json").open(encoding="utf-8-sig") as f:
            m = json.load(f)
        if not all(k in m for k in ("groups", "settings", "alignment", "shape")):
            raise ValueError("Invalid project metadata.")
        return kind, int(m["settings"]["anchor"]), {}, []
    if kind == "stitched":
        from orion import inspect_base

        try:
            meta = inspect_base(p)
        except ValueError as exc:
            # Equal-sized OME scenes need stage positions to be treated as tiles.
            if not p.is_file() or "Several scenes" not in str(exc):
                raise
            return _inspect(p, "raw")
        opts = {}
        names = meta["names"]
    else:
        from project import overview

        meta = overview(p)
        opts = {"correction": "supplied"} if meta["supplied"] else {}
        names = meta["names"][: meta["counts"][0]]
    notes = []
    if not meta["pixel"]:
        notes.append(f"{p.name} lacks calibration. Supply pixel size in µm.")
    dna = [i for i, name in enumerate(names) if _DNA.search(name)]
    if len(dna) != 1:
        notes.append(f"{p.name} has no unique DNA marker. Confirm the anchor channel.")
    return kind, dna[0] if dna else 0, opts, notes


def _candidates(root, warnings):
    # Keep sample and project folders atomic, so masks, QC images and flatfields
    # nested under an existing project never become independent slides.
    pending = [root]
    while pending:
        folder = pending.pop()
        try:
            entries = sorted(
                (p for p in folder.iterdir() if not p.name.startswith(".")),
                key=lambda p: p.name.casefold(),
            )
        except OSError as exc:
            warnings.append(f"{folder}: {exc}")
            continue
        clean = []
        for p in entries:
            if p.is_symlink() or getattr(p, "is_junction", lambda: False)():
                warnings.append(f"Skipped link {p}.")
            else:
                clean.append(p)
        files = [p for p in clean if p.is_file()]
        dirs = [p for p in clean if p.is_dir()]
        project = folder / "project.json" in files
        if folder / "batch.json" in files:
            try:
                with (folder / "batch.json").open(encoding="utf-8-sig") as f:
                    if "manifest_sha256" in json.load(f):
                        warnings.append(
                            f"Skipped saved batch {folder.name}. Use Resume."
                        )
                        continue
            except (ValueError, OSError, TypeError):
                warnings.append(f"Ignored invalid batch.json in {folder}.")
        grid = any(p.suffix.lower() in _IF and _TILE.search(p.name) for p in files)
        if not grid:
            for p in dirs:
                if re.fullmatch(r"cycle[_-]?\d+", p.name, re.IGNORECASE):
                    try:
                        grid = any(_TILE.search(f.name) for f in p.iterdir())
                    except OSError as exc:
                        warnings.append(f"{p}: {exc}")
                    if grid:
                        break
        raw = folder / "raw" in dirs or grid
        channel_folder = folder / "markers.csv" in files and any(
            p.suffix.lower() in _IF for p in files
        )
        if project or raw or channel_folder:
            kind = "project" if project else ("raw" if raw else "stitched")
            yield folder, folder.name, kind, 0, folder
        else:
            pending.extend(
                p for p in reversed(dirs) if p.name.lower() != "illumination"
            )
        for p in files:
            suffix = p.suffix.lower()
            if suffix not in _COMPANION | {".csv"}:
                continue
            stem = re.sub(r"\.ome$", "", p.stem, flags=re.IGNORECASE)
            side = _SIDE.search(stem)
            if side:
                role = side[1].lower()
                if suffix == ".csv" and role in ("cells", "measurements"):
                    role = "table"
                elif role.startswith("h") and suffix in _COMPANION:
                    role = "he"
                elif role != "measurements" and suffix in _IF:
                    role = "mask"
                else:
                    continue
                yield folder, stem[: side.start()], role, 0, p
            elif (
                not project
                and not raw
                and not channel_folder
                and folder != root
                and re.fullmatch(r"h[&_ -]?e|histology", folder.name, re.IGNORECASE)
                and suffix in _COMPANION
            ):
                yield folder.parent, stem, "he", 0, p
            elif not (raw or project or channel_folder) and suffix in _IF:
                cycle = _CYCLE.search(stem)
                parent, tag = folder, stem
                if cycle:
                    tag = stem[: cycle.start()] or folder.name
                elif _CYCLE.fullmatch(folder.name) and folder != root:
                    cycle, parent = _CYCLE.fullmatch(folder.name), folder.parent
                yield parent, tag, "stitched", int(cycle[1]) if cycle else 0, p


def discover(path):
    """Suggest inputs, retaining warnings and skipping ambiguous associations."""
    root = Path(path).expanduser().resolve()
    if not str(path).strip() or not root.is_dir():
        raise ValueError("Choose an existing cohort or sample folder.")
    if root.name == "raw" and (root.parent / "markers.csv").is_file():
        root = root.parent
    warnings, slides = [], []
    groups = defaultdict(lambda: defaultdict(list))
    extras = []
    for folder, tag, kind, n, p in _candidates(root, warnings):
        if kind in {"mask", "table", "he"}:
            extras.append((folder, tag, kind, p))
        else:
            groups[folder][tag].append((n, kind, p))
    companions = defaultdict(lambda: defaultdict(list))
    for folder, tag, kind, p in extras:
        tags = groups[folder]
        match = [t for t in tags if not tag or t.casefold() == tag.casefold()]
        if len(match) == 1:
            companions[(folder, match[0])][kind].append(p)
        else:
            warnings.append(
                f"Unmatched or ambiguous {kind} file {p}. Pair it manually."
            )
    used = set()
    for folder, cases in groups.items():
        for tag, files in cases.items():
            try:
                items, opts, problems = [], {}, []
                for n, kind, p in sorted(files):
                    k, anchor, extra_opts, notes = _inspect(p, kind)
                    if not items:
                        opts = extra_opts
                    items.append((n, k, str(p), anchor))
                    problems.extend(notes)
                sid = re.sub("[^A-Za-z0-9._-]+", "_", tag).strip("_-.")[:64].rstrip(".")
                if sid.casefold() in used:
                    raise ValueError(f"Duplicate ID {sid}. Give slides unique names.")
                side = {}
                for role, paths in companions[(folder, tag)].items():
                    if len(paths) == 1:
                        side[role] = str(paths[0])
                    else:
                        problems.append(f"Several {role} files. None was attached.")
                if "mask" in side and items[0][1] == "stitched":
                    cell_mask = re.search(
                        r"(?:^|[ ._-])cells(?:\.ome)?\.tiff?$",
                        Path(side["mask"]).name,
                        re.IGNORECASE,
                    )
                    opts.update(
                        mask=side["mask"], kind="cells" if cell_mask else "nuclei"
                    )
                    if "table" in side:
                        opts["table"] = side["table"]
                elif side.keys() & {"table", "mask"}:
                    problems.append(
                        "A table needs a stitched input and its mask. No labels or table attached."
                    )
                pair = None
                if "he" in side:
                    pair = {
                        "path": side["he"],
                        "channel": items[0][3],
                        "section": "same",
                        "mode": "affine",
                    }
                slide = _slide(sid, items, opts, pair)
                if sid != tag:
                    problems.append(f"Adjusted ID from {tag!r} to {sid!r}.")
                warnings.extend(f"{sid}: {note}" for note in problems)
                slides.append(slide)
                used.add(sid.casefold())
            except (KeyError, ValueError, TypeError, OSError, IndexError) as exc:
                warnings.append(f"Skipped {folder / tag}: {exc}")
    slides.sort(key=lambda s: s["id"].casefold())
    if not slides and not warnings:
        warnings.append(
            "No supported slides found. Choose a cohort folder or import a sample sheet."
        )
    return {"slides": slides, "warnings": warnings}


def _xlsx_rows(path):
    """Read text and numeric cells in a single XLSX worksheet. Never evaluate formulas."""
    with zipfile.ZipFile(path) as z:
        if sum(f.file_size for f in z.infolist()) > _MAX_SIZE:
            raise ValueError(_LIMIT_MSG)

        def xml(name):
            data = z.read(name)
            if b"<!DOCTYPE" in data or b"<!ENTITY" in data or b"\x00" in data:
                raise ValueError("Use a standard UTF-8 XLSX workbook without DTDs.")
            return ET.fromstring(data)

        sheets = xml("xl/workbook.xml").findall("./{*}sheets/{*}sheet")
        if len(sheets) != 1:
            raise ValueError("Save the sample list in its own single-sheet workbook.")
        rid = next((v for k, v in sheets[0].attrib.items() if k.endswith("}id")), None)
        rels = xml("xl/_rels/workbook.xml.rels")
        links = [
            r.get("Target")
            for r in rels
            if r.get("Id") == rid
            and r.get("Type", "").endswith("/worksheet")
            and r.get("TargetMode") != "External"
        ]
        if len(links) != 1 or not links[0]:
            raise ValueError("Workbook has no readable worksheet.")
        name = posixpath.normpath(posixpath.join("xl", links[0])).lstrip("/")
        if not name.startswith("xl/worksheets/"):
            raise ValueError("Invalid worksheet location.")

        def content(cell):
            return "".join(t.text or "" for t in cell.iterfind(".//{*}t"))

        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = [content(s) for s in xml("xl/sharedStrings.xml")]
        for row in xml(name).iterfind("./{*}sheetData/{*}row"):
            result = {}
            for c in row.findall("{*}c"):
                if c.find("{*}f") is not None:
                    raise ValueError(f"Replace formula in {c.get('r')} with its value.")
                kind, v = c.get("t", "n"), c.findtext("{*}v", "")
                if kind == "inlineStr":
                    v = content(c)
                elif kind == "s":
                    v = shared[_integer(v, "shared text index")]
                elif kind not in ("str", "n"):
                    raise ValueError(f"Use plain text or numbers in cell {c.get('r')}.")
                if not v:
                    continue
                ref = re.fullmatch("([A-Z])[0-9]+", c.get("r", ""))
                if not ref or ref[1] in result:
                    raise ValueError(
                        "Use a single row of column headings starting at A1."
                    )
                result[ref[1]] = v
            if result:
                yield [result.get(chr(i), "") for i in range(65, ord(max(result)) + 1)]


def _sheet_rows(p):
    if p.stat().st_size > _MAX_SIZE:
        raise ValueError(_LIMIT_MSG)
    if p.suffix.lower() == ".xlsx":
        try:
            yield from _xlsx_rows(p)
        except (
            ET.ParseError,
            KeyError,
            IndexError,
            zipfile.BadZipFile,
            RuntimeError,
        ) as exc:
            raise ValueError(
                "Invalid XLSX. Save an unencrypted worksheet or UTF-8 CSV."
            ) from exc
    elif p.suffix.lower() == ".csv":
        with p.open(encoding="utf-8-sig", newline="") as f:
            try:
                yield from csv.reader(f, strict=True)
            except csv.Error as exc:
                raise ValueError(f"Invalid CSV: {exc}") from exc
    else:
        raise ValueError("Select a .csv or .xlsx sample sheet.")


def _header(cell):
    key = re.sub("[ -]+", "_", cell.lower().replace("h&e", "he"))
    return ALIASES.get(key, key)


def _check_text(value):
    if value.startswith(("=", "+", "@", "-")) or re.search(r"[\x00-\x1f]", value):
        raise ValueError("Use plain text without formulas or control characters.")
    return value


def _parse_sheet_slide(tag, rows, base):
    def path(value):
        if not value:
            raise ValueError("Missing acquisition path.")
        p = (base / Path(value).expanduser()).resolve()
        if not p.exists():
            raise ValueError(f"Input not found: {p}")
        return str(p)

    for row in rows:
        if not row.get("cycle") and len(rows) != 1:
            raise ValueError("For a repeated ID give each acquisition a cycle number.")
        row["n"] = _integer(row.get("cycle") or "1", "cycle")
    rows.sort(key=lambda r: r["n"])
    first = rows[0]
    items = []
    for row in rows:
        kind = row["kind"].lower()
        if kind not in ("raw", "project", "stitched"):
            raise ValueError("Choose raw, stitched or project for kind.")
        if row is not first and any(
            row.get(c) and row[c] != first.get(c) for c in COLUMNS[5:]
        ):
            raise ValueError("Set the slide options and H&E only on the first cycle.")
        anchor = _integer(row.get("anchor") or "0", "anchor")
        items.append((row["n"], kind, path(row["path"]), anchor))
    _, kind, _, anchor = items[0]
    opts = {}
    if first.get("pixel"):
        pixel = float(first["pixel"])
        if kind == "project" or not math.isfinite(pixel) or not 0.001 <= pixel <= 1000:
            raise ValueError(
                "Use a valid pixel size in µm only for raw or stitched input."
            )
        opts["pixel"] = pixel
    if first.get("correction"):
        rule = first["correction"].lower()
        if kind != "raw" or rule not in ("supplied", "fit", "none"):
            raise ValueError("Use fit, supplied or none for raw correction only.")
        opts["correction"] = rule
    if first.get("mask"):
        k = (first.get("mask_kind") or "nuclei").lower()
        if kind != "stitched" or k not in ("nuclei", "cells"):
            raise ValueError(
                "Masks require a stitched image and mask_kind nuclei or cells."
            )
        opts.update(mask=path(first["mask"]), kind=k)
        if first.get("table"):
            opts["table"] = path(first["table"])
    elif first.get("table") or first.get("mask_kind"):
        raise ValueError("Specify a mask with a measurement table or mask type.")
    pair = None
    if first.get("he"):
        section = (first.get("section") or "same").lower()
        mode = (first.get("mode") or "affine").lower()
        if section not in ("same", "serial") or mode not in (
            "rigid",
            "similarity",
            "affine",
            "deformable",
        ):
            raise ValueError(
                "Check section (same or serial) and H&E registration mode."
            )
        channel = _integer(first.get("he_channel") or anchor, "he_channel")
        pair = {
            "path": path(first["he"]),
            "channel": channel,
            "section": section,
            "mode": mode,
        }
    elif first.get("section") or first.get("mode") or first.get("he_channel"):
        raise ValueError("Include an H&E image for histology settings.")
    return _slide(tag, items, opts, pair)


def read_sheet(path):
    """Read acquisition rows with local paths relative to the sheet."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise ValueError("Choose an existing sample sheet.")
    header, groups, names = [], defaultdict(list), set()
    for n, row in enumerate(_sheet_rows(p), 1):
        if n > _MAX_ROWS + 1:
            raise ValueError(_LIMIT_MSG)
        if not any(cell.strip() for cell in row):
            continue
        if not header:
            header = [_header(c.strip()) for c in row]
            if not {"id", "kind", "path"} <= set(header):
                raise ValueError("Include id, kind and path in the first row.")
            if set(header) - set(COLUMNS) or len(header) != len(set(header)):
                raise ValueError("Use unique column names from: " + ", ".join(COLUMNS))
            continue
        if any(row[len(header) :]):
            raise ValueError(f"Row {n} has values beyond its column headings.")
        values = dict(
            zip(header, [_check_text(c.strip()) for c in row] + [""] * len(header))
        )
        tag = _id(values["id"])
        if tag.casefold() in names and tag not in groups:
            raise ValueError(f"Inconsistent capitalization of slide ID {tag}.")
        names.add(tag.casefold())
        groups[tag].append(values)
    if not groups:
        raise ValueError("The sample sheet has no slide rows.")
    slides = []
    for tag, group in groups.items():
        try:
            slides.append(_parse_sheet_slide(tag, group, p.parent))
        except ValueError as exc:
            raise ValueError(f"Slide {tag}: {exc}") from exc
    return {"slides": slides, "warnings": []}


def _rows(slides):
    yield COLUMNS
    for s in slides:
        tag = _id(s["id"])
        opts = s.get("options", {})
        he = s.get("histology") or {}
        row = {
            "id": tag,
            "kind": s["kind"],
            "path": s["path"],
            "cycle": 1,
            "anchor": opts.get("anchor"),
            "he": he.get("path"),
            "he_channel": he.get("channel"),
            "section": he.get("section"),
            "mode": he.get("mode"),
            "mask": opts.get("mask"),
            "mask_kind": opts.get("kind"),
            "table": opts.get("table"),
            "pixel": opts.get("pixel"),
            "correction": opts.get("correction"),
        }
        yield [row[k] for k in COLUMNS]
        for n, a in enumerate(s.get("append", []), 2):
            yield [
                tag,
                "stitched" if a.get("stitched_input") else "raw",
                a["path"],
                n,
                a.get("moving_anchor"),
            ]


def _xlsx(data):
    """One sheet of literal values. Inline strings preserve zero-prefixed identifiers."""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            (
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>"
            ),
        )
        for name, kind, target in (
            ("_rels/.rels", "officeDocument", "xl/workbook.xml"),
            ("xl/_rels/workbook.xml.rels", "worksheet", "worksheets/sheet1.xml"),
        ):
            z.writestr(
                name,
                (
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    f'<Relationship Id="rId1" Type="{rel}/{kind}" Target="{target}"/></Relationships>'
                ),
            )
        z.writestr(
            "xl/workbook.xml",
            (
                f'<workbook xmlns="{ns}" xmlns:r="{rel}">'
                '<sheets><sheet name="Slides" sheetId="1" r:id="rId1"/></sheets></workbook>'
            ),
        )
        sheet = [
            (
                f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0">'
                '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
                "</sheetView></sheetViews><cols>"
            )
        ]
        for i, key in enumerate(COLUMNS, 1):
            width = 45 if key in ("path", "mask", "table", "he") else 16
            sheet.append(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')
        sheet.append("</cols><sheetData>")
        for n, row in enumerate(data, 1):
            sheet.append(f'<row r="{n}">')
            for j, text in enumerate(row):
                if text:
                    address = f"{chr(65 + j)}{n}"
                    sheet.append(
                        f'<c r="{address}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'
                    )
            sheet.append("</row>")
        sheet.append(
            f'</sheetData><autoFilter ref="A1:{chr(64 + len(COLUMNS))}{n}"/></worksheet>'
        )
        xml = "".join(sheet).encode()
        if len(xml) > _MAX_SIZE - 4096:
            raise ValueError(_LIMIT_MSG)
        z.writestr("xl/worksheets/sheet1.xml", xml)
    return out.getvalue()


def sheet_bytes(slides, format="csv"):
    """Export acquisition inputs only. Processing settings belong in templates."""
    rows = []
    for n, row in enumerate(_rows(slides)):
        if n > _MAX_ROWS:
            raise ValueError(_LIMIT_MSG)
        rows.append(["" if v is None else _check_text(str(v)) for v in row])
    kind = format.lower().lstrip(".")
    if kind == "xlsx":
        return _xlsx(rows)
    if kind != "csv":
        raise ValueError("Choose CSV or XLSX.")
    f = io.StringIO(newline="")
    csv.writer(f).writerows(rows)
    result = f.getvalue().encode("utf-8-sig")
    if len(result) > _MAX_SIZE:
        raise ValueError(_LIMIT_MSG)
    return result
