"""Launch a local Mosaic Data session with an independent working CSV."""

import argparse
import json
from pathlib import Path
import shutil
import sys
import threading
import webbrowser

from segment import sha
from source import save
from story import make_story
from virtual import VirtualImage
from workflow import current, key

# Keep Data as a separate application, including its own local token and API.
sys.path.insert(0, str(Path(__file__).resolve().parent / "mosaic_data"))
try:
    from bridge import LocalServer
finally:
    sys.path.pop(0)


def prepare(v, scale=4, channels=None, title=None, log=print, native=False):
    v.verify()
    run = current(v)
    if not run or not (run / "measurements.json").exists():
        raise ValueError("Quantify the mask before opening Mosaic Data.")
    info = json.loads((run / "measurements.json").read_text(encoding="utf8"))
    seg = json.loads((run / "segmentation.json").read_text(encoding="utf8"))
    folder = v.folder / ("Review-" + key())
    folder.mkdir()
    if channels is None:
        channels = list(range(len(v.names)))
    try:
        for file, k in [("cells.csv", "table_sha256"), ("labels.tif", "mask_sha256")]:
            shutil.copyfile(run / file, folder / file)
            if sha(folder / file) != info[k]:
                raise ValueError("Analysis files changed since quantification.")
        if native:
            from stitched import export_ome

            image = "image.ome.tif"
            export_ome(v, folder / image, log)
        else:
            image = "story.html"
            make_story(v, folder / image, title or v.folder.name, channels, scale, log)
        role = "nuclei" if seg.get("kind", seg["model"]) == "nuclei" else "mask"
        config = {
            "story": image,
            role: "labels.tif",
            "table": "cells.csv",
            "idColumn": "CellID",
            "colorBy": "CD45" if "CD45" in v.names else v.names[0],
            "bounds": [0, 0, v.w, v.h],
        }
        v.verify()
        save(
            folder / "source.json",
            dict(
                run=run.name,
                mask_sha256=info["mask_sha256"],
                table_sha256=info["table_sha256"],
            ),
        )
        save(folder / "session.json", config)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder


def latest(v):
    run = current(v)
    if not run:
        return None
    for f in sorted(v.folder.glob("Review-*/session.json"), reverse=True):
        try:
            if (
                not f.parent.is_symlink()
                and json.loads((f.parent / "source.json").read_text(encoding="utf8"))[
                    "run"
                ]
                == run.name
            ):
                return f.parent
        except (OSError, KeyError, ValueError):
            continue
    return None


def server(folder):
    folder = Path(folder).resolve()
    cfg = json.loads((folder / "session.json").read_text(encoding="utf8"))
    for k in ("story", "table", "nuclei", "mask"):
        if k in cfg:
            path = (folder / cfg[k]).resolve(strict=True)
            if path.parent != folder:
                raise ValueError("Session files must be inside the review folder.")
            cfg[k] = str(path)
    return LocalServer(cfg)


def launch(folder):
    s = server(folder)

    def run():
        with s:
            s.serve_forever(0.2)

    threading.Thread(target=run, daemon=True).start()
    return s


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument(
        "--resume", action="store_true", help="Open an existing Review folder"
    )
    p.add_argument(
        "--native",
        action="store_true",
        help="Export a native OME-TIFF instead of a display story",
    )
    p.add_argument("--scale", type=int, default=4)
    p.add_argument("--device", choices=["cpu", "cuda"])
    a = p.parse_args()
    folder = (
        a.folder
        if a.resume
        else prepare(
            VirtualImage(a.folder, device=a.device), scale=a.scale, native=a.native
        )
    )
    print("Review folder", folder)
    with server(folder) as s:
        webbrowser.open(s.url)
        try:
            s.serve_forever(0.2)
        except KeyboardInterrupt:
            pass
