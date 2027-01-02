# GPU processing

## Windows standalone 2.2.0

[Windows x64 2.2.0](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip.sha256) · [Previous v2.1.0](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.1.0)

Extract the whole Windows package. Launch **Start Mosaic Prep.exe** and open **GPU setup** in the toolbar. CPU mode works offline. The app checks the first visible NVIDIA device using the system driver. You can use CPU indefinitely. No image files are sent to the download service.

1. If a compatible driver and card are found, choose **Download CUDA runtime**. Allow 12 GB free on the user profile volume. The optional Windows PyTorch 2.7.1 download is 2.72 GB for CUDA 12.6, or 3.27 GB for CUDA 12.8 on Blackwell. The conservative selection rule requires a driver exposing at least that CUDA API version. Actual kernel support is checked separately. There is no fixed VRAM threshold.
2. Prep verifies the pinned SHA-256 and file size, extracts into temporary storage and tests multiplication, FFT and convolution in an isolated process. Wait for confirmation and close the app and console. Restart to use the verified add-on. The original bundled CPU runtime is unchanged.
3. Check the device menu and **Cell analysis → Inference device**. With a working add-on the initial selection is **CUDA GPU**. CPU remains selectable. One GPU slide can run at a time. The launcher checks CUDA again on startup and uses CPU if detection or initialization fails. A runtime error after work starts is reported. Prep does not silently change numerical methods during a stage. Use a new CPU revision to retry failed work.
4. From the extracted folder run `"Start Mosaic Prep.exe" --gpu-status` to show the detected card, selected runtime, path and test status. To bypass the add-on run `"Start Mosaic Prep.exe" --device cpu`. If an add-on is damaged, close Prep and move its version folder shown under GPU setup out of the cache before downloading again. The cache is per user under `%LOCALAPPDATA%\MosaicPrep\runtimes`.

The [runtime verification workflow](.github/workflows/gpu-runtime.yml) downloads and imports both real Windows builds and exercises CPU fallback. Testing the kernels requires NVIDIA hardware. The older 1.0 and 0.9 results are retained for comparison.

## Windows GPU validation and Colab benchmarks

### 2.2.0 · Paired Colab T4 comparison

On the same T4 host, the ten-cycle workflow through compact TIFF took **303.760 s** in 2.2.0 and **322.861 s** in 2.1.0. Native export alone took 105.923 s versus 112.895 s. Measurement was 3.148 s slower. One run per version, 2.1.0 first. Caching may benefit the second run. Setup, verification, QC, seam testing and multiscale exports are separate.

All 40 native planes and 43,083 nuclear labels matched. Each run reproduced all 1,723,320 means exactly. Both multiscale formats passed all five levels across 40 channels. Two separate tile groups and flagged regions still need inspection. The proposed move on cycle 2 worsened alignment and was rejected. Windows automation used a CPU. The physical RTX 3060 run below used 2.1.0.

