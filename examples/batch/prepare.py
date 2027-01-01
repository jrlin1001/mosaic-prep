"""Recreate the two release ZIPs offline, verify their digests, then extract them."""

import argparse
import hashlib
from pathlib import Path
import shutil
import zipfile

SOURCE = Path(__file__).resolve().parent
FIXTURES = {"Batch24": ("Batch24", 12), "Quick50": ("Mosaic_Quick50", 1)}


def prepare(destination):
    destination.mkdir(parents=True, exist_ok=False)
    for kit, (root, count) in FIXTURES.items():
        name = f"Mosaic_Prep_v1.9_{kit}.zip"
        checksum = SOURCE / (name + ".sha256")
        expected, filename = checksum.read_text(encoding="ascii").split()
        if filename != name:
            raise ValueError(f"Unexpected filename in {checksum.name}")
        output = destination / name
        with output.open("xb") as stream:
            for number in range(1, count + 1):
                part = name if count == 1 else f"{name}.{number:03d}"
                with (SOURCE / "archives" / part).open("rb") as src:
                    shutil.copyfileobj(src, stream)
        with output.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != expected:
            raise ValueError(f"SHA-256 mismatch for {name}")
        with zipfile.ZipFile(output) as z:
            members = z.namelist()
            if len(set(members)) != len(members) or any(
                not item.startswith(root + "/")
                or ".." in item.split("/")
                or "\\" in item
                or ":" in item
                for item in members
            ):
                raise ValueError(f"Unexpected ZIP paths in {name}")
            z.extractall(destination)
        shutil.copyfile(checksum, destination / checksum.name)
        print(name, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="New directory for the archives and extracted data"
    )
    prepare(parser.parse_args().directory)
