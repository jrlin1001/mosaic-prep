"""Optional Windows acceleration. Import only the standard library before torch."""

import ctypes
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

# Official cp312/win_amd64 wheels. No installer, arbitrary URL or pip resolver.
WHEELS = {
    "cu126": (
        2716918001,
        "7d897b5ff67e778de4a2a05d4528377003105e29854fd73ecbe965287533f08b",
    ),
    "cu128": (
        3273024349,
        "2bb8c05d48ba815b316879a18195d53a6472a03e297d971e916753f8e1053d30",
    ),
}
APP = Path(__file__).resolve().parent
BUNDLED = sys.platform == "win32" and (APP.parent / "Start Mosaic Prep.exe").is_file()
CACHE = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "MosaicPrep" / "runtimes"
ACTIVE = None
_session = {}
_lock = threading.Lock()
_progress = {"state": "idle", "done": 0, "message": ""}
_cancel = threading.Event()


def select_build(major, driver):
    # Use a conservative driver API floor, even where CUDA minor compatibility
    # could permit an older driver. PyTorch 2.7 Blackwell kernels need cu128.
    if major < 5 or major > 12:
        return None, "This GPU generation is outside the bundled PyTorch targets."
    build = "cu128" if major >= 10 else "cu126"
    if driver < (12080 if build == "cu128" else 12060):
        return None, "Update your NVIDIA driver for CUDA " + (
            "12.8." if build == "cu128" else "12.6."
        )
    return build, ""


def detect():
    """Use the system CUDA driver, independent of the CPU-only bundled torch."""
    try:
        driver = ctypes.WinDLL("nvcuda.dll", winmode=0x800)  # System32 only

        def call(fn, *args):
            rc = getattr(driver, fn)(*args)
            if rc:
                raise OSError(f"{fn} returned {rc}")

        def number(fn, *args):
            result = ctypes.c_int()
            call(fn, ctypes.byref(result), *args)
            return result.value

        call("cuInit", 0)
        version = number("cuDriverGetVersion")
        if not number("cuDeviceGetCount"):
            raise OSError("No visible CUDA device.")
        dev = number("cuDeviceGet", 0)
        major = number("cuDeviceGetAttribute", 75, dev)
        minor = number("cuDeviceGetAttribute", 76, dev)
        buf = ctypes.create_string_buffer(256)
        call("cuDeviceGetName", buf, len(buf), dev)
        total = ctypes.c_size_t()
        call("cuDeviceTotalMem_v2", ctypes.byref(total), dev)
        build, reason = select_build(major, version)
        return dict(
            name=buf.value.decode("utf8", "replace"),
            capability=f"{major}.{minor}",
            memory_mb=total.value >> 20,
            driver_api=version,
            build=build,
            reason=reason,
        )
    except (OSError, AttributeError, ValueError):
        return dict(
            build=None,
            reason="No usable NVIDIA driver or GPU detected. CPU processing is available.",
        )


def location(build):
    return CACHE / ("torch-2.7.1-" + build + "-cp312-" + WHEELS[build][1][:12])


def ready(path, build):
    try:
        return (path / "verified").read_text("ascii") == WHEELS[build][1] and all(
            (path / s).is_file()
            for s in [
                "torch/__init__.py",
                "torch/lib/torch_cuda.dll",
                "torch/lib/torch_cpu.dll",
            ]
        )
    except (OSError, ValueError):
        return False


def _probe(path, build, require_gpu=True):
    # Test DLL loading in a disposable process. Never mix torch distributions
    # in a process or activate a failed update.
    script = """
import sys, pathlib
base=pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0,str(base))
import torch
assert pathlib.Path(torch.__file__).resolve().is_relative_to(base)
assert torch.__version__=='2.7.1+'+sys.argv[2] and torch.version.cuda
if sys.argv[3]=='1':
    assert torch.cuda.is_available()
    a=torch.ones((32,32),device='cuda')
    assert (a@a)[0,0].item()==32 and torch.fft.rfft2(a)[0,0].real.item()==1024
    import torch.nn.functional as F
    assert F.conv2d(a[None,None],a[None,None]).item()==1024
    torch.cuda.synchronize()
print(torch.__version__)
"""
    p = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            script,
            str(path),
            build,
            "1" if require_gpu else "0",
        ],
        capture_output=True,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if p.returncode:
        raise RuntimeError(
            "CUDA self-test failed. Check the NVIDIA driver and restart, or select CPU."
        )


def bootstrap(force_cpu=False):
    """Called once by the packaged launcher before importing scientific modules."""
    global ACTIVE, _session
    if not BUNDLED:
        return
    _session = info = detect()
    build = info["build"]
    if build:
        info["bytes"] = WHEELS[build][0]
        dest = location(build)
        if force_cpu:
            info["reason"] = "CPU was selected at launch."
        elif ready(dest, build):
            try:
                _probe(dest, build)
                ACTIVE = dest
                sys.path.insert(0, str(dest))
                info["reason"] = ""
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                info["reason"] = "CPU fallback. " + str(e)
        elif dest.exists():
            info["reason"] = (
                "Incomplete GPU add-on. CPU is active. Remove the incomplete runtime and retry."
            )
        else:
            info["reason"] = (
                "CPU is ready. Download the optional GPU runtime to accelerate processing."
            )
    info["active"] = ACTIVE is not None
    info["forced_cpu"] = force_cpu
    if not info["active"]:
        print(info["reason"], file=sys.stderr, flush=True)


