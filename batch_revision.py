"""Start a separate batch from selected slides and verified parent checkpoints."""

import shutil
import tempfile
from pathlib import Path

import batch


def _parent(folder):
    root = Path(folder).expanduser().resolve()
    state = batch._load(root)
    if state["status"] not in ("complete", "failed", "paused"):
        raise ValueError("Pause or recover the original run before making a revision.")
    manifest = batch._manifest(state["manifest"])
    if batch._digest(manifest) != state["manifest_sha256"] or [
        row["id"] for row in manifest["slides"]
    ] != [s["id"] for s in state["slides"]]:
        raise ValueError("Original slide IDs or resolved inputs have changed.")
    return state


def select(output, ids):
    """Return an editable manifest for a selection of slide IDs, 'failed' or 'flagged'."""
    parent = _parent(output)
    if ids == "failed":
        ids = [s["id"] for s in parent["slides"] if s["status"] == "failed"]
    elif ids == "flagged":
        import batch_manager

        rows = batch_manager.cards(
            output, [s["id"] for s in parent["slides"]], thumbs=False
        )["cards"]
        ids = [r["id"] for r in rows if r["warnings"]]
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        raise ValueError("Select at least one slide from the original batch.")
    selected = set(ids)
    slides = [s for s in parent["manifest"]["slides"] if s["id"] in selected]
    if len(slides) != len(ids):
        raise ValueError("Select distinct slide IDs from the original batch.")
    return {"slides": slides}


def _prefix(old, new, item, restart):
    """A change to any earlier input or method invalidates the rest of that slide."""
    plan = list(batch._plan(new))
    if restart == "all":
        return
    if restart != "auto" and restart not in dict(plan):
        raise ValueError(f"{new['id']} has no {restart} stage in the revised plan.")
    for (stage, opts), (prior, previous) in zip(plan, batch._plan(old)):
        if stage != prior or stage == restart or stage not in item["seals"]:
            break
        # GUI templates explicitly set the default CPU on new raw and stitched
        # imports. Saved projects, in contrast, inherit their original device.
        if stage in ("assemble", "import"):
            opts = {"device": "cpu", **opts}
            previous = {"device": "cpu", **previous}
        if batch._digest(opts) != batch._digest(previous):
            break
        yield stage


def _copy_step(src, dest, step, opts, expected, origin, target, hashes):
    if not expected or batch._linked(src):
        raise ValueError(f"Missing or linked source checkpoint for {src.name}.")
    # A nonempty expected seal makes _checkpoint verify only, even if the
    # stage is missing. It cannot run a new stage inside the original queue.
    seal, _ = batch._checkpoint(src, step, opts, None, None, origin, expected, hashes)
    record = batch._read(src / step / batch.RECEIPT)
    if batch._digest(record) != seal:
        raise ValueError("The source checkpoint changed while preparing the revision.")
    inputs = hashes.inputs(step, opts, record["files"])
    if record["request"] != batch._digest([origin, inputs]):
        raise ValueError("Inputs changed during checkpoint verification.")
    folder = dest / step
    folder.mkdir(parents=True)
    # Derive paths from actual non-linked files, never from unchecked names
    # in a receipt. Reviews/exports added after the stage are not inherited.
    names = set(record["files"])
    for path in batch._files(src / step):
        relative = path.relative_to(src / step)
        if relative.as_posix() in names:
            copy = folder / relative
            copy.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(path, copy)
    if hashes.outputs(folder)[0] != record["outputs"]:
        raise ValueError(f"Could not verify the copied checkpoint at {folder}.")
    # Identity includes both the complete plan and the preceding seal. Bind
    # the verified copy to its new queue so ordinary restart checks still apply.
    record["request"] = batch._digest([target, inputs])
    batch._write(folder / batch.RECEIPT, record)
    return batch._digest(record)


def _prepare(parent, manifest, root, stage, restart, keep_complete, log):
    source = Path(parent["output"])
    selected = {s["id"]: s for s in manifest["slides"]}
    rows = parent["manifest"]["slides"]
    if not selected.keys() <= {s["id"] for s in rows}:
        raise ValueError("Revision slide IDs must match the original batch.")
    original = {s["id"]: s for s in parent["slides"]}
    kept = [
        row
        for row in rows
        if row["id"] in selected
        or (keep_complete and original[row["id"]]["status"] == "complete")
    ]
    result = batch._new({"slides": [selected.get(s["id"], s) for s in kept]}, root)
    result["revision"] = {
        "source": str(source),
        "source_version": parent["version"],
        "source_manifest_sha256": parent["manifest_sha256"],
        "selected": list(selected),
        "restart": restart,
        "keep_complete": keep_complete,
        "reused": {},
    }
    hashes = batch._Hashes()
    for old, item in zip(kept, result["slides"], strict=True):
        tag = old["id"]
        prior = original[tag]
        new = selected.get(tag, old)
        force = restart if tag in selected else "auto"
        prefix = list(_prefix(old, new, prior, force))
        if tag not in selected and prefix != item["steps"]:
            raise ValueError(f"Could not preserve all completed stages of {tag}.")
        result["revision"]["reused"][tag] = prefix
        item["timings"] = {
            name: seconds
            for name, seconds in prior.get("timings", {}).items()
            if name in prefix
        }
        previous = copied = None
        for name, opts in batch._plan(old):
            if name not in prefix:
                break
            log("batch", f"{tag} · verifying and copying {name}")
            origin = [parent["version"], parent["manifest_sha256"], tag, name, previous]
            target = [result["version"], result["manifest_sha256"], tag, name, copied]
            previous = prior["seals"][name]
            copied = _copy_step(
                source / tag, stage / tag, name, opts, previous, origin, target, hashes
            )
            item["seals"][name] = copied
    return result


def run(
    manifest,
    output,
    *,
    source,
    restart="auto",
    keep_complete=False,
    log=print,
    stop=None,
    retry=True,
    schedule=None,
    pause_after=None,
):
    """Create a revision and run it. Resume an interruption via batch.run(None, output)."""
    if not str(output or "").strip() or not str(source or "").strip():
        raise ValueError("Provide both the original and new batch folders.")
    if type(keep_complete) is not bool or not isinstance(restart, str):
        raise ValueError("Invalid batch revision settings.")
    if pause_after is not None and (type(pause_after) is not int or pause_after < 1):
        raise ValueError("Use a positive stage count.")
    batch.resources(schedule)
    root = Path(output).expanduser().resolve()
    source = Path(source).expanduser().resolve()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError("Choose a separate output folder outside the original batch.")
    if not (source / "batch.json").is_file():
        raise ValueError("Choose the original saved batch folder.")
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("Choose a new empty output folder for the revision.")
    manifest = batch._manifest(manifest)
    with batch._locked(source):
        parent = _parent(source)
        # Stage copies next to the destination. If verification fails, leave
        # the requested output empty and never alter a parent stage.
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".prep-revision-", dir=root.parent
        ) as d:
            stage = Path(d)
            state = _prepare(parent, manifest, root, stage, restart, keep_complete, log)
            with batch._locked(root):
                if any(p.name != batch.LOCK for p in root.iterdir()):
                    raise FileExistsError("Choose a new empty output folder.")
                for folder in stage.iterdir():
                    folder.rename(root / folder.name)
                batch._write(root / "batch.json", state)
    return batch.run(
        None,
        root,
        log=log,
        stop=stop,
        retry=retry,
        schedule=schedule,
        pause_after=pause_after,
    )
