"""Local, single-user Mosaic Prep application."""

import os

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"
import argparse
import base64
import io
import json
import math
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image

from project import build, overview
from story import PALETTE, make_story
from virtual import VirtualImage, display
from workflow import analyze, append, current

root = Path.home() / "Mosaic Prep"
prefix = "/" + secrets.token_urlsafe(24) + "/"
lock = threading.RLock()
state = dict(running=False, stage="Ready", message="", view=None, error="", story=None)
active = None
sessions = []


def uid():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def report(stage, message):
    with lock:
        state.update(stage=stage, message=message)


def reopen(folder):
    global active
    folder = Path(folder).expanduser().resolve()
    if folder.is_file():
        if folder.name != "project.json":
            raise ValueError("Choose project.json or its containing folder.")
        folder = folder.parent
    v = VirtualImage(folder)
    a = v.meta["alignment"][0]
    cells = current(v)
    info = None
    if cells:
        info = json.loads((folder / "analysis.json").read_text(encoding="utf8"))
        info["path"] = str(cells)
    from review import latest

    last = latest(v)
    matches = []
    if v.stitched:
        for g, registration in zip(v.groups[1:], v.meta["alignment"][1:]):
            matched = len(registration["ncc"]) - len(registration["estimated"])
            scores = [
                s
                for i, s in enumerate(registration["ncc"])
                if i not in registration["estimated"]
            ]
            matches.append(
                f"{g['names'][registration['anchor']]} · {matched}/{len(registration['ncc'])} direct matches · minimum correlation {min(scores):.3f} · correction {g['correction']}"
            )
    summary = dict(
        matches=matches,
        can_raw=any(
            g.get("correction", v.settings["correction"]) != "none" for g in v.groups
        ),
        cells=info,
        stitched=v.stitched,
        review=str(last) if last else None,
        anchor=v.settings["anchor"],
        w=v.w,
        h=v.h,
        names=v.names,
        cycles=[j + 1 for j, c in v.channels],
        pixel=v.settings["pixel"],
        positions=v.positions[0].tolist(),
        tile=v.groups[0]["size"],
        correction=v.settings["correction"],
        folder=str(folder),
        warnings=v.meta["warnings"],
        edges=a.get("edges"),
        accepted=a.get("accepted"),
        seconds=v.meta["seconds"],
        title=Path(v.groups[0]["files"][0]).name
        if v.stitched
        else Path(v.groups[0]["files"][0]).parent.name,
    )
    if summary["title"] == "raw" or "rc" in v.groups[0]:
        summary["title"] = Path(v.groups[0]["files"][0]).parent.parent.name
    with lock:
        active = v
        layer.cache_clear()
        state.update(view=summary, story=None)


def start(task, d):
    with lock:
        if state["running"]:
            raise ValueError("Wait for the active job to finish.")
        state.update(
            trial=None,
            review=None,
            ome=None,
            running=True,
            stage=task,
            message="Starting…",
            error="",
            story=None,
        )

    def run():
        try:
            if task in ("append", "analyze", "preview", "review", "ome", "export") and (
                active is None or d["folder"] != str(active.folder)
            ):
                raise ValueError("Active project changed. Reload this page.")
            if task == "stitched":
                from stitched import import_stitched

                folder = (
                    Path(d["output"]).expanduser() if d.get("output") else root
                ) / ("Run-" + uid())
                import_stitched(d["path"], folder, log=report, **d["options"])
                reopen(folder)
            elif task == "ome":
                from stitched import export_ome

                output = export_ome(
                    active, active.folder / ("Combined-" + uid() + ".ome.tif"), report
                )
                with lock:
                    state["ome"] = str(output)
            elif task == "review":
                from review import prepare, launch

                if d.get("resume"):
                    from review import latest

                    where = latest(active)
                    if not where:
                        raise ValueError("No review for the active analysis.")
                    if where.is_symlink():
                        raise ValueError("Use a local Review folder.")
                else:
                    where = prepare(
                        active,
                        d["scale"],
                        d["channels"],
                        d["title"],
                        report,
                        d.get("native", False),
                    )
                running = launch(where)
                sessions.append(running)
                with lock:
                    state["view"]["review"] = str(where)
                    state["review"] = dict(url=running.url, path=str(where))
            elif task == "preview":
                from preview import preview

                result = preview(active, d.get("point"), d["segmentation"], report)
                with lock:
                    state["trial"] = result
            elif task == "analyze":
                analyze(active, d, report)
                reopen(active.folder)
            elif task == "append":
                dest = active.folder.parent / ("Run-" + uid())
                append(
                    active,
                    d["path"],
                    dest,
                    d["names"],
                    d["reuse"],
                    report,
                    **d.get("options", {}),
                )
                reopen(dest)
            elif task == "build":
                folder = (
                    Path(d["output"]).expanduser() if d.get("output") else root
                ) / ("Run-" + uid())
                build(d["path"], folder, d["settings"], report)
                reopen(folder)
            elif task == "open":
                reopen(d["path"])
            else:
                title = d["title"].strip()
                if not title or len(title) > 160:
                    raise ValueError("Enter a short story title.")
                path = active.folder / ("Mosaic-" + uid() + ".html")
                indices = d["channels"]
                if any(
                    type(i) != int or i < 0 or i >= len(active.names) for i in indices
                ):
                    raise ValueError("Invalid channels")
                result = make_story(active, path, title, indices, d["scale"], report)
                with lock:
                    state["story"] = dict(path=str(path), **result)
            report("Ready", "")
        except Exception as e:
            traceback.print_exc()
            with lock:
                state.update(stage="Stopped", error=str(e) or type(e).__name__)
        finally:
            with lock:
                state["running"] = False

    threading.Thread(target=run).start()
    return {}


