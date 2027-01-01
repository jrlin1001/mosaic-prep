"""Local optional segmentation. Run this file under DeepCell as a Mesmer adapter."""

import contextlib
import hashlib
import importlib.metadata
import itertools
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

MODELS = ("mesmer", "unmicst", "custom")


def _path(key, root=None, default="", directory=False):
    path = Path(os.environ.get(key, default))
    if not path.is_absolute() or not (path.is_dir() if directory else path.is_file()):
        raise ValueError(
            f"Set {key} to an absolute local path. See OPTIONAL_MODELS.md."
        )
    resolved = path.resolve()
    if root and resolved.is_relative_to(root):
        raise ValueError(f"Choose a trusted {key} outside the image project.")
    # Keep Python venv launchers as symlinks so they retain their environment.
    return path


def _configuration(model, root=None):
    if model not in MODELS:
        raise ValueError("Unknown optional model.")
    key = "MOSAIC_PREP_" + model.upper()
    path = _path(key, root)
    if model == "custom":
        digest = os.environ.get(key + "_SHA256", "").lower()
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"Configure the trusted weights digest in {key}_SHA256.")
        kind = os.environ.get(key + "_KIND", "cells")
        if kind not in ("cells", "nuclei"):
            raise ValueError(f"Use cells or nuclei for {key}_KIND.")
        return path, digest, kind
    if path.suffix.lower() == ".py":
        python = _path(key + "_PYTHON", root, sys.executable)
        if model == "mesmer" and path.samefile(__file__):
            _path(key + "_MODEL", root, directory=True)
        command = [str(python), "-I", "-u", str(path)]
    else:
        command = [str(path)]
    executable = Path(command[0])
    if (
        not os.access(executable, os.X_OK)
        or executable.suffix.lower() in (".cmd", ".bat", ".ps1", ".sh")
        or (os.name == "nt" and executable.suffix.lower() != ".exe")
    ):
        raise ValueError("Use a trusted native executable or a Python adapter.")
    return command


def availability():
    """Local configuration only. Never start programs or load a model for discovery."""
    result = {}
    for model in MODELS:
        try:
            _configuration(model)
            result[model] = True
        except (OSError, ValueError):
            result[model] = False
    return result


def _labels(path, shape):
    """Reject wrong dimensions and unsafe dtypes. Compact sparse IDs before merging."""
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > math.prod(shape) * 8 + 4096
    ):
        raise ValueError("Missing or oversized adapter labels.npy.")
    labels = np.load(path, allow_pickle=False, mmap_mode="r")
    if not isinstance(labels, np.memmap):
        if hasattr(labels, "close"):
            labels.close()
        raise TypeError("Use a single uncompressed NPY label plane.")
    try:
        if labels.shape != shape or labels.dtype.kind not in "iu" or labels.min() < 0:
            raise ValueError(
                "Expected a nonnegative integer label plane matching the input window."
            )
        ids, inverse = np.unique(labels, return_inverse=True)
        compact = inverse.reshape(shape).astype(np.uint32)
        if ids[0] != 0:
            compact += 1
        return compact
    finally:
        labels._mmap.close()


@contextlib.contextmanager
def _worker(command):
    """One model process per run. Only one halo window is on disk at a time."""
    temp = tempfile.TemporaryDirectory(prefix="Prep model ")
    with temp as folder, ThreadPoolExecutor(max_workers=1) as pool:
        root = Path(folder)
        env = {
            k: val
            for k, val in os.environ.items()
            if k not in ("PYTHONPATH", "PYTHONHOME")
        }
        with subprocess.Popen(
            command,
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            shell=False,
            env=env,
        ) as process:

            def predict(pixels, request):
                target = root / "labels.npy"
                target.unlink(missing_ok=True)
                np.save(root / "input.npy", pixels, allow_pickle=False)
                process.stdin.write(
                    json.dumps(request, allow_nan=False).encode() + b"\n"
                )
                process.stdin.flush()
                line = pool.submit(process.stdout.readline, 4097).result(timeout=600)
                if not line or len(line) > 4096:
                    raise ValueError(
                        "Adapter failed. Check its local installation and stderr."
                    )
                response = json.loads(line)
                if (
                    not isinstance(response, dict)
                    or response.get("device") != request["device"]
                ):
                    raise ValueError("Adapter did not confirm the requested device.")
                version = response.get("version")
                digest = response.get("weights_sha256")
                if (
                    not isinstance(version, str)
                    or not 0 < len(version) <= 256
                    or not isinstance(digest, str)
                    or not re.fullmatch("[0-9a-f]{64}", digest)
                ):
                    raise ValueError(
                        "Adapter must identify its version and weights SHA-256."
                    )
                return _labels(target, pixels.shape[:2]), (version, digest)

            try:
                yield predict
                process.stdin.close()
                if process.wait(timeout=30) != 0:
                    raise ValueError("Adapter exited with an error.")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()


