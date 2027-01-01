# Local GPU processing

Mosaic Prep defaults to CPU. An NVIDIA GPU can run the PyTorch operations listed below when you launch the source edition in a CUDA-enabled environment. The standalone Windows build and default setup scripts install CPU PyTorch. Keep those installations separate.

## Set up the source edition

From the repository root, create and activate a 64-bit Python 3.12 environment. On Windows in Command Prompt, run

```bat
py -3.12 -m venv .venv-cuda
.venv-cuda\Scripts\activate.bat
```

On Linux, run

```sh
python3.12 -m venv .venv-cuda
. .venv-cuda/bin/activate
```

Use a [PyTorch 2.7.1 wheel](https://pytorch.org/get-started/previous-versions/#v271) compatible with your NVIDIA card and driver. The example below uses CUDA 12.6. For the 11.8 or 12.8 builds, replace `cu126` with `cu118` or `cu128`.

```sh
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu126
python -m pip install -r requirements.txt
python -m pip check
python -c "from accelerate import capabilities; print(capabilities())"
python -m unittest -v test_accelerate
python app.py
```

Look for `'cuda': True` and the GPU name. Choose **CUDA GPU** in the compute device menu before opening or creating a project. Check **Inference device** when running Cellpose. An explicit CUDA request fails if the device cannot initialize. If memory runs short, reduce the number of registration workers or select CPU. Reopen any project with `python app.py --project MyProject --device cpu` to use CPU for this session.

For example, the following commands build a project with paired illumination profiles and then segment nuclei and quantify the channels. Use a new output folder. Change `supplied` to `fit` for BaSiCPy estimation on a sufficiently large set of raw fields.

```sh
python project.py MySource MyProject supplied --device cuda --workers 1
python workflow.py both MyProject --device cuda
```

## What runs where

| Stage | Work on CUDA | Work on CPU |
| --- | --- | --- |
| Raw field assembly | BaSiCPy fitting if requested, ASHLAR pair filtering, FFT registration and subpixel shift estimation | TIFF decoding, thumbnail offsets, final edge checks and ASHLAR position graph |
| Appending or checking cycles | Normalized template matching for raw fields against a stitched reference, prestitched translation estimates and complete QC correlation maps | Region selection, geometric fits, QC peak refinement and ambiguity checks |
| Virtual image reads | Raw tile flat-field and dark-field correction and bilinear translation | Edge blending, stitched image sampling, downsampling and export |
| Segmentation and quantification | Cellpose inference when selected, per-label 64-bit integer intensity sums | Mask reconciliation, morphology, means and CSV generation |

GPU quantification processes one channel and one spatial block at a time. Performance depends on field size, disk throughput, available video memory and transfer overhead. Small jobs may finish faster on CPU. Floating-point differences can affect registration, rounded pixels and segmentation. Inspect the registration overlays and masks before comparing downstream measurements.

## Reproduce the checks

`test_accelerate.py` runs the tensor kernels on CPU and repeats them on CUDA when available. It checks the sign and magnitude of translations, blank fields, native tile correction, ASHLAR registration, stitched reference matching and integer sums exceeding 32 bits. The [registration QC](QC.md) test compares every score in the search window with OpenCV and checks that both paths accept a known shift and reject repeating patterns with distant competing peaks. CUDA tests additionally check a two-cycle assembly and whole-table agreement on a fixed mask. Set `MOSAIC_REQUIRE_CUDA=1` to fail the test run on a machine without a usable GPU.

For real-image checks, create the **Extended** CPU project using the [Exemplar-002 validation procedure](validation/v05/README.md). Keep the base TIFF and the two incoming raw cycles in their original paths. Set `MOSAIC_EXTENDED_PROJECT` to this project's directory. For example, in a Linux shell on a GPU workstation, run

```sh
export MOSAIC_EXTENDED_PROJECT="$PWD/check05/Extended"
export MOSAIC_REQUIRE_CUDA=1
python -m unittest -v test_accelerate
```

On Windows in Command Prompt, use `set MOSAIC_EXTENDED_PROJECT=C:\path\to\Extended` and `set MOSAIC_REQUIRE_CUDA=1` before the same test command.

### Development check on Exemplar-002

The development environment had CPU-only PyTorch. The table reports maximum absolute differences from independent CPU references for zero-based field indices 0, 10, 17 and 27. The first row compares cycles 9 and 10 individually against the stitched reference. The second compares their native DNA channels to each other.

| PyTorch CPU kernel and reference | Comparisons | Shift per axis | Score |
| --- | ---: | ---: | ---: |
| Stitched reference matching vs. archived OpenCV results | 8 | 2.39 × 10⁻⁶ px | 1.20 × 10⁻⁷ NCC |
| Pair registration vs. ASHLAR 1.20 | 4 | 3.82 × 10⁻⁷ px | 2.98 × 10⁻⁴ log error |

These comparisons measure agreement between implementations. They do not establish biological accuracy, CUDA accuracy or a GPU speedup. The hardware tests remain to be run on an NVIDIA workstation.

## Compare a local NVIDIA workstation with CPU

After the [Exemplar CPU benchmark](validation/v07/README.md), use its working directory and the same CUDA-enabled Python installation for both runs. Keep the original inputs, project, CSV, mask and comparison JSON. Run the device tests with `MOSAIC_REQUIRE_CUDA=1` first. The separate hardware benchmark uses two registration workers, a single GPU measurement worker and the original CPU mask.

```sh
python "$APP/validation/v07/cuda_compare.py"
```

It fails if CUDA is unavailable. It saves the hardware description, fresh-process wall times, position differences and marker agreement in `cuda_comparison.json` and `cuda_markers.csv`. It excludes Cellpose inference and extra QC scans. A faster time is meaningful only when the resulting alignment and quantitative differences are acceptable. Check individual markers, tiles, and any low-confidence matches.

Use `--device cpu` to read a saved GPU project on a CPU workstation with app.py, segment.py, workflow.py, story.py, review.py, registration_qc.py or the stitched.py export command.
