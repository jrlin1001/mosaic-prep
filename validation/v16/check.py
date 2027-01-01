"""Recover known perturbations of the pre-aligned Orion CRC33_01 H&E image."""

import argparse
import hashlib
import io
import json
from pathlib import Path
from urllib.request import Request, urlopen

import cv2
import numpy as np
import tifffile

from multimodal import map_points, register

BASE = "https://lin-2023-orion-crc.s3.amazonaws.com/data/CRC33_01/"
SOURCES = {
    "DNA.tif": (
        BASE + "P37_S76_01_A24_C59qX_E15_20220302_235136_561323-zlib.ome.tiff",
        47088812824,
        "b897d461c85ca6a0593950575db2993b1cb12f96faee1f9d026e9a812aa4f32e",
    ),
    "HE.tif": (
        BASE + "19510_C33_US_SCAN_OR_001__160715-2-registered.ome.tif",
        390336926,
        "c23dbc6c5545daacc79c2f1a222bc4951fb5dfc641f88a08a837cfa50d6dde2e",
    ),
}
SIZE = (662, 960)
CASES = [(0, 1), (15, 1.06), (44, 0.93), (90, 1), (-12, 0.73), (180, 1)]


class RemotePyramid(io.RawIOBase):
    """Read just the blocks needed by tifffile. Reject whole-object responses."""

    def __init__(self, url, length):
        self.url, self.length, self.pos = url, length, 0
        self.name = url.split("/")[-1]
        self.blocks = {}

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.length)[whence] + offset
        return self.pos

    def tell(self):
        return self.pos

    def read(self, size=-1):
        if size < 0 or size > 16 * 1024**2:
            raise ValueError("Unexpected unbounded TIFF read")
        stop = min(self.pos + size, self.length)
        buf = bytearray()
        block = 1024**2
        while self.pos < stop:
            start = (self.pos // block) * block
            end = min(start + block, self.length)
            if start not in self.blocks:
                req = Request(
                    f"{self.url}?x-id=GetObject&part={start}",
                    headers={"Range": f"bytes={start}-{end - 1}"},
                )
                with urlopen(req, timeout=60) as response:
                    expected = f"bytes {start}-{end - 1}/{self.length}"
                    if (
                        response.status != 206
                        or response.headers.get("Content-Range") != expected
                    ):
                        raise OSError("Unexpected byte range from S3")
                    data = response.read(block + 1)
                    if len(data) != end - start:
                        raise OSError("Incomplete S3 block")
                    self.blocks[start] = data
            buf.extend(self.blocks[start][self.pos - start : stop - start])
            self.pos = min(end, stop)
        return bytes(buf)


def thumbnail(name, folder, save_pair=None):
    url, length, digest = SOURCES[name]
    if folder:
        arr = tifffile.imread(folder / name)
    else:
        with (
            RemotePyramid(url, length) as stream,
            tifffile.TiffFile(stream, _multifile=False, is_ome=False) as tif,
        ):
            arr = tif.pages[0].pages[4].asarray(maxworkers=1)
    if hashlib.sha256(arr.tobytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected pixel data for {name}")
    if save_pair:
        # Fifth SubIFD, 32-fold downsampled from the registered 0.325 µm/px canvas.
        tifffile.imwrite(
            save_pair / name,
            arr,
            photometric="rgb" if arr.ndim == 3 else "minisblack",
            resolution=(10000 / 10.4, 10000 / 10.4),
            resolutionunit="CENTIMETER",
            ome=True,
            metadata={
                "axes": "YXS" if arr.ndim == 3 else "YX",
                "PhysicalSizeX": 10.4,
                "PhysicalSizeY": 10.4,
                "PhysicalSizeXUnit": "µm",
                "PhysicalSizeYUnit": "µm",
                "Channel": {"Name": ["H&E" if arr.ndim == 3 else "DNA"]},
            },
        )
    return cv2.resize(arr, SIZE, interpolation=cv2.INTER_AREA)


def run(folder, save_pair=None):
    if save_pair:
        save_pair.mkdir(exist_ok=False)
    fixed, moving = (thumbnail(name, folder, save_pair) for name in SOURCES)
    w, h = SIZE
    probes = np.array(
        [[w * i / 5, h * j / 5] for i in range(1, 5) for j in range(1, 5)]
    )
    trials = []
    for angle, zoom in CASES:
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, zoom)
        matrix[:, 2] += [32, -23]
        perturbed = cv2.warpAffine(moving, matrix, SIZE, borderValue=(255, 255, 255))
        for mode in ("rigid", "affine"):
            result = register(
                fixed, perturbed, mode=mode, scale=1 / zoom, log=lambda *_: None
            )
            recovered = map_points(result, probes @ matrix[:, :2].T + matrix[:, 2])
            errors = np.linalg.norm(recovered - probes, axis=1)
            trials.append(
                {
                    "angle_deg": angle,
                    "zoom": zoom,
                    "mode": mode,
                    "method": result["method"],
                    "inliers": len(result["fixed_points"]),
                    "correlation": round(result["score"], 6),
                    "mean_px": round(float(errors.mean()), 6),
                    "max_px": round(float(errors.max()), 6),
                }
            )
    return {
        "sample": "CRC33_01",
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "tifffile": tifffile.__version__,
        "thumbnail_wh": SIZE,
        "translation_xy": [32, -23],
        "trials": trials,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--folder", type=Path, help="Local directory with DNA.tif and HE.tif"
    )
    source.add_argument(
        "--fetch", action="store_true", help="Read public TIFF subimages from S3"
    )
    parser.add_argument(
        "--out", type=Path, help="Write JSON to this file instead of stdout"
    )
    parser.add_argument(
        "--save-pair",
        type=Path,
        help="Save both verified pyramid images to a new folder for GUI review",
    )
    args = parser.parse_args()
    summary = run(args.folder, args.save_pair)
    text = json.dumps(summary, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    if any(t["mean_px"] >= 1 or t["correlation"] <= 0.32 for t in summary["trials"]):
        raise SystemExit("Registration regression threshold exceeded")
