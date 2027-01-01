"""Build AppendDemo with its offline preview, then run Prep on a clean extraction."""

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import tifffile as tf

HERE = Path(__file__).resolve().parent


def command(script, *args):
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", HERE / script, *args], check=True)


def preview(example, results):
    design = json.loads((example / "truth/design.json").read_text(encoding="utf8"))
    stack = tf.imread(results / "Demo/ome/slide.ome.tif")
    cycles = stack.reshape(3, 4, 624, 2, 768, 2).mean(axis=(3, 5))
    scale = np.array([27000, 22000, 22500, 21000])[:, None, None]
    planes = []
    for cycle in cycles:
        display = np.uint8(255 * np.clip((cycle - 450) / scale, 0, 1) ** 0.76)
        planes.append(base64.b64encode(display).decode("ascii"))
    html = (HERE / "guide.html.in").read_text(encoding="utf8")
    html = html.replace("__PLANES__", json.dumps(planes)).replace("__NAMES__", json.dumps(design["channels"]))
    (example / "Mosaic_Prep_Quickstart.html").write_text(html, encoding="utf8")
    shutil.copyfile(HERE / "validated.txt", example / "validated.txt")


def build(dest):
    dest.mkdir(parents=True, exist_ok=False)
    archive = dest / "Mosaic_Prep_Append_Demo.zip"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        example = root / "AppendDemo"
        command("generate.py", example)
        command("run.py", example, root / "Results")
        preview(example, root / "Results")
        with zipfile.ZipFile(archive, "x") as output:
            for f in sorted(example.rglob("*")):
                if f.is_file():
                    item = zipfile.ZipInfo(f.relative_to(root).as_posix(), (2026, 12, 31, 0, 0, 0))
                    item.external_attr = 0o100644 << 16
                    output.writestr(item, f.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(archive) as z:
            if len(z.namelist()) != 54 or z.testzip() is not None:
                raise ValueError("Unexpected archive contents")
            z.extractall(root / "Clean copy")
        command("run.py", root / "Clean copy/AppendDemo", root / "Fresh results",
                "--report", dest / "append-demo-source.json")
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name
    archive.with_suffix(".zip.sha256").write_text(checksum + "\n", encoding="ascii")
    print(checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination.resolve())
