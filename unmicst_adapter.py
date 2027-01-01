"""Mosaic Prep protocol 1 for local UnMICST Solo 1.5 and S3segmenter, CPU."""

import hashlib
import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import tifffile as tf
from skimage.transform import resize


def _path(name):
    path = Path(os.environ[name])
    if not path.is_absolute() or not path.is_file():
        raise ValueError(f"Set {name} to an absolute local file.")
    # Keep virtual environment interpreter symlinks intact.
    return path


def _digest(files):
    result = hashlib.sha256()
    for path in files:
        if path.stat().st_size < 1:
            raise ValueError(f"Empty model or script file: {path.name}")
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024**2), b""):
                result.update(block)
    return result.hexdigest()


def _load(script):
    # The upstream command rewrites CUDA visibility. Its inference API allows
    # one CPU-only session to be retained for all overlapping windows.
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    model = script.parent / "models" / "nucleiDAPI1-5"
    files = [
        model / name
        for name in (
            "hp.data",
            "datasetMean.data",
            "datasetStDev.data",
            "model.ckpt.index",
            "model.ckpt.data-00000-of-00001",
        )
    ]
    digest = _digest(files)
    sys.path.insert(0, str(script.parent))
    spec = importlib.util.spec_from_file_location("mosaic_solo", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    net = module.UNet2D
    net.singleImageInferenceSetup(str(model), -1, -1, -1)
    devices = {d.device_type for d in net.Session.list_devices()}
    if devices != {"CPU"} or net.hp["nClasses"] != 3:
        raise RuntimeError("Expected the three-class Solo network on CPU only.")
    if _digest(files) != digest:
        raise RuntimeError("UnMICST checkpoint changed while loading.")
    return net, digest


def _predict(net, s3, python, dna, mpp):
    if not math.isfinite(mpp) or mpp <= 0:
        raise ValueError("Provide calibrated pixel spacing in µm.")
    shape = tuple(int(n * (mpp / 0.65)) for n in dna.shape)
    if min(shape) < 1 or max(shape) > 4096:
        raise ValueError("Check the calibration or reduce the tile size.")
    if dna.max() == dna.min():
        return np.zeros(dna.shape, dtype="uint32")
    # Solo's 'cells' input is the resized native integer image, converted to
    # [0,1] by skimage. It uses classes 1 (contour) and 2 (foreground).
    cells = resize(dna, shape)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as work:
        root = Path(work)
        source = root / "window.ome.tif"
        tf.imwrite(
            source,
            dna,
            photometric="minisblack",
            ome=True,
            metadata={"axes": "YX", "PhysicalSizeX": mpp, "PhysicalSizeY": mpp},
        )
        maps = []
        for index, suffix in [(1, "Contours"), (2, "Nuclei")]:
            field = net.singleImageInference(cells, "accumulate", index)
            if field.shape != shape or not np.isfinite(field).all():
                raise ValueError("Invalid UnMICST probability plane.")
            raw = np.uint8(255 * np.clip(field, 0, 1))
            restored = np.uint8(255 * resize(raw, dna.shape))
            path = root / f"window_{suffix}PM_1.tif"
            tf.imwrite(path, restored, photometric="minisblack")
            maps.append(path)
        # S3's plate mode bypasses tissue masking on this one-channel window.
        subprocess.run(
            [
                str(python),
                "-E",
                "-s",
                str(s3),
                "--imagePath",
                str(source),
                "--outputPath",
                str(root),
                "--contoursClassProbPath",
                str(maps[0]),
                "--nucleiClassProbPath",
                str(maps[1]),
                "--probMapChan",
                "1",
                "--crop",
                "plate",
                "--numWorkers",
                "1",
            ],
            cwd=root,
            check=True,
            timeout=480,
            stdin=subprocess.DEVNULL,
            stdout=sys.stderr,
        )
        labels = tf.imread(root / "window" / "nuclei.ome.tif", key=0)
        if (
            labels.shape != dna.shape
            or labels.dtype.kind not in "iu"
            or labels.min() < 0
        ):
            raise ValueError("Expected a native-resolution S3 nuclear label plane.")
        return labels


def main():
    # Reserve the protocol stream. Redirect third-party Python and native logs.
    with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf8") as replies:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        solo = _path("MOSAIC_PREP_SOLO_SCRIPT")
        s3 = _path("MOSAIC_PREP_S3_SCRIPT")
        python = _path("MOSAIC_PREP_S3_PYTHON")
        net = None
        try:
            for line in sys.stdin:
                req = json.loads(line)
                if (req["protocol"], req["model"], req["device"]) != (
                    1,
                    "unmicst",
                    "cpu",
                ):
                    raise ValueError("This adapter supports UnMICST Solo on CPU only.")
                a = np.load("input.npy", allow_pickle=False)
                if (
                    list(a.shape) != req["shape_yxc"]
                    or a.ndim != 3
                    or a.shape[2] != 1
                    or a.dtype not in (np.uint8, np.uint16)
                ):
                    raise ValueError("Provide one uint8 or uint16 DNA plane.")
                if net is None:
                    net, digest = _load(solo)
                version = f"Solo1.5-{_digest([solo])} S3segmenter-{_digest([s3])}"
                labels = _predict(net, s3, python, a[:, :, 0], req["pixel_size_um"])
                np.save("labels.npy", labels, allow_pickle=False)
                print(
                    json.dumps(
                        {"version": version, "device": "cpu", "weights_sha256": digest}
                    ),
                    file=replies,
                    flush=True,
                )
        finally:
            if net is not None:
                net.singleImageInferenceCleanup()


if __name__ == "__main__":
    main()
