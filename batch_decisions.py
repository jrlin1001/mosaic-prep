"""Investigator decisions for completed batches, separate from processing checkpoints."""

from datetime import UTC, datetime
from pathlib import Path

import batch
from virtual import VirtualImage

SCHEMA = "mosaic-prep.batch-review/1"
STATES = ("pending", "approved", "revisit")


def _local(folder, name):
    child = folder / name
    if batch._linked(child) or child.resolve().parent != folder:
        raise ValueError("Choose a local batch slide without linked directories.")
    return child


def _review(folder, slide):
    """Bind every decision to this slide's complete set of checkpoint seals."""
    key = batch._digest([slide["id"], slide["seals"]])
    path = _local(folder, "qc-review.json")
    if path.exists():
        doc = batch._read(path)
        if doc.get("schema") != SCHEMA or doc.get("checkpoints") != key:
            raise ValueError("These QC decisions belong to a different slide revision.")
    else:
        doc = {"schema": SCHEMA, "checkpoints": key, "id": slide["id"], "history": []}
    history = doc["history"]
    item = history[-1] if history else {"qc": "pending", "he": "pending", "note": ""}
    return path, doc, dict(item, revision=batch._digest(doc), count=len(history))


def _fit(folder, slide, check_files=False):
    import paired

    stage = _local(folder, "histology")
    project = _local(stage, "project")
    summary = batch._read(_local(stage, "summary.json"))
    if check_files:
        receipt = batch._read(_local(stage, batch.RECEIPT))
        if (
            batch._digest(receipt) != slide["seals"]["histology"]
            or batch._Hashes().outputs(stage, receipt["files"])[0] != receipt["outputs"]
        ):
            raise ValueError(
                "The histology checkpoint changed. Verify the original batch."
            )
    v = VirtualImage(project, device="cpu")
    args = (v, summary["fit_id"], summary["digest"])
    _local(project, summary["fit_id"])
    record, _, _ = paired._verified(*args)
    if record["section"] != summary["section"] or record["kind"] != "H&E":
        raise ValueError("The H&E section relationship changed.")
    return args


def annotate(folder, slide, card):
    """Attach current decisions to dashboard cards, leaving the original summary intact."""
    if slide.get("status") != "complete" or not slide.get("seals"):
        return
    _, _, review = _review(folder, slide)
    he = card.get("he")
    if he:
        he["reviewed"] = False
        if review["he"] == "approved":
            try:
                _, _, digest = _fit(folder, slide)
                if digest != review["fit_sha256"]:
                    raise ValueError("The reviewed fit has changed.")
                he["reviewed"] = True
            except (KeyError, ValueError, OSError, RuntimeError) as exc:
                card["warnings"].append(f"H&E approval invalid · {exc}")
                review["he"] = "revisit"
    card["review"] = review


def request(action, data):
    """Read native data, append a review event, or create an approved paired story."""
    if action not in ("batchDecision", "batchStory"):
        raise ValueError("Choose a batch review action.")
    common = ("output", "id", "revision")
    extra = ("op", "x", "y", "qc", "he", "note", "inspected")
    batch._fields(data, common + (extra if action == "batchDecision" else ("scale",)))
    root = Path(data.get("output", "")).expanduser().resolve()
    if not (root / "batch.json").is_file():
        raise ValueError("Open a saved batch first.")
    with batch._locked(root):
        state = batch._load(root)
        slide = next((s for s in state["slides"] if s["id"] == data.get("id")), None)
        if (
            not slide
            or slide["status"] != "complete"
            or slide["done"] != slide["steps"]
        ):
            raise ValueError("Select a completed slide in this batch.")
        folder = _local(root, slide["id"])
        path, doc, previous = _review(folder, slide)
        if previous["revision"] != data.get("revision"):
            raise ValueError(
                "The slide review changed. Reopen the batch to see the latest decision."
            )
        has_fit = "histology" in slide["done"]
        op = data.get("op", "save")
        if action == "batchStory" or op == "crop":
            import paired

            if not has_fit:
                raise ValueError("This slide has no H&E fit.")
            if op == "crop":
                return paired.detail(*_fit(folder, slide), data.get("x"), data.get("y"))
            if previous["qc"] != "approved" or previous["he"] != "approved":
                raise ValueError("Approve the slide and its H&E fit before export.")
            v, pair, digest = _fit(folder, slide, check_files=True)
            if previous["fit_sha256"] != digest:
                raise ValueError(
                    "The approved H&E transform changed. Review the fit again."
                )
            # Keep both the batch IF story and the H&E checkpoint intact. Use the
            # normal paired workflow, which creates a new export directory each time.
            result = paired.export(
                v,
                pair,
                digest=digest,
                reviewed=True,
                story=True,
                channels=list(range(len(v.names))),
                scale=data.get("scale", 4),
                log=lambda *_: None,
            )
            return {
                "story": str(Path(result["path"]) / "paired.html"),
                "section": result["section"],
            }
        qc, he, note = data.get("qc"), data.get("he", "pending"), data.get("note", "")
        if (
            op != "save"
            or qc not in STATES
            or he not in STATES
            or (not has_fit and he != "pending")
        ):
            raise ValueError("Choose a valid QC and H&E decision.")
        if not isinstance(note, str) or len(note) > 1200:
            raise ValueError("Enter a local review note of up to 1,200 characters.")
        digest = None
        if he == "approved":
            if data.get("inspected") is not True:
                raise ValueError(
                    "Confirm that you inspected native landmarks before approving this fit."
                )
            _, _, digest = _fit(folder, slide, check_files=True)
        doc["history"].append(
            {
                "qc": qc,
                "he": he,
                "note": note.strip(),
                "fit_sha256": digest,
                "saved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )
        batch._write(path, doc)
        return _review(folder, slide)[2]
