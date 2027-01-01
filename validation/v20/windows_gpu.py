"""Run the three dataset checks using an extracted Windows build and its add-on.

Use the bundled Python interpreter, not a system Python. The repository supplies
only the validation scripts and fixtures. No driver, runtime or package install.
"""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path


def main():
    root = Path(sys.executable).resolve().parent.parent
    app = root / "app"
    exe = root / "Start Mosaic Prep.exe"
    if os.name != "nt" or not exe.is_file() or not sys.flags.isolated:
        raise SystemExit(
            "Launch this check with runtime\\python.exe -I from the extracted Windows build."
        )
    src = Path(__file__).resolve().parents[2]
    check = src / "validation/v20/check_cuda.py"
    if not (src / "examples/batch/prepare.py").is_file():
        raise SystemExit(
            "Use the GPU check from the matching source repository together with its examples directory."
        )
    probe = subprocess.run(
        [exe, "--gpu-status"], capture_output=True, check=True, timeout=180
    )
    status = json.loads(probe.stdout.decode("utf8"))
    if not (status["setup"].get("active") and status["torch"]["cuda"]):
        raise SystemExit(
            "The Windows launcher did not enable CUDA. Check GPU setup and restart Prep."
        )
    if "--cpu-smoke" in sys.argv:
        raise SystemExit("This test requires real GPU execution.")
    # Set packaged Java, model paths and thread limits, just as the launcher does.
    runpy.run_path(str(app / "windows/boot.py"), run_name="gpu_validation")
    import gpu_runtime

    gpu_runtime.bootstrap()
    if not gpu_runtime.ACTIVE:
        raise SystemExit("The Windows add-on failed its isolated CUDA self-test.")
    # The validation program imports the source directory for its fixture helper.
    # Resolve application imports from the package first, including in child workers.
    import torch

    import accelerate
    import batch
    import segment

    for mod in (accelerate, batch, segment):
        if not Path(mod.__file__).resolve().is_relative_to(app):
            raise RuntimeError("Validation would use a different application.")
    if not Path(torch.__file__).resolve().is_relative_to(gpu_runtime.ACTIVE):
        raise RuntimeError("Unexpected PyTorch location.")
    if not os.environ.get("PREP_COMMIT"):
        os.environ["PREP_COMMIT"] = f"standalone Windows {batch.VERSION}"
    sys.path.append(str(src))
    test = runpy.run_path(str(check), run_name="windows_cuda_check")
    test["main"]()


if __name__ == "__main__":
    main()
