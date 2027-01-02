"""Run a local JSON slide queue, checkpointing at completed stage boundaries."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from pathlib import Path

from segment import sha
from tiff_storage import writer_options
from virtual import VirtualImage
from workflow import analyze, copy_mask, current, key, publish

VERSION = "2.2.0"
# The workspace update retains the v1.6 checkpoint format and processing engine.
COMPATIBLE_QUEUES = ("1.6.0", "1.8.0", "1.9.0-dev", "1.9.0", "2.0.0-beta.1", "2.0.0-rc.1", "2.0.0", "2.1.0", "2.2.0-dev", VERSION)
LOCK = ".prep-batch.lock"
RECEIPT = ".checkpoint.json"


def _digest(data):
    payload = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _read(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError(f"Duplicate JSON key in {path.name}")
        return obj

    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def _linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _sync(folder):
    if os.name == "posix":
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _write(path, data):
    if _linked(path):
        raise ValueError(f"Unexpected link at {path}")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".prep-")
    try:
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(data, f, allow_nan=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        # Windows can briefly deny rename while the dashboard reads batch.json.
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 5:
                    raise
                time.sleep(0.01 * 2**attempt)
        _sync(path.parent)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def _locked(root):
    """Advisory process lock. The OS releases the lock even after a killed worker."""
    root.mkdir(exist_ok=True, parents=True)
    lock = root / LOCK
    if _linked(lock):
        raise ValueError("The batch lock cannot be a link.")
    with lock.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                if not handle.tell():
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Output in use. Another batch may be running.") from exc
        yield


def _fields(data, allowed):
    if not isinstance(data, dict):
        raise ValueError("Expected an object in the batch manifest.")
    extra = set(data) - set(allowed)
    if extra:
        raise ValueError(f"Unknown batch option(s): {', '.join(sorted(extra))}")


def _manifest(source):
    base = Path.cwd()
    if isinstance(source, dict):
        # Make a deep copy before expanding relative paths.
        m = json.loads(json.dumps(source, allow_nan=False))
    else:
        path = Path(source).expanduser().resolve()
        base = path.parent
        m = _read(path)
    _fields(m, ("slides", "version"))
    if not isinstance(m.get("slides"), list) or not m["slides"]:
        raise ValueError("Specify at least one batch slide.")
    if m.get("version", VERSION) not in (
        1,
        "0.9.0",
        "1.0.0",
        "1.1.0",
        "1.2.0",
        *COMPATIBLE_QUEUES,
    ):
        raise ValueError("Unsupported batch manifest version.")

    def absolute(path):
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Specify a nonempty local input path.")
        return str((base / Path(path).expanduser()).resolve())

    used = {"batch.json"}
    for slide in m["slides"]:
        _fields(
            slide,
            (
                "id",
                "kind",
                "path",
                "options",
                "analysis",
                "append",
                "story",
                "ome",
                "ome_compression",
                "ome_format",
                "background",
                "histology",
                "image_qc",
            ),
        )
        tag = slide.get("id")
        if (
            not isinstance(tag, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", tag)
            or tag.endswith(".")
            or tag.casefold() in used
            or re.fullmatch(
                r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", tag.split(".")[0], re.I
            )
        ):
            raise ValueError(
                "Use distinct slide IDs of 1–64 letters, digits, periods, hyphens or underscores, starting with a letter or digit."
            )
        used.add(tag.casefold())
        if slide.get("kind") not in ("project", "stitched", "raw"):
            raise ValueError(f"{tag} needs kind project, stitched or raw.")
        p = Path(absolute(slide.get("path")))
        slide["path"] = str(
            p.parent if slide["kind"] == "project" and p.name == "project.json" else p
        )
        opts = slide.setdefault("options", {})
        from project import DEFAULT

        allowed = {
            "project": ["device"],
            "stitched": [
                "device",
                "anchor",
                "pixel",
                "names",
                "mask",
                "table",
                "kind",
                "series",
            ],
            "raw": [*DEFAULT, "names"],
        }
        _fields(opts, allowed[slide["kind"]])
        if opts.get("rotation", "off") not in ("off", "check", "auto"):
            raise ValueError("Invalid cycle rotation mode.")
        for k in ("mask", "table"):
            if opts.get(k):
                opts[k] = absolute(opts[k])
        if "background" in slide:
            _fields(slide["background"], ("rules", "reuse"))
            if not isinstance(slide["background"].get("rules"), list):
                raise ValueError("Supply a list of background rules.")
        if "histology" in slide:
            import batch_histology

            opts = slide["histology"]
            _fields(opts, ("path", "channel", "section", "mode"))
            opts["path"] = absolute(opts.get("path"))
            batch_histology.validate(opts)
        if "image_qc" in slide:
            _fields(slide["image_qc"], ("anchor", "grid", "size", "compare", "general"))
            if type(slide["image_qc"].get("general", False)) is not bool:
                raise ValueError("Select true or false for general QC.")
        if "analysis" in slide:
            a = slide["analysis"]
            _fields(a, ("mode", "segmentation", "measurement"))
            if a.get("mode", "both") not in ("both", "segment", "quant"):
                raise ValueError("Choose both, segment or quant for analysis.mode.")
            _fields(
                a.get("segmentation", {}),
                (
                    "channel",
                    "diameter",
                    "device",
                    "model",
                    "secondary",
                    "tile",
                    "halo",
                    "flow",
                    "prob",
                    "min_size",
                    "expansion",
                    "mask_compression",
                ),
            )
            writer_options(a.get("segmentation", {}).get("mask_compression", "none"))
            _fields(a.get("measurement", {}), ("workers", "detail", "rounding"))
        if not isinstance(slide.get("append", []), list):
            raise ValueError("append must be an array of acquisition objects.")
        for item in slide.get("append", []):
            if not isinstance(item, dict):
                raise ValueError("Each appended acquisition needs a path.")
            item["path"] = absolute(item.get("path"))
        if type(slide.get("story", False)) is not bool:
            _fields(slide["story"], ("title", "scale", "channels"))
        from multiscale import validate
        validate(slide.get("ome_format","tiff"),slide.get("ome_compression", "fast"))
        if type(slide.get("ome", False)) is not bool:
            raise ValueError("ome must be true or false.")
    return m


def _plan(slide):
    for_kind = {"project": "open", "stitched": "import", "raw": "assemble"}
    yield for_kind[slide["kind"]], {"path": slide["path"], **slide["options"]}
    if "background" in slide:
        yield "background", slide["background"]
    if "analysis" in slide:
        a = slide["analysis"]
        if a.get("mode") != "quant":
            yield "segment", a.get("segmentation", {})
        if a.get("mode") != "segment":
            yield "quant", a.get("measurement", {})
    for n, acquisition in enumerate(slide.get("append", []), 1):
        yield f"append-{n:03d}", acquisition
    if "histology" in slide:
        yield "histology", slide["histology"]
    if "image_qc" in slide:
        yield "image_qc", slide["image_qc"]
    if slide.get("story", False) is not False:
        yield "story", {} if slide["story"] is True else slide["story"]
    if slide.get("ome"):
        yield (
            "ome",
            {k: slide["ome_"+k] for k in ("format","compression") if "ome_"+k in slide},
        )


def _image_name(opts):
    return "slide.ome.zarr" if opts.get("format") == "zarr" else "slide.ome.tif"


def _files(folder):
    for p in sorted(folder.rglob("*")):
        if _linked(p):
            raise ValueError(f"Unexpected link in batch project: {p}")
        if p.is_file():
            yield p


def _project_files(v, include_cells=True):
    folder = v.folder
    paths = [folder / "project.json"]
    for name in v.meta.get("fitted_profiles", {}):
        if not re.fullmatch(r"flat_[0-9]+_[0-9]+(?:_dark)?\.tif", name):
            raise ValueError("Invalid fitted profile filename.")
        paths.append(folder / name)
    paths.extend(folder.glob("Registration-*.csv"))
    if include_cells:
        prev = current(v)
        if prev:
            if _linked(prev) or not prev.is_dir():
                raise ValueError("Missing or linked analysis directory.")
            paths.extend([folder / "analysis.json", *_files(prev)])
        extra = folder / "adaptive"
        if _linked(extra):
            raise ValueError("Linked adaptive results folder.")
        if extra.is_dir():
            paths.extend(_files(extra))
    for path in paths:
        if _linked(path):
            raise ValueError(f"Linked project input: {path}")
        yield path


def _copy(v, dest, include_cells):
    dest.mkdir()
    for f in _project_files(v, include_cells):
        target = dest / f.relative_to(v.folder)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)
    return VirtualImage(dest, device=v.settings.get("device", "cpu"))


class _Hashes:
    """Reuse digests only within this invocation, while file identity stays stable."""

    def __init__(self):
        self.cache = {}

    def file(self, path):
        def signature():
            s = path.stat()
            return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)

        before = signature()
        if path not in self.cache or self.cache[path][0] != before:
            digest = sha(path)
            if signature() != before:
                raise ValueError(f"File changed while hashing: {path}")
            self.cache[path] = (before, digest)
        return [before[2], before[3], self.cache[path][1]]

    def outputs(self, folder, names=None):
        # Ignore new review/export artifacts, but monitor new analysis pointers
        # that could change the inputs consumed by a later adaptive step.
        tracked = (
            None
            if names is None
            else set(names) | {"project/analysis.json", "project/adaptive/summary.json"}
        )
        files = {}
        for p in _files(folder):
            name = p.relative_to(folder).as_posix()
            if name != RECEIPT and (tracked is None or name in tracked):
                files[name] = self.file(p)
        return _digest(files), sorted(files)

    def inputs(self, step, opts, names=None):
        if "path" not in opts:
            return None
        p = Path(opts["path"])
        if step == "histology":
            files = {p}
        elif step == "open":
            v = VirtualImage(p, device=opts.get("device"))
            files = set(_project_files(v))
            if names is not None:
                files.difference_update(
                    f
                    for f in p.glob("Registration-*.csv")
                    if "project/" + f.name not in names
                )
            files.update(Path(k) for k in v.meta["sources"])
            active = current(v)
            if active:
                seg = _read(active / "segmentation.json")
                if self.file(active / "labels.tif")[-1] != seg["mask_sha256"]:
                    raise ValueError("Existing analysis mask has changed.")
                if _read(p / "analysis.json").get("table"):
                    meta = _read(active / "measurements.json")
                    if (
                        self.file(active / "cells.csv")[-1] != meta["table_sha256"]
                        or meta["mask_sha256"] != seg["mask_sha256"]
                        or meta["channels"] != v.names
                    ):
                        raise ValueError("Existing measurements are stale.")
        else:
            from source import discover, stamp
            from orion import inspect_base

            stitched = step == "import" or opts.get("stitched_input", False)
            groups = [inspect_base(p, opts.get("series"))] if stitched else discover(p)
            files = {Path(k) for k in stamp(groups)}
            for k in ("mask", "table"):
                if opts.get(k):
                    files.add(Path(opts[k]))
            folder = p.parent if p.is_file() else p
            markers = (
                folder.parent if not stitched and folder.name == "raw" else folder
            ) / "markers.csv"
            if markers.is_file() and (
                p.is_dir() or (not stitched and folder.name == "raw")
            ):
                files.add(markers)
        return _digest({str(f): self.file(f) for f in sorted(files)})


def _execute(tag, step, options, v, folder, log):
    opts = dict(options)
    dest = folder / "project"
    if step == "open":
        _copy(VirtualImage(opts.pop("path"), **opts), dest, True)
    elif step == "assemble":
        from project import build

        build(opts.pop("path"), dest, opts, log=log)
    elif step == "import":
        from stitched import import_stitched

        import_stitched(opts.pop("path"), dest, log=log, **opts)
    elif step == "background":
        import background

        background.apply(v, dest, **opts, log=log)
    elif step == "histology":
        import batch_histology

        batch_histology.run(v, folder, opts, log)
    elif step == "image_qc":
        if opts.pop("general", False):
            from general_qc import scan
        else:
            from image_qc import scan
        scan(v, folder / "report", **opts, log=log)
    elif step == "segment":
        new = _copy(v, dest, False)
        opts.setdefault("channel", new.settings["anchor"])
        opts.setdefault(
            "device",
            "cpu"
            if opts.get("model") == "watershed"
            else new.settings.get("device", "cpu"),
        )
        analyze(new, dict(mode="segment", segmentation=opts), log=log)
    elif step == "quant":
        from quant import quantify

        prior = current(v)
        if not prior:
            raise ValueError("Quantification requires a current label mask.")
        new = _copy(v, dest, False)
        out = dest / ("Cells-" + key())
        copy_mask(prior, out)
        quantify(new, out, log=log, **opts)
        publish(new, out)
    elif step.startswith("append-"):
        from adaptive import extend

        extend(v, opts.pop("path"), dest, log=log, **opts)
    elif step == "story":
        from story import make_story

        channels = opts.get("channels", list(range(len(v.names))))
        if not isinstance(channels, list) or any(
            type(ch) is not int or not 0 <= ch < len(v.names) for ch in channels
        ):
            raise ValueError("Use a list of zero-based story channel indices.")
        make_story(
            v,
            folder / "story.html",
            opts.get("title", tag),
            channels,
            opts.get("scale", 4),
            log=log,
        )
    elif step == "ome":
        from stitched import export_ome

        export_ome(v, folder / _image_name(opts), log=log, **opts)
    else:
        raise ValueError(f"Unknown stage {step}")


def _checkpoint(folder, step, opts, v, log, identity, expected, hashes):
    target = folder / step
    receipt = target / RECEIPT
    if target.exists() or _linked(target):
        if _linked(target) or _linked(receipt) or not receipt.is_file():
            raise ValueError(f"Unrecognized or incomplete checkpoint: {target}")
        record = _read(receipt)
        names = record.get("files")
        inputs = hashes.inputs(step, opts, names)
        if record.get("request") != _digest([identity, inputs]):
            raise ValueError("Checkpoint inputs changed. Use a new batch directory.")
        if (expected and expected != _digest(record)) or record[
            "outputs"
        ] != hashes.outputs(target, names)[0]:
            raise ValueError(
                f"Checkpoint files changed at {target}. Restore them or start a new batch."
            )
        return _digest(record), True
    if expected:
        raise ValueError(f"Completed checkpoint is missing: {target}")
    inputs = hashes.inputs(step, opts)
    tmp = Path(tempfile.mkdtemp(prefix=f".{step}-", dir=folder))
    try:
        _execute(folder.name, step, opts, v, tmp, log)
        if v:
            v.verify()
        if hashes.inputs(step, opts) != inputs:
            raise ValueError("Inputs changed while processing.")
        outputs, names = hashes.outputs(tmp)
        record = dict(request=_digest([identity, inputs]), outputs=outputs, files=names)
        _write(tmp / RECEIPT, record)
        if target.exists() or _linked(target):
            raise FileExistsError(target)
        tmp.rename(target)
        _sync(folder)
        return _digest(record), False
    finally:
        if tmp.is_dir():
            shutil.rmtree(tmp, ignore_errors=True)


def _elapsed(item, now):
    if item["status"] == "running" and item.get("started_at"):
        return round(max(0, now - item["started_at"]), 3)
    return item.get("elapsed_s", 0)


def _public(state):
    now = time.time()
    slides = []
    for item in state["slides"]:
        row = {k: v for k, v in item.items() if k != "seals"}
        row["elapsed_s"] = _elapsed(item, now)
        slides.append(row)
    return dict(
        status=state["status"],
        output=state["output"],
        version=VERSION,
        schedule=state.get("schedule"),
        peak_parallel=state.get("peak_parallel", 0),
        elapsed_s=_elapsed(state, now),
        started_at=state.get("started_at"),
        slides=slides,
        **({"revision": state["revision"]} if "revision" in state else {}),
    )


def _load(root):
    path = root / "batch.json"
    if _linked(path):
        raise ValueError("The batch file cannot be a link.")
    state = _read(path)
    if (
        state["version"] not in COMPATIBLE_QUEUES
        or state["output"] != str(root)
        or state["manifest_sha256"] != _digest(state["manifest"])
    ):
        raise ValueError(
            "The batch settings, version or directory changed. Use fresh output."
        )
    return state


def status(output):
    """Read the most recently recorded stage. A crash can leave running as its last state."""
    return _public(_load(Path(output).expanduser().resolve()))


def _new(manifest, root):
    slides = []
    for slide in manifest["slides"]:
        slides.append(
            dict(
                id=slide["id"],
                status="pending",
                steps=[s for s, _ in _plan(slide)],
                done=[],
                skipped=[],
                seals={},
                current=None,
                error="",
                project=None,
                story=None,
                ome=None,
            )
        )
    return dict(
        status="pending",
        version=VERSION,
        manifest=manifest,
        manifest_sha256=_digest(manifest),
        output=str(root),
        slides=slides,
    )


def _capacity():
    """Available logical CPUs and free GiB. Respect affinity and Linux cgroup v2."""
    cpus = os.cpu_count() or 1
    free = None
    try:
        import psutil
    except ImportError:
        # The reduced append-demo environment has no system monitor.
        pass
    else:
        try:
            free = psutil.virtual_memory().available / 2**30
            cpus = min(cpus, len(psutil.Process().cpu_affinity()))
        except (AttributeError, OSError, psutil.Error):
            pass
    if sys.platform == "linux":
        cgroup = Path("/sys/fs/cgroup")
        try:
            quota, period = (cgroup / "cpu.max").read_text().split()
            cpus = min(cpus, int(quota) // int(period))
        except (OSError, ValueError, ZeroDivisionError):
            pass
        try:
            headroom = (
                int((cgroup / "memory.max").read_text())
                - int((cgroup / "memory.current").read_text())
            ) / 2**30
            free = max(0, min(free, headroom) if free is not None else headroom)
        except (OSError, ValueError):
            pass
    return max(1, cpus), free


def _demand(slide):
    """Conservative per-slide CPU reservation and exclusive CUDA use."""
    project = {}
    if slide.get("kind") == "project":
        try:
            path = Path(slide["path"])
            project_file = (
                path if path.name == "project.json" else path / "project.json"
            )
            project = _read(project_file)["settings"]
            if not isinstance(project, dict):
                raise TypeError("Invalid project settings.")
        except (ValueError, OSError, KeyError, TypeError):
            # Report inaccessible projects as individual slide failures.
            return 4, True
    opts = {**project, **slide.get("options", {})}
    analysis = slide.get("analysis", {})
    gpu = (
        opts.get("device") == "cuda"
        or analysis.get("segmentation", {}).get("device") == "cuda"
        or any(a.get("device") == "cuda" for a in slide.get("append", []))
    )
    default = 4 if slide.get("kind") == "raw" else 2
    requests = [
        opts.get("workers", default),
        analysis.get("measurement", {}).get("workers", 2),
    ]
    return max([2] + [x for x in requests if type(x) is int]), gpu


def resources(schedule=None, slides=None):
    """Return a launch ceiling. Resource settings do not alter image parameters."""
    opts = {} if schedule is None else schedule
    _fields(opts, ("max_parallel", "memory_gb"))
    limit = opts.get("max_parallel", 1)
    memory = opts.get("memory_gb", 3)
    if type(limit) is not int or not 0 <= limit <= 8:
        raise ValueError(
            "Choose 0 for automatic scheduling or 1–8 simultaneous slides."
        )
    if type(memory) not in (int, float) or not 1 <= memory <= 256:
        raise ValueError("Reserve 1–256 GiB of RAM per slide.")
    cpus, free = _capacity()
    demand = [_demand(s) for s in slides or ()]
    cores = max((d[0] for d in demand), default=2)
    cpu_slots = max(1, cpus // cores)
    memory_slots = max(1, math.floor((free - 1) / memory)) if free is not None else 1
    slots = min(limit or 8, cpu_slots, memory_slots)
    if demand:
        devices = [gpu for _, gpu in demand]
        slots = min(slots, devices.count(False) + int(any(devices)))
    rationale = [f"{cores} CPUs per slide"]
    if free is None:
        rationale.append("RAM could not be determined, running sequentially")
    elif free < memory + 1:
        rationale.append("low RAM, only one slide at a time")
    else:
        rationale.append(f"{memory:g} GiB per slide with 1 GiB kept free")
    if any(gpu for _, gpu in demand):
        rationale.append("one CUDA slide at a time")
    return dict(
        max_parallel=limit,
        memory_gb=memory,
        cpu_count=cpus,
        available_gb=round(free, 2) if free is not None else None,
        slots=slots,
        gpu_slots=1,
        reason=" · ".join(rationale),
    )


@contextmanager
def _local(folder, log):
    # A child still finishing after an unexpected coordinator exit must not race
    # a second invocation writing the same slide.
    with _locked(folder):
        hashes = _Hashes()
        v = None

        def stage(step, opts, identity, expected):
            nonlocal v
            stamp, skipped = _checkpoint(
                folder, step, opts, v, log, identity, expected, hashes
            )
            if step not in ("story", "ome", "image_qc"):
                device = v.settings.get("device", "cpu") if v else None
                if step not in ("segment", "quant"):
                    device = opts.get("device", device)
                v = VirtualImage(folder / step / "project", device=device)
            return stamp, skipped, str(v.folder)

        yield stage


def _child(folder):
    """Run only stages admitted by the coordinator, then stop at pipe EOF."""
    # Keep stdout for protocol messages. Libraries such as ASHLAR write to
    # stdout directly, including when their own verbose setting is disabled.
    with os.fdopen(os.dup(1), "wb") as channel:
        os.dup2(2, 1)

        def send(data):
            channel.write(json.dumps(data, allow_nan=False).encode("ascii") + b"\n")
            channel.flush()

        last = 0.0

        def update(stage, message):
            nonlocal last
            now = time.monotonic()
            if now - last >= 0.25:
                last = now
                send({"log": [stage, str(message)[:512]]})

        try:
            with _local(Path(folder), update) as stage:
                for request in sys.stdin.buffer:
                    send({"done": stage(*json.loads(request))})
        except Exception as exc:
            send({"error": str(exc) or type(exc).__name__})


@contextmanager
def _isolated(folder, log):
    """One fresh interpreter per parallel slide, e.g. for JVM and model isolation."""
    # Launching a Python worker explicitly keeps the packaged Windows launcher
    # and the user's GUI/main module out of the child. Inherit Java/model paths.
    boot = (
        "import os,sys\n"
        "sys.path.insert(0,sys.argv[1])\n"
        "if os.name == 'nt' and os.environ.get('JAVA_HOME'):\n"
        "    lib=os.path.join(os.environ['JAVA_HOME'],'bin')\n"
        "    handles=[os.add_dll_directory(d) for d in [lib,os.path.join(lib,'server')] if os.path.isdir(d)]\n"
        "import batch\n"
        "batch._child(sys.argv[2])"
    )
    import gpu_runtime
    boot = boot.replace("import batch\n", gpu_runtime.worker_setup() + "import batch\n")
    cmd = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        "-u",
        "-c",
        boot,
        str(Path(__file__).resolve().parent),
        str(folder),
    ]
    env = dict(
        os.environ,
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
        OPENCV_FOR_THREADS_NUM="1",
    )
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, env=env
        ) as proc,
    ):

        def stage(*request):
            try:
                proc.stdin.write(
                    json.dumps(request, allow_nan=False).encode("ascii") + b"\n"
                )
                proc.stdin.flush()
                for line in proc.stdout:
                    event = json.loads(line)
                    if "log" in event:
                        log(*event["log"])
                    elif "error" in event:
                        raise RuntimeError(event["error"])
                    else:
                        return event["done"]
            except BrokenPipeError:
                pass
            errors.seek(max(0, errors.seek(0, 2) - 512))
            reason = errors.read().decode("utf-8", "replace").strip()
            raise RuntimeError(
                reason or f"Slide worker exited unexpectedly ({proc.poll()})."
            )

        try:
            yield stage
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


class _Coordinator:
    """Parent is the only writer of the queue. Processing occurs outside its lock."""

    def __init__(self, path, state, log, stop, pause_after):
        self.path = path
        self.state = state
        self.log = log
        self.stop = stop
        self.pause_after = pause_after
        self.lock = threading.RLock()
        self.completed = 0
        self.paused = False

    def halt(self):
        with self.lock:
            if (
                self.paused
                or (self.stop and self.stop())
                or (self.pause_after is not None and self.completed >= self.pause_after)
            ):
                self.paused = True
            return self.paused

    def save(self):
        _write(self.path, self.state)

    def process(self, slide, item):
        tag = slide["id"]
        folder = self.path.parent / tag
        worker = _isolated if self.state["schedule"]["slots"] > 1 else _local
        previous = None
        last_message = 0.0

        def progress(stage, message):
            nonlocal last_message
            now = time.monotonic()
            if now - last_message >= 0.35:
                last_message = now
                with self.lock:
                    item["message"] = str(message)[:512]
                    self.log(stage, f"{tag} · {item['message']}")
                    self.save()

        with self.lock:
            item.update(
                status="running",
                done=[],
                skipped=[],
                current=None,
                error="",
                project=None,
                story=None,
                ome=None,
                histology=None,
                image_qc=None,
                started_at=time.time(),
                elapsed_s=0,
                stage_started_at=None,
                message="Starting",
            )
            item.setdefault("timings", {})
            self.save()
        try:
            if _linked(folder):
                raise ValueError(f"Linked slide folder: {tag}")
            folder.mkdir(exist_ok=True)
            with worker(folder, progress) as stage:
                for step, opts in _plan(slide):
                    with self.lock:
                        item["current"] = step
                        if self.halt():
                            item.update(
                                status="paused", message="Paused before " + step
                            )
                            break
                        item.update(
                            stage_started_at=time.time(), message=f"Checking {step}"
                        )
                        self.save()
                        self.log("batch", f"{tag} · {step}")
                    identity = [
                        self.state["version"],
                        self.state["manifest_sha256"],
                        tag,
                        step,
                        previous,
                    ]
                    stamp, skipped, project = stage(
                        step, opts, identity, item["seals"].get(step)
                    )
                    with self.lock:
                        item["project"] = project
                        if step == "image_qc":
                            item["image_qc"] = str(
                                folder / step / "report" / "index.html"
                            )
                        elif step == "histology":
                            item["histology"] = str(folder / step)
                        elif step == "story":
                            item["story"] = str(folder / step / "story.html")
                        elif step == "ome":
                            item["ome"] = str(folder / step / _image_name(opts))
                        previous = item["seals"][step] = stamp
                        item["done"].append(step)
                        if skipped:
                            item["skipped"].append(step)
                        else:
                            item["timings"][step] = round(
                                max(0, time.time() - item["stage_started_at"]), 3
                            )
                            self.completed += 1
                        item.update(
                            current=None,
                            stage_started_at=None,
                            message=f"Finished {step}",
                        )
                        self.save()
                else:
                    with self.lock:
                        item.update(status="complete", message="Complete")
        except Exception as exc:
            with self.lock:
                item.update(
                    status="failed",
                    error=str(exc) or type(exc).__name__,
                    message="Failed",
                )
                self.log("batch", f"{tag} · {item['current']} failed · {item['error']}")
        with self.lock:
            item.update(
                elapsed_s=round(max(0, time.time() - item["started_at"]), 3),
                stage_started_at=None,
            )
            self.save()

    def dispatch(self, pending):
        plan = self.state["schedule"]
        if plan["slots"] == 1:
            for slide, item in pending:
                self.process(slide, item)
                if self.paused:
                    break
            return
        # Do not reserve worker threads for waiting CUDA tasks. Admit an eligible
        # CPU slide instead, while retaining the original order in the results.
        queue = [(slide, item, _demand(slide)[1]) for slide, item in pending]
        active = {}
        with ThreadPoolExecutor(max_workers=plan["slots"]) as pool:
            while queue or active:
                while queue and len(active) < plan["slots"] and not self.halt():
                    if active:
                        _, free = _capacity()
                        if free is None or free < plan["memory_gb"] + 1:
                            break
                    i = next(
                        (
                            i
                            for i, (_, _, gpu) in enumerate(queue)
                            if not gpu or not any(active.values())
                        ),
                        None,
                    )
                    if i is None:
                        break
                    slide, item, gpu = queue.pop(i)
                    active[pool.submit(self.process, slide, item)] = gpu
                    with self.lock:
                        self.state["peak_parallel"] = max(
                            self.state["peak_parallel"], len(active)
                        )
                if not active:
                    break
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    active.pop(future)
                    future.result()


def run(
    manifest,
    output,
    log=print,
    stop=None,
    retry=True,
    *,
    pause_after=None,
    schedule=None,
):
    """Run slides and verify finished stages. Pass None to reopen the saved queue."""
    if not str(output or "").strip():
        raise ValueError("Choose a local batch output directory.")
    root = Path(output).expanduser().resolve()
    config = None if manifest is None else _manifest(manifest)
    if pause_after is not None and (type(pause_after) is not int or pause_after < 1):
        raise ValueError("Use a positive stage count.")
    if not (root / "batch.json").exists():
        if config is None:
            raise FileNotFoundError("No saved batch in this folder.")
        if root.exists() and any(p.name != LOCK for p in root.iterdir()):
            raise FileExistsError("Choose a new empty directory for batch output.")
    with _locked(root):
        path = root / "batch.json"
        if path.exists():
            state = _load(root)
            if config is not None and _digest(config) != state["manifest_sha256"]:
                raise ValueError(
                    "The batch manifest changed. Use a new output directory."
                )
            config = _manifest(state["manifest"])
            if [item["id"] for item in state["slides"]] != [
                s["id"] for s in config["slides"]
            ]:
                raise ValueError("Inconsistent batch slide IDs.")
        else:
            if config is None:
                raise FileNotFoundError("No saved batch in this folder.")
            if any(p.name != LOCK for p in root.iterdir()):
                raise FileExistsError("Choose a new empty directory for batch output.")
            state = _new(config, root)
        if state.get("schedule") and (schedule is None or isinstance(schedule, dict)):
            prior = {k: state["schedule"][k] for k in ("max_parallel", "memory_gb")}
            schedule = {**prior, **(schedule or {})}
        plan = resources(schedule, config["slides"])
        if pause_after is not None and plan["slots"] > 1:
            plan.update(
                slots=1, reason="One slide at a time for an exact checkpoint count"
            )
        pending = []
        for slide, item in zip(config["slides"], state["slides"], strict=True):
            if item["status"] == "failed" and not retry:
                continue
            item.update(
                status="pending",
                message="Waiting",
                current=None,
                stage_started_at=None,
                elapsed_s=0,
                started_at=None,
            )
            pending.append((slide, item))
        state.update(
            status="running",
            started_at=time.time(),
            elapsed_s=0,
            schedule=plan,
            peak_parallel=int(bool(pending)),
        )
        coordinator = _Coordinator(path, state, log, stop, pause_after)
        coordinator.save()
        coordinator.dispatch(pending)
        state["elapsed_s"] = _elapsed(state, time.time())
        if coordinator.paused:
            state["status"] = "paused"
        elif all(item["status"] == "complete" for item in state["slides"]):
            state["status"] = "complete"
        else:
            state["status"] = "failed"
        coordinator.save()
        return _public(state)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "manifest",
        help="Path to a JSON manifest or - to resume from the output directory.",
    )
    p.add_argument("output")
    p.add_argument(
        "--skip-failed",
        action="store_true",
        help="Leave previously failed slides untouched.",
    )
    p.add_argument(
        "--pause-after",
        type=int,
        help="Pause before the next stage after N new checkpoints.",
    )
    p.add_argument(
        "--max-parallel", type=int, help="Slide concurrency cap, 0 for auto or 1–8."
    )
    p.add_argument(
        "--memory-gb", type=float, help="GiB of available memory to reserve per slide."
    )
    args = p.parse_args()
    if args.pause_after is not None and args.pause_after < 1:
        p.error("Use a positive stage count.")

    result = run(
        None if args.manifest == "-" else args.manifest,
        args.output,
        pause_after=args.pause_after,
        retry=not args.skip_failed,
        schedule={
            k: v
            for k, v in vars(args).items()
            if k in ("max_parallel", "memory_gb") and v is not None
        }
        or None,
    )
    print(json.dumps(result, indent=2))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
