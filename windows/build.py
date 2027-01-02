"""Build the relocatable x64 package with uv and Zig on Windows or Linux."""

import argparse, hashlib, os, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

src = Path(__file__).resolve().parents[1]
opts = argparse.ArgumentParser(description=__doc__)
opts.add_argument(
    "--prepared", type=Path, help="Use an existing staged runtime and launcher"
)
opts.add_argument("--output", type=Path, default=src / "dist")
args = opts.parse_args()
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
dest = (args.prepared or out / "stage").resolve()
runtime = dest / "runtime"
site = runtime / "Lib" / "site-packages"
models = dest / "models"
exe = dest / "Start Mosaic Prep.exe"
VERSION = "2.2.0-dev"
archive = out / f"Mosaic-Prep-{VERSION}-Windows-x64.zip"


def run(*args):
    subprocess.run(list(map(str, args)), check=True, cwd=src)


if not args.prepared:
    dest.mkdir(parents=True)
    tmp = out / "py"
    run(
        "uv", "python", "install", "3.12.16", "--install-dir", tmp, "--no-bin"
    ) if sys.platform == "win32" else run(
        "uv",
        "python",
        "install",
        "3.12.16-windows-x86_64-none",
        "--install-dir",
        tmp,
        "--no-bin",
    )
    py = next(tmp.glob("cpython-3.12*-windows-x86_64-*/python.exe")).parent
    runtime.mkdir()
    for name in ("Lib", "DLLs", "tcl"):
        shutil.copytree(py / name, runtime / name)
    for name in (
        "python.exe",
        "pythonw.exe",
        "python312.dll",
        "python3.dll",
        "LICENSE.txt",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
    ):
        shutil.copy2(py / name, runtime / name)
    run(
        "uv",
        "pip",
        "install",
        "--python-platform",
        "windows",
        "--python-version",
        "3.12",
        "--target",
        site,
        "--index",
        "https://download.pytorch.org/whl/cpu",
        "--index-strategy",
        "unsafe-best-match",
        "-r",
        "windows/versions.txt",
    )
    run(
        sys.executable,
        "-m",
        "ziglang",
        "cc",
        "-target",
        "x86_64-windows-gnu",
        "-Os",
        "-s",
        "-municode",
        "windows/launcher.c",
        "-o",
        exe,
    )
    models.mkdir()
    for name in ("nucleitorch_0", "cyto3"):
        for attempt in range(3):
            try:
                urllib.request.urlretrieve(
                    "https://www.cellpose.org/models/" + name, models / name
                )
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(5)


def digest(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


for path, expected in [
    (
        models / "cyto3",
        "2dc3087a8abd7da46d1ab0ddd5824639933cc3ff63b382af3fa1939a392db93c",
    ),
    (
        models / "nucleitorch_0",
        "89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303",
    ),
    (
        site / "ashlar/jars/bioformats_package.jar",
        "c6e60665d53a334b66e4d635340151f403dfe57a64704c573dd4c03b873befb9",
    ),
]:
    if digest(path) != expected:
        raise RuntimeError("Unexpected file hash: " + str(path))
for p in [
    exe,
    runtime / "python.exe",
    site / "jdk4py/java-runtime/bin/server/jvm.dll",
    site / "torch/lib/torch_cpu.dll",
]:
    with open(p, "rb") as f:
        if f.read(2) != b"MZ":
            raise RuntimeError("Expected Windows binary: " + str(p))
app = dest / "app"
app.mkdir(exist_ok=True)
if not (src / "README.md").read_text(encoding="utf8").startswith(f"# Mosaic Prep {VERSION}\n"):
    raise ValueError("The bundled README must match the Windows build version.")
for required in ["README.md", "orion-pair.json", "orion_control.py", "results.json"]:
    if not (src / "validation" / "v09" / required).is_file():
        raise FileNotFoundError(required)
for f in [
    *src.glob("*.py"),
    *src.glob("*.html"),
    *src.glob("exemplar-*-sha256.json"),
    *src.glob("*.js"),
    *src.glob("*.css"),
    src / "WORKSPACE.md",
    src / "ROTATION_EXPORTS.md",
    src / "V22.md",
    src / "FOLLOWUP.md",
    src / "SEGMENTATION.md",
    src / "OPTIONAL_MODELS.md",
    src / "UNMICST.md",
    src / "QUALITY.md",
    src / "BATCH.md",
    src / "BATCH_MANAGER.md",
    src / "BATCH_INPUTS.md",
    src / "BATCH_HISTOLOGY.md",
    src / "BATCH_SCHEDULING.md",
    src / "ADAPTIVE.md",
    src / "LOCAL.md",
    src / "LOSS.md",
    src / "QC.md",
    src / "ORION.md",
    src / "GPU.md",
    src / "README.md",
    src / "requirements.txt",
]:
    shutil.copyfile(f, app / f.name)
for name in ["mosaic_data", "windows", "validation"]:
    shutil.copytree(
        src / name,
        app / name,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
shutil.copyfile(src / "windows" / "README.md", dest / "START-HERE.txt")
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as bundle:
    for f in sorted(dest.rglob("*")):
        if not f.is_file() or f.is_symlink():
            continue
        rel = f.relative_to(dest).as_posix()
        if "__pycache__" in rel or f.suffix.lower() in {".lib", ".pyc", ".pdb", ".obj"}:
            continue
        if rel.startswith(
            (
                "runtime/Lib/site-packages/torch/include/",
                "runtime/Lib/site-packages/bin/",
                "runtime/Lib/site-packages/Scripts/",
                "runtime/Lib/site-packages/pip/",
            )
        ):
            continue
        bundle.write(f, "Mosaic Prep/" + rel)
archive.with_suffix(".zip.sha256").write_text(
    digest(archive) + "  " + archive.name + "\n", encoding="ascii"
)
print(archive, archive.stat().st_size)