def segment_optional(
    v,
    out,
    *,
    channel,
    diameter,
    device,
    model,
    secondary,
    tile,
    halo,
    flow,
    prob,
    min_size,
    expansion,
    log,
):
    """Dispatch trusted, explicitly configured engines. Never fall back to another model."""
    from segment import sha
    from source import save

    if expansion != 0:
        raise ValueError("Expansion is unavailable for optional models.")
    if (
        model not in MODELS
        or device not in ("cpu", "cuda")
        or type(channel) is not int
        or not 0 <= channel < len(v.names)
        or type(tile) is not int
        or not 256 <= tile <= 2048
        or type(halo) is not int
        or not 16 <= halo <= 256
        or type(min_size) is not int
        or not 1 <= min_size <= 2000
        or not 5 <= diameter <= 100
    ):
        raise ValueError(
            "Check the model, device, channel, diameter and window settings."
        )
    if secondary is not None and (
        type(secondary) is not int
        or not 0 <= secondary < len(v.names)
        or secondary == channel
    ):
        raise ValueError("Select a distinct valid secondary channel.")
    if model == "mesmer" and secondary is None:
        raise ValueError(
            "Mesmer requires DNA and a second membrane or cytoplasmic marker."
        )
    if model == "unmicst" and secondary is not None:
        raise ValueError("Use a single DNA channel for UnMICST + S3Segmenter.")
    root = getattr(getattr(v, "v", v), "folder", None)
    config = _configuration(model, Path(root).resolve() if root else None)
    out = Path(out)
    if model == "custom":
        from segment import _run

        weights, expected, kind = config
        if sha(weights) != expected:
            raise ValueError(
                "Custom Cellpose weights do not match MOSAIC_PREP_CUSTOM_SHA256."
            )
        result = _run(
            v,
            out,
            channel=channel,
            diameter=diameter,
            device=device,
            model=model,
            secondary=secondary,
            tile=tile,
            halo=halo,
            flow=flow,
            prob=prob,
            min_size=min_size,
            expansion=0,
            log=log,
            weights=weights,
        )
        if result["weights_sha256"] != expected:
            raise ValueError("Custom Cellpose weights changed during segmentation.")
        result["kind"] = kind
        save(out / "segmentation.json", result)
        return result
    return _external(
        v,
        out,
        config,
        model,
        channel,
        secondary,
        diameter,
        device,
        tile,
        halo,
        min_size,
        log,
    )


