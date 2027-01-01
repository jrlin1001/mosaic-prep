"""Download the original public MCMICRO Exemplar-001 or Exemplar-002 acquisition and paired profiles."""

import hashlib
import json
import shutil
import argparse
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URL = "https://mcmicro.s3.amazonaws.com/exemplars/002/exemplar-002/"


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(root, entry, sample="002"):
    if sample not in ("001", "002"):
        raise ValueError("Choose 001 or 002.")
    key, sha = entry
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        if digest(path) != sha:
            raise ValueError(
                "Existing file differs from validation data. Choose another folder. "
                + key
            )
        return
    part = path.with_suffix(path.suffix + ".part")
    for attempt in range(3):
        try:
            with (
                urllib.request.urlopen(
                    URL.replace("002", sample) + key, timeout=120
                ) as src,
                part.open("wb") as dst,
            ):
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if digest(part) != sha:
                raise ValueError("Checksum mismatch for " + key)
            part.replace(path)
            print("Verified", key, flush=True)
            return
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("output", nargs="?")
    ap.add_argument("--sample", choices=["001", "002"], default="002")
    args = ap.parse_args()
    root = Path(args.output or "exemplar-" + args.sample)
    entries = json.loads(
        Path(__file__).with_name("exemplar-" + args.sample + "-sha256.json").read_text()
    )
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda e: download(root, e, args.sample), entries.items()))
    print("Ready", root.resolve())