def worker_setup():
    # Called inside the isolated batch interpreter before import batch.
    if ACTIVE:
        return "sys.path.insert(0," + repr(str(ACTIVE)) + ")\n"
    return ""


def status():
    build = _session.get("build")
    dest = location(build) if build else None
    with _lock:
        return dict(
            _session,
            bundled=BUNDLED,
            installed=bool(dest and ready(dest, build)),
            target=str(dest) if dest else "",
            progress=_progress.copy(),
        )


def _update(state, done, message):
    with _lock:
        _progress.update(state=state, done=done, message=message)


def _check():
    if _cancel.is_set():
        raise InterruptedError("Download cancelled. CPU remains available.")


def _download(build, archive):
    size, digest = WHEELS[build]
    url = f"https://download-r2.pytorch.org/whl/{build}/torch-2.7.1%2B{build}-cp312-cp312-win_amd64.whl"
    h = hashlib.sha256()
    n = 0
    with urllib.request.urlopen(url, timeout=60) as response, archive.open("xb") as out:
        if not response.geturl().startswith("https://"):
            raise ValueError("Expected a secure download.")
        while chunk := response.read(2**20):
            _check()
            n += len(chunk)
            if n > size:
                raise ValueError("Unexpected runtime download size.")
            h.update(chunk)
            out.write(chunk)
            _update("downloading", n, "Downloading and checking the PyTorch runtime…")
    if n != size or h.hexdigest() != digest:
        raise ValueError(
            "Runtime checksum or size mismatch. The download was discarded."
        )


def _extract(archive, temp):
    with zipfile.ZipFile(archive) as z:
        entries = []
        for item in z.infolist():
            name = PurePosixPath(item.filename)
            if (
                name.is_absolute()
                or ".." in name.parts
                or "\\" in item.filename
                or ":" in item.filename
            ):
                raise ValueError("Invalid runtime member.")
            if name.parts[0] in ("torch", "torchgen", "functorch") or name.parts[
                0
            ].endswith(".dist-info"):
                if name.parts[:2] != ("torch", "include") and name.suffix not in (
                    ".lib",
                    ".pdb",
                ):
                    entries.append(item)
        if shutil.disk_usage(temp).free < sum(i.file_size for i in entries) + (
            512 << 20
        ):
            raise OSError("Insufficient space to extract the CUDA runtime.")
        for item in entries:
            _check()
            z.extract(item, temp)


def install(build, require_gpu=True):
    """Install one pinned wheel atomically. Only the CI check omits kernel execution."""
    dest = location(build)
    if ready(dest, build):
        _probe(dest, build, require_gpu)
        return dest
    CACHE.mkdir(parents=True, exist_ok=True)
    size = WHEELS[build][0]
    if shutil.disk_usage(CACHE).free < size * 2 + (512 << 20):
        raise OSError("Insufficient space. Allow about 12 GB free for setup.")
    with tempfile.TemporaryDirectory(dir=CACHE, prefix="install-") as folder:
        archive = Path(folder) / "runtime.whl"
        _download(build, archive)
        _check()
        _update("extracting", size, "Download verified. Unpacking locally…")
        temp = Path(folder) / "bundle"
        temp.mkdir()
        _extract(archive, temp)
        _check()
        _update("testing", size, "Testing the optional runtime in an isolated process…")
        _probe(temp, build, require_gpu)
        _check()
        (temp / "verified").write_text(WHEELS[build][1], "ascii")
        if not ready(temp, build):
            raise ValueError("Incomplete runtime.")
        temp.rename(dest)
    return dest


def request(task, d):
    if task == "gpuStatus":
        return status()
    if task == "gpuCancel":
        _cancel.set()
        return status()
    build = _session.get("build")
    if not BUNDLED or not build or task != "gpuInstall" or not d.get("consent") is True:
        raise ValueError(
            "A compatible NVIDIA GPU and explicit download consent are required."
        )
    if location(build).exists():
        raise ValueError(
            "GPU runtime already present. Restart Prep or check the runtime folder."
        )

    def worker():
        try:
            install(build)
            _update(
                "ready",
                WHEELS[build][0],
                "GPU runtime verified. Close Prep and start it again to use CUDA.",
            )
        except Exception as exc:
            _update("error", 0, str(exc) + " CPU remains available.")

    with _lock:
        if _progress["state"] not in ("idle", "error"):
            raise ValueError("Runtime setup is already in progress or complete.")
        _cancel.clear()
        _progress.update(state="downloading", done=0, message="Connecting to PyTorch…")
    threading.Thread(target=worker, daemon=False, name="gpu-setup").start()
    return status()