[Explore General QC](https://jrlin1001.github.io/mosaic-prep/benchmark-22.html) · [Compare timings](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#v22) · [Repeat in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.2.0/notebooks/Mosaic_Prep_2.2.0_Exemplar002.ipynb) · [Download T4 data](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_2.2.0_GPU_Results.zip)

### 2.1.0 · Full Exemplar-002 on Windows and Colab

The [Windows 11 standalone validation](validation/v21/windows-rtx3060/) passed with PyTorch 2.7.1 and CUDA 12.6. The RTX 3060 workstation took 144.206 s through quantification and 194.043 s with export. The Colab T4 took 220.792 s and 340.085 s respectively. These are single runs on different hosts, including CPU and disk work.

Cellpose found 43,078 nuclei on Windows and 43,083 on the T4. The masks had a foreground Dice of 0.999578. All 1,723,120 Windows means matched independent readback exactly. [Compare stages and QC](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#v21-windows) · [Try these settings](https://jrlin1001.github.io/mosaic-prep/#windows-test)

### Earlier 2.0 RC1 · Windows GPU and queue checks

The [Windows validation report](https://github.com/jrlin1001/mosaic-prep/blob/v2.0.0/validation/v20/windows-rtx3060/report.json) records the **GeForce RTX 3060** run on 2.0.0-rc.1 with PyTorch 2.7.1 and CUDA 12.6. Cellpose detected 179 nuclei on a 512 × 512 crop. The checks covered four field pairs from Exemplar-002 cycles 9 and 10 and all 74 synthetic inputs. Batch24 reproduced 79,936 means exactly. [Interpret the results](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#windows)

### Earlier 2.0 beta · Exemplar-002, Batch24 and Quick50 on a Tesla T4

On a two-vCPU Colab host the 2.0 beta processed the three timed stages of Exemplar-002 in **103.58 s on a T4 and 1,139.54 s on CPU**. Cellpose accounted for most of the difference. Batch24 took 52.64 s and 54.26 s, respectively. Quick50 took 8.91 s and 8.54 s. These measurements describe Linux and the tested beta revision. The [Windows RTX 3060 check](validation/v20/windows-rtx3060/) confirmed CUDA execution in the standalone RC1 package. It used a smaller Exemplar-002 input and included validation overhead.

[View timings and agreement](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html) · [Reproduce in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.0.0/notebooks/Mosaic_Prep_v2_Benchmark.ipynb) · [Download measurements and scripts](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.1.0/Mosaic_Prep_v2_Colab_Benchmark.zip) · [Methods and records](validation/v20/colab-t4/)

## Earlier Windows versions and source installation

The older v1.9 ZIP uses CPU. The source edition uses the installed PyTorch environment. On Windows with 64-bit Python 3.12 and an appropriate NVIDIA driver, the source launcher **Start Mosaic Prep CUDA.cmd** installs PyTorch 2.7.1 with CUDA 12.6 in a separate .venv-cuda and checks GPU availability before starting. Allow several GB for installation. Choose CUDA explicitly in Prep.

## Full-slide benchmark in 1.0

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_v1_Exemplar_002.ipynb) · [Notebook source](notebooks/Mosaic_Prep_v1_Exemplar_002.ipynb) · [Exemplar-002 measurements and methods](validation/v10/)

On one Google Colab machine, registration, Cellpose and quantification together took **1,100.13 s on the CPU and 103.84 s on the T4** (10.59×). Both devices registered all 270 fields directly. The largest coordinate difference was 0.00000455 pixel per axis. Using the same CPU mask, the mean absolute difference across 1,727,000 nuclear intensities was 0.000438 intensity units. With identical CUDA-rendered pixels and masks, NumPy reproduced all 1,727,000 GPU means exactly. These are single-run measurements. See the [methods and repeated reader controls](validation/v10/) for scope and limitations.

For the full test, start a fresh Colab GPU runtime and select **Runtime → Run all**. This notebook verifies all 31 public inputs (about 3.6 GiB), builds a common cycle 1 reference and appends cycles 2–10 on each device. It runs Cellpose on the entire reference twice and quantifies the 40 channels directly from each virtual assembly. Allow time for the CPU run. The last cell exports a ZIP with stage timings, per-field and per-channel comparisons, model and mask metadata and test logs. Save it before disconnecting.

For consistent cell IDs across devices, use the additional shared-mask comparison. The two independent Cellpose runs can split or merge nuclei differently. Inspect mask overlaps before attributing a difference in intensity to image processing.

## Tesla T4 benchmark

### Earlier 0.9 runs

On 1 January 2027, Mosaic Prep 0.9.0 passed **9 CUDA tests, 7 CPU tests and 2 device-selection checks** in Google Colab. Each workload ran four times per device, alternating which device ran first. Speedup is the ratio of median wall times on the same host (Intel Xeon 2.00 GHz, 2 vCPUs, NVIDIA Tesla T4, PyTorch 2.7.1, CUDA 12.6).

| Workload | CPU median | T4 median | Speedup |
| --- | ---: | ---: | ---: |
| Exemplar-002 registration, 60 fields | 8.2446 s | 1.6534 s | **4.99×** |
| Synthetic slide, two appended cycles through export | 9.4800 s | 7.1365 s | **1.33×** |

**Exemplar-002.** After a warmup on each device, both paths matched all 30 fields from each of cycles 9 and 10 directly to the stitched cycle 1 DNA reference in every run. Coordinates differed by at most 1.94 × 10⁻⁶ pixel per axis. This measures CPU–GPU agreement on one sample. Only registration was timed.

**Synthetic slide.** Each run reused a fixed mask and included registration, quantification, QC, story generation and OME-TIFF export. All 33,360 means on each device matched independent calculations from its exported pixels. For the 22,240 new means, the largest CPU–GPU difference was 0.0494 intensity units. Both devices assigned the same cycle 3 QC labels to all 2,780 nuclei. The timings exclude Cellpose inference and BaSiCPy fitting.

[Read the illustrated report](https://jrlin1001.github.io/mosaic-prep/gpu-benchmark.html) · [Review the timings and checks](validation/v09/colab-t4/README.md) · [View the benchmark notebook](notebooks/Mosaic_Prep_T4_rerun.ipynb)

To [repeat the four paired runs in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_T4_rerun.ipynb), select a GPU in a fresh runtime and choose **Runtime → Run all**. Save the results ZIP before disconnecting.

## Run in Google Colab

For a **quick hardware check**, the earlier 0.9 notebook below processes the synthetic slide once per device.

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_Colab_GPU.ipynb) · [Read the notebook](notebooks/Mosaic_Prep_Colab_GPU.ipynb) · [View the synthetic slide](https://jrlin1001.github.io/mosaic-prep/#append-demo)

1. Sign in to Colab and select an NVIDIA GPU under **Runtime → Change runtime type**. Availability varies. The first cell displays the GPU, total device memory and driver. If the GPU cannot run CUDA, the notebook stops.
2. To include the ninth CUDA test, enable `INCLUDE_EXEMPLAR` in the first cell. This adds about 1.1 GB of public Exemplar-002 inputs. Leave it off for the eight standalone CUDA tests and the three-cycle demo.
3. Choose **Runtime → Run all**. Colab downloads a pinned [Mosaic Prep revision](https://github.com/jrlin1001/mosaic-prep/commit/e0edeb79d4a28d1c04f601bd9ddd2b55ba7e3469), builds an isolated Python 3.12 environment and runs the checks. Only simulated and public data are used. No Drive mount or local image upload is needed.
4. Save `Mosaic_Prep_GPU_results.zip` before disconnecting. If the automatic download is blocked, open the file browser in Colab and use the path printed by the last cell.

Read `summary.json` first. Check the GPU name, `exemplar_requested` and `selected_checks_passed`. The logs show individual tests. The CPU and CUDA reports record the processing device, time, registration errors, measurements and QC calls. Inspect `marker-differences.csv` and the number of QC disagreements even on a passing run. Each device is checked against the synthetic ground truth. Interpolation can produce small differences between devices.

The ninth CUDA test uses the cycle 1 DNA reference and raw cycles 9 and 10 of Exemplar-002 to compare registration with OpenCV and ASHLAR. It omits unrelated cycles and markers. The notebook uses a provided mask and skips Cellpose inference and BaSiCPy fitting. Single-run timings include I/O and export, so use them as a diagnostic. For a separate workstation comparison, see the [benchmark procedure](#compare-a-local-nvidia-workstation-with-cpu).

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
python -m unittest -v test_accelerate test_registration_v10 test_io_v10 test_segment_v10 test_quant_v10
python app.py
```

Look for `'cuda': True` and the GPU name. Choose **CUDA GPU** in the compute device menu before opening or creating a project. Check **Inference device** when running Cellpose. An explicit CUDA request fails if the device cannot initialize. If memory runs short, close other GPU workloads, reduce **Measurement I/O workers** or select CPU. Reopen any project with `python app.py --project MyProject --device cpu` to use CPU for this session.

For example, the following commands build a project with paired illumination profiles and then segment nuclei and quantify the channels. Use a new output folder. Change `supplied` to `fit` for BaSiCPy estimation on a sufficiently large set of raw fields.

```sh
python project.py MySource MyProject supplied --device cuda --workers 1
python workflow.py both MyProject --device cuda
```

## What runs where

| Stage | Work on CUDA | Work on CPU |
| --- | --- | --- |
| Raw field assembly | BaSiCPy fitting if requested, ASHLAR pair filtering, FFT registration and subpixel shift estimation | TIFF decoding, thumbnail offsets, final edge checks and ASHLAR position graph |
| Appending or checking cycles | Batched normalized template matching for incoming raw fields against a stitched reference, prestitched translation estimates and complete QC correlation maps | Region selection, geometric fits, QC peak refinement and ambiguity checks |
| Virtual image reads | Raw tile flat-field and dark-field correction and bilinear translation | Edge blending, stitched image sampling, downsampling and export |
| Segmentation and quantification | Cellpose inference when selected, per-label 64-bit integer intensity sums | Mask reconciliation, morphology, means and CSV generation |

In 1.0, the device selector sets registration, virtual rendering and intensity measurement. **Cell analysis → Inference device** can override Cellpose independently. To confirm how a run executed, check the following files.

| Record | What to inspect |
| --- | --- |
| Project `project.json` | Each appended raw cycle records `device`, `io_workers`, `batch_sizes` and estimated fields under `alignment`. The CUDA matcher groups up to four fields by default and limits batches based on free memory and field size. ASHLAR still solves the raw-to-raw position graph. |
| `segmentation.json` | `model_device`, `cuda_forward_batches` and `max_forward_batch` record observed model execution. Cellpose batches up to 32 image patches. On a CUDA memory error it halves the batch and retries the uncommitted window, stopping if a single patch fails. |
| `measurements.json` | `reduction` records backend, device, I/O workers and batch counts. The GPU reuses the same label indices for up to four markers per operation in 2,048 × 2,048 blocks. It accumulates 64-bit integer sums before computing means on CPU. |

Readers open independent image handles. Prefetch queues bound the number of pending blocks, and consumers preserve output order for masks, channel lists and TIFF pages. Set one worker to disable parallel reads for a given operation. Setting **Measurement I/O workers** changes the number of readers, independently of GPU batch size.

Performance depends on field size, disk throughput, available video memory and transfer overhead. Small jobs may finish faster on CPU. Floating-point differences can affect registration, rounded pixels and segmentation. Inspect the registration overlays and masks before comparing downstream measurements.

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

These earlier CPU-only comparisons measure agreement between implementations. The [Tesla T4 benchmark](#tesla-t4-benchmark) separately measures CUDA agreement and performance in Colab.

## Compare a local NVIDIA workstation with CPU

After the [Exemplar CPU benchmark](validation/v07/README.md), use its working directory and the same CUDA-enabled Python installation for both runs. Keep the original inputs, project, CSV, mask and comparison JSON. Run the device tests with `MOSAIC_REQUIRE_CUDA=1` first. The separate hardware benchmark uses two registration workers, a single GPU measurement worker and the original CPU mask.

```sh
python "$APP/validation/v07/cuda_compare.py"
```

It fails if CUDA is unavailable. It saves the hardware description, fresh-process wall times, position differences and marker agreement in `cuda_comparison.json` and `cuda_markers.csv`. It excludes Cellpose inference and extra QC scans. A faster time is meaningful only when the resulting alignment and quantitative differences are acceptable. Check individual markers, tiles, and any low-confidence matches.

Use `--device cpu` to read a saved GPU project on a CPU workstation with app.py, segment.py, workflow.py, story.py, review.py, registration_qc.py or the stitched.py export command.
