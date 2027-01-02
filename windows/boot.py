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
    import gpu_runtime
    gpu_runtime.bootstrap(any(a == "--device=cpu" or a=="--device" and
                             sys.argv[i+1:i+2]==["cpu"] for i,a in enumerate(sys.argv)))
    if sys.argv[1:] == ["--gpu-status"]:
        import json, accelerate
        print(json.dumps(dict(setup=gpu_runtime.status(), torch=accelerate.capabilities())))
    elif sys.argv[1:] == ["--check"]:
        import tkinter, torch, stitch, basicpy, app as prep, cellpose, quant, review
        import orion, registration_qc, accelerate
        import adaptive, batch, local_registration, tissue_loss
        import general_qc, seams, multiscale
        import background, image_qc, classical, comparison, optional_models
        import paired, multimodal, modality_io, revisit
        import desk, importdesk, pairview
        import batch_inputs, batch_manager, batch_histology
        import batch_resources, batch_revision, batch_decisions
        from cellpose import models

        for asset in (
            "gui.html",
            "desk.js", "desk.css", "qcdesk.js", "qcdesk.css",
            "importdesk.js", "importdesk.css", "pairview.js", "pairview.css",
            "mosaic_data/src/400Regular.woff", "mosaic_data/src/700Bold.woff",
            "WORKSPACE.md", "V22.md",
            "qc.js",
            "qc.css",
            "batch.js", "batch.css", "resources.js", "resources.css", "gpu.js", "gpu.css",
            "quality.js",
            "comparison.js",
            "followup.js",
            "followup.css",
            "FOLLOWUP.md",
            "SEGMENTATION.md",
            "OPTIONAL_MODELS.md",
            "UNMICST.md",
            "ADAPTIVE.md",
            "BATCH.md",
            "LOCAL.md",
            "LOSS.md",
        ):
            assert (app / asset).stat().st_size > 0, asset

        for model in ["nuclei", "cyto3"]:
            assert Path(models.model_path(model)).parent == root / "models"
        print("Mosaic Prep 2.2.0-dev · runtime imports OK")
    else:
        runpy.run_path(str(app / "app.py"), run_name="__main__")