def _external(
    v,
    out,
    command,
    model,
    channel,
    secondary,
    diameter,
    device,
    tile,
    halo,
    min_size,
    log,
):
    import tifffile as tf

    from prep_io import read_workers
    from segment import _limits, finish_mask, merge_window, sha
    from source import save

    start = time.perf_counter()
    v.verify()
    channels = [channel] + ([] if secondary is None else [secondary])
    mpp = v.settings.get("pixel")
    if type(mpp) not in (float, int) or not math.isfinite(mpp) or mpp <= 0:
        raise ValueError(
            "Set the image pixel size in µm before using external segmentation."
        )
    # The adapter receives corrected native intensities. Limits are for preview only.
    limits = [_limits(v, c, read_workers(v.settings)) for c in channels]
    ys, xs = [
        np.linspace(0, n, math.ceil(n / tile) + 1, dtype=int).tolist()
        for n in (v.h, v.w)
    ]
    count = (len(ys) - 1) * (len(xs) - 1)
    adapter_hash = sha(command[-1])
    executable_hash = sha(command[0])
    out.mkdir(parents=True, exist_ok=False)
    mask_path = out / "labels.tif"
    mask = tf.memmap(
        mask_path,
        shape=(v.h, v.w),
        dtype="uint32",
        photometric="minisblack",
        bigtiff=v.h * v.w >= 10**9,
    )
    offset = links = 0
    identity = None
    try:
        with _worker(command) as predict:
            windows = itertools.product(itertools.pairwise(ys), itertools.pairwise(xs))
            for i, ((y, yy), (x, xx)) in enumerate(windows, 1):
                log("segment", f"{model} · window {i}/{count} · {offset:,} objects")
                top, left = max(0, y - halo), max(0, x - halo)
                h, w = min(v.h, yy + halo) - top, min(v.w, xx + halo) - left
                pixels = np.stack(
                    [v.read(c, left, top, w, h) for c in channels], axis=-1
                )
                request = {
                    "protocol": 1,
                    "model": model,
                    "device": device,
                    "pixel_size_um": mpp,
                    "diameter_px": diameter,
                    "min_size": min_size,
                    "index": i,
                    "shape_yxc": list(pixels.shape),
                }
                labels, reported = predict(pixels, request)
                if identity is not None and reported != identity:
                    raise ValueError(
                        "Adapter version or weights changed between windows."
                    )
                identity = reported
                offset, n = merge_window(
                    mask, labels, top, left, (y, x, yy - y, xx - x), offset
                )
                links += n
        mask.flush()
    finally:
        mask._mmap.close()
    n = finish_mask(mask_path, min_size)
    if not n:
        raise ValueError(
            "Adapter detected no objects. Check the input channels and settings."
        )
    v.verify()
    if sha(command[-1]) != adapter_hash or sha(command[0]) != executable_hash:
        raise ValueError("Adapter files changed during segmentation.")
    result = {
        "engine": "Mesmer" if model == "mesmer" else "UnMICST + S3Segmenter",
        "version": identity[0],
        "weights_sha256": identity[1],
        "model": model,
        "kind": "cells" if model == "mesmer" else "nuclei",
        "device": device,
        "adapter_sha256": adapter_hash,
        "executable_sha256": executable_hash,
        "protocol": 1,
        "channels": [v.names[c] for c in channels],
        "shape_yx": [v.h, v.w],
        "normalization": limits,
        "input": "native corrected",
        "pixel_size_um": mpp,
        "diameter_px": diameter,
        "min_size": min_size,
        "window": tile,
        "halo": halo,
        "edges_yx": [ys, xs],
        "matched_across_windows": links,
        "removed_after_merge": offset - n,
        "count": n,
        "mask_sha256": sha(mask_path),
        "seconds": round(time.perf_counter() - start, 3),
    }
    save(out / "segmentation.json", result)
    return result


def _mesmer():
    """Example adapter entry point. Invoke in a separate DeepCell environment."""
    reply = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        model_dir = _path("MOSAIC_PREP_MESMER_MODEL", directory=True)
        import tensorflow as tf
        from deepcell.applications import Mesmer

        app = None
        for line in sys.stdin:
            request = json.loads(line)
            if request["model"] != "mesmer" or request["protocol"] != 1:
                raise ValueError("Expected a Mosaic Prep Mesmer request.")
            if app is None:
                device = request["device"]
                if device == "cpu":
                    tf.config.set_visible_devices([], "GPU")
                elif not tf.config.list_physical_devices("GPU"):
                    raise ValueError("The DeepCell environment has no available GPU.")
                model = tf.keras.models.load_model(str(model_dir), compile=False)
                app = Mesmer(model=model)
                digest = hashlib.sha256()
                for weight in model.weights:
                    digest.update(weight.numpy().tobytes())
                metadata = {
                    "version": importlib.metadata.version("deepcell"),
                    "device": device,
                    "weights_sha256": digest.hexdigest(),
                }
            pixels = np.load("input.npy", allow_pickle=False)
            predicted = app.predict(
                pixels[None].astype("float32"),
                image_mpp=request["pixel_size_um"],
                compartment="whole-cell",
            )
            np.save(
                "labels.npy",
                predicted[0, :, :, 0].astype(np.uint32),
                allow_pickle=False,
            )
            print(json.dumps(metadata), file=reply, flush=True)


if __name__ == "__main__":
    _mesmer()
