"""Start the bundled application independently of the user's Python installation."""

import os
from pathlib import Path
import runpy
import sys

app = Path(__file__).resolve().parents[1]
root = app.parent
sys.path.insert(0, str(app))
java = root / "runtime" / "Lib" / "site-packages" / "jdk4py" / "java-runtime"
os.environ.update(
    JAVA_HOME=str(java),
    JVM_PATH=str(java / "bin" / "server" / "jvm.dll"),
    MPLBACKEND="Agg",
    CELLPOSE_LOCAL_MODELS_PATH=str(root / "models"),
    OMP_NUM_THREADS="1",
    MKL_NUM_THREADS="1",
    OPENBLAS_NUM_THREADS="1",
)
os.environ["PATH"] = os.pathsep.join(
    [str(java / "bin"), str(java / "bin" / "server"), os.environ.get("PATH", "")]
)
handles = [
    os.add_dll_directory(str(d)) for d in [java / "bin", java / "bin" / "server"]
]
if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        import tkinter, torch, stitch, basicpy, app as prep, cellpose, quant, review
        from cellpose import models

        for model in ["nuclei", "cyto3"]:
            assert Path(models.model_path(model)).parent == root / "models"
        print("Mosaic Prep 0.5.0 · runtime imports OK")
    else:
        runpy.run_path(str(app / "app.py"), run_name="__main__")