@lru_cache(maxsize=32)
def layer(v, ch, x, y, w, h, s, corrected):
    return display(v.read(ch, x, y, w, h, s, corrected))


def render(d):
    v = active
    if v is None or d["folder"] != str(v.folder):
        raise ValueError("Reload this page to see the active project.")
    v.verify()
    if d.get("point"):
        w, h = min(v.w, 960), min(v.h, 800)
        x, y = [
            max(0, min(n - k, int(a) - k // 2))
            for n, k, a in zip((v.w, v.h), (w, h), d["point"])
        ]
        scale = 1
    else:
        x = y = 0
        w, h = v.w, v.h
        scale = 2 ** min(7, max(0, math.ceil(math.log2(max(w, h) / 1152))))
    channels = d["channels"]
    if not 1 <= len(channels) <= 4:
        raise ValueError("Select 1 to 4 channels.")
    rgb = np.zeros((math.ceil(h / scale), math.ceil(w / scale), 3), np.uint16)
    limits = []
    for ch, color in zip(channels, PALETTE):
        a, lim = layer(v, ch, x, y, w, h, scale, d["corrected"])
        limits.append(lim)
        rgb += (
            a.astype("uint16")[:, :, None]
            * np.array(list(bytes.fromhex(color)), np.uint16)
            // 255
        )
    if d.get("outlines") and current(v):
        import tifffile as tf

        labels = tf.memmap(current(v) / "labels.tif", mode="r")[
            y : y + h : scale, x : x + w : scale
        ]
        if scale == 1:
            from scipy.ndimage import maximum_filter, minimum_filter

            outline = (labels > 0) & (
                minimum_filter(labels, 3) != maximum_filter(labels, 3)
            )
            rgb[outline] = [255, 248, 138]
        else:
            rgb[labels > 0] = (rgb[labels > 0] // 2) + [98, 89, 22]
    buf = io.BytesIO()
    Image.fromarray(rgb.clip(0, 255).astype("uint8")).save(
        buf, "JPEG", quality=94, subsampling=0
    )
    return dict(
        data=base64.b64encode(buf.getvalue()).decode(),
        rect=[x, y, w, h],
        scale=scale,
        limits=limits,
    )


def api(task, d):
    if task == "status":
        with lock:
            return dict(state, root=str(root), palette=PALETTE)
    if task == "inspect_base":
        from stitched import inspect_base
        from source import labels

        g = inspect_base(d["path"])
        return dict(size=g["size"], pixel=g["pixel"], names=labels([g]))
    if task in [
        "stitched",
        "ome",
        "review",
        "build",
        "open",
        "export",
        "analyze",
        "append",
        "preview",
    ]:
        return start(task, d)
    if task in ["demo", "inspect"]:
        if task == "demo":
            from sample import generate

            path = root / ("Demo-" + uid())
            generate(path)
        else:
            path = Path(d["path"].strip().strip('"')).expanduser().resolve()
        return dict(
            path=str(path), **overview(path, active if d.get("extending") else None)
        )
    if task == "render":
        return render(d)
    if task == "browse":
        cmd = "askopenfilename" if d["file"] else "askdirectory"
        code = f'import tkinter as t; from tkinter import filedialog;w=t.Tk();w.withdraw();w.attributes("-topmost",True);print(filedialog.{cmd}(parent=w))'
        try:
            return dict(
                path=subprocess.check_output([sys.executable, "-X", "utf8", "-c", code])
                .decode("utf8")
                .strip()
            )
        except Exception:
            raise ValueError(
                "Paste the full path instead. Native picker needs Tk and a local desktop."
            )
    raise ValueError("Unknown command.")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def valid(self):
        return self.headers.get("Host") == host and self.path.startswith(prefix)

    def headers_for(self, mime, n):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(n))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        if not self.valid():
            return self.send_error(404)
        if self.path == prefix:
            path = Path(__file__).with_name("gui.html")
        elif (self.path == prefix + "download" and state["story"]) or (
            self.path in [prefix + "cells.csv", prefix + "labels.tif"]
            and active
            and current(active)
        ):
            path = (
                Path(state["story"]["path"])
                if self.path == prefix + "download"
                else current(active) / self.path[len(prefix) :]
            )
            if not path.is_file() or path.is_symlink():
                return self.send_error(404)
            self.send_response(200)
            self.send_header(
                "Content-Disposition", 'attachment; filename="' + path.name + '"'
            )
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            with path.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
            return
        else:
            return self.send_error(404)
        data = path.read_bytes()
        self.headers_for("text/html; charset=utf-8", len(data))
        self.wfile.write(data)

    def do_POST(self):
        if (
            not self.valid()
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            if n < 0 or n > 1000000:
                raise ValueError("Invalid request size.")
            data = json.dumps(
                api(self.path[len(prefix) :], json.loads(self.rfile.read(n))),
                allow_nan=False,
            )
        except Exception as e:
            data = json.dumps({"failure": str(e) or type(e).__name__})
        self.headers_for("application/json", len(data))
        self.wfile.write(data.encode("ascii"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--project")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if args.project:
        reopen(args.project)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host = "127.0.0.1:" + str(server.server_port)
    url = "http://" + host + prefix
    print(url, flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for session in sessions:
            session.shutdown()
        server.server_close()
