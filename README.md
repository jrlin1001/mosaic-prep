# Mosaic Prep 2.2.0

Process multiplexed tissue images locally, from raw fields or a prestitched slide to a registered image, cell table, Mosaic story and a Mosaic Data review. A virtual assembly reads just the requested regions. The full stitched OME-TIFF is optional.

[Windows x64 download](#windows-x64-standalone) · [Interactive tutorial](https://jrlin1001.github.io/mosaic-prep/) · [Build and test logs](https://github.com/jrlin1001/mosaic-prep/actions/workflows/windows.yml) · [Mosaic suite](https://jrlin1001.github.io/mosaic/)

## New in 2.2.0

Open **Review → General QC** to inspect registration, raw tile seams, channel quality and cell measurements together. Confident geometric seam corrections go into a separate project. **Share → Export image** now offers faster full-resolution OME-TIFF, pyramidal OME-TIFF and multiscale OME-Zarr. See the [guide and validation results](V22.md).

[Watch the two-minute tour](https://jrlin1001.github.io/mosaic-prep/#demo) · [Read General QC](https://jrlin1001.github.io/mosaic-prep/#general-qc) · [Verify a seam](https://jrlin1001.github.io/mosaic-prep/#seams) · [Choose an export format](https://jrlin1001.github.io/mosaic-prep/#multiscale) · [Browse the T4 data](validation/v22/)

## Also included from 2.1.0

Use **Check only** to inspect cycle rotation or **Correct when confident** to apply a consistent estimate. Choose lossless compression separately for full-resolution OME-TIFFs and masks. [Rotation tutorial](https://jrlin1001.github.io/mosaic-prep/#rotation) · [Export and mask settings](https://jrlin1001.github.io/mosaic-prep/#compression) · [Command line and batch options](ROTATION_EXPORTS.md)

The Windows standalone on an RTX 3060 finished all ten cycles of Exemplar-002 in **3 min 14 s** including compact export. The Colab T4 took **5 min 40 s**. All 40 decoded image planes matched. Prep corrected cycles 3–10 and saved a 1.93 MB nuclear mask on each system. Inspect the two separate reference tile groups before spatial analysis.

[RTX 3060 results](validation/v21/windows-rtx3060/) · [T4 results](validation/v21/) · [Repeat in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.1.0/notebooks/Mosaic_Prep_2.1.0_Exemplar002.ipynb) · [T4 measurements, labels and logs](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.1.0/Mosaic_Prep_2.1.0_GPU_Results.zip) · [Compare systems](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#v21-windows)

## Windows GPU support and Batch Manager updates

[Windows x64 2.2.0](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip.sha256) · [Previous v2.1.0](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.1.0)

Start offline on CPU. Open **GPU setup** to detect NVIDIA hardware and optionally install a verified per-user CUDA runtime. Restart after installation. [Setup, fallback and diagnostics](GPU.md)

Use **Revise** to repeat selected stages for one slide, a filtered set, failed slides or QC warnings. Inspect progress, system usage, estimated time and storage. Review slides and H&E fits and export linked paired stories after approval. [Batch guide](BATCH_MANAGER.md)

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

## Batch Manager in v1.9

Discover slides in a folder or import a sample sheet. Test one representative slide, save the settings as a template and run the cohort with automatic CPU and memory scheduling. Review IF and H&E thumbnails, inspect flagged slides and export a cohort QC table or offline HTML report.

[Batch tutorial](https://jrlin1001.github.io/mosaic-prep/#batch) · [Setup and recovery](BATCH_MANAGER.md) · [Excel and CSV](BATCH_INPUTS.md) · [Scheduling](BATCH_SCHEDULING.md) · [Dataset checks](validation/batch_datasets/)

| Synthetic example | First run | What to check |
| --- | --- | --- |
| [Batch24 · 46.5 MB](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_v1.9_Batch24.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_v1.9_Batch24.zip.sha256) | `Batch24/Inputs/pilot4.json` | Four fields with paired H&E, including one control and three deliberate imaging defects |
| [Quick50 · 4.4 MB](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_v1.9_Quick50.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_v1.9_Quick50.zip.sha256) | `Mosaic_Quick50/batch.json` | 50 small images with alternating DNA channel positions and five clipped CD45 fields |

Extract the ZIP, select **Batch → JSON manifest** and load the listed file. Keep **Use slide settings from JSON**, choose an empty output folder outside the example and select **Check inputs → Start batch**. For all 24 fields, load `Batch24/Inputs/batch.json` with a fresh output folder. Inspect each automatic H&E fit before approving any transfer.

## Slide workspace

Check inputs before import, lock marker colors and contrast, compare IF with registered histology and review flagged fields without leaving the slide. [Workspace guide](WORKSPACE.md) · [Interactive walkthrough](https://jrlin1001.github.io/mosaic-prep/#workspace) · [Browser validation](validation/v18/README.md)

[Try the interactive DNA registration example](https://jrlin1001.github.io/mosaic-prep/#qc) · [Check a prestitched Orion slide](https://jrlin1001.github.io/mosaic-prep/#orion)

## Adaptive cycling and histology registration

Version 1.6 brought the adaptive cycling and paired histology workflows together. [Get the standalone Windows app](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip) or [download the two-cycle Orion-style example with H&E](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_Orion_Demo.zip).

- **Revisit** a pinned region or a field flagged in cycle QC. Detect a new acquisition, match it to a marker in any earlier cycle and retain the original canvas. Carry verified annotation and gate columns into a new Mosaic Data review.
- **Pair H&E / IHC** with an IF marker. Check an automatic or landmark-based fit, inspect native crops, then open a linked comparison in Mosaic Viewer. Transfer regions between sections or map cell coordinates and labels on the same section.

[Try both workflows](FOLLOWUP.md) · [Exemplar-002 cycles 8–10](validation/v15/) · [Orion and H&E recovery test](validation/v16/)

## Segmentation comparison in 1.2

Use **Pin crop** to compare two to four segmentation settings on up to six tissue regions. Preview Cellpose, CPU watershed and optional nuclear expansion before committing to a full slide. The [segmentation guide](SEGMENTATION.md) covers masks and measurement compartments. [Local integrations](OPTIONAL_MODELS.md) support custom Cellpose weights and adapters for Mesmer and UnMICST Solo with S3Segmenter. External weights and runtimes are separate. [Measurements on two datasets](validation/v12/)

## Corrections and QC in 1.1

**Background** creates a separate virtual revision with exposure-scaled blank or autofluorescence subtraction. **Image QC** checks native crops for focus, saturation, banding and uneven signal. The 1.0.1 handoff carries per-cycle flags and missing values into the editable Mosaic Data copy. [Walkthrough](https://jrlin1001.github.io/mosaic-prep/#image-qc) · [Parameters and batch fields](QUALITY.md) · [Exemplar-002 and synthetic checks](validation/v11/)

## Try a stitched slide and two new cycles

[Download the synthetic example (25.5 MiB)](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_Append_Demo.zip) · [Explore all three cycles](https://jrlin1001.github.io/mosaic-prep/#append-demo) · [Test guide and ground truth](validation/append_demo/)

Extract the ZIP and open **Batch → JSON manifest**. Choose `AppendDemo/batch.json` and an empty output folder outside the example. Click **Start batch**. Prep uses the original slide, mask and cell table, appends 40 raw fields, and exports a 12-channel OME-TIFF and a portable story. No original cycle 1 tiles or model download are needed.

In cycle 3 a square of simulated signal loss covers 103 nuclei completely. Compare DNA_1 and DNA_3 in **Registration QC** to see which cells need review. The [automated regression](https://github.com/jrlin1001/mosaic-prep/actions/workflows/append-demo.yml) also checks tile positions, all 33,360 cell means and recovery after a pause. Run it from source with `python -m unittest -v test_append_demo`.

## GPU processing in the 1.0 source edition

Choose **CUDA GPU** in a CUDA-enabled source installation to register batches of incoming fields against a stitched slide and measure groups of markers. **Cell analysis** inherits the selected device and allows an independent Cellpose device. Prep reads image blocks in parallel with bounded queues and preserves acquisition order. Cellpose adjusts the GPU patch batch to available memory. The full Exemplar-002 comparison uses all 40 channels and runs Cellpose on the full reference image.

On one Google Colab machine, registration, Cellpose and quantification together took **1,100.13 s on the CPU and 103.84 s on the T4** (10.59×). Cellpose identified 43,175 nuclei on CPU and 43,083 on the T4. Foreground Dice was 0.9937 and instance F1 was 0.9935. The times cover one full-slide run per device on public Exemplar-002. All 40 tests in the Colab suite passed.

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_v1_Exemplar_002.ipynb) · [Full-slide results and controls](validation/v10/) · [CUDA setup](GPU.md#set-up-the-source-edition)

Existing 0.9, 1.0 and 1.1 project files remain readable. Resume a paused queue with its original application or start a fresh output folder with this version.

## Earlier 0.9 CPU and GPU results in Google Colab

All nine CUDA tests passed on a Tesla T4. Across four paired runs on the same Colab host, median registration time for 60 Exemplar-002 fields fell from **8.2446 s to 1.6534 s (4.99×)**. The synthetic workflow, including quantification, QC and export, took **9.4800 s on CPU and 7.1365 s on T4 (1.33×)**. It reused a supplied mask and excluded Cellpose inference and BaSiCPy fitting.

[View the benchmark](https://jrlin1001.github.io/mosaic-prep/gpu-benchmark.html) · [Inspect the measurements](validation/v09/colab-t4/README.md) · [Repeat the paired runs in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_T4_rerun.ipynb)

### Quick hardware check

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_Colab_GPU.ipynb) · [Notebook source](notebooks/Mosaic_Prep_Colab_GPU.ipynb) · [GPU test guide](GPU.md#run-in-google-colab)

Choose **Runtime → Change runtime type → GPU**, then **Run all**. The notebook runs eight CUDA tests and processes the same synthetic slide on both devices. To add the ninth test on public Exemplar-002 images, enable `INCLUDE_EXEMPLAR` in the first cell before starting. The notebook uses the source edition of Mosaic Prep 0.9.0 and requires no local installation.

## What changed in v0.8 and v0.9

- [Adaptive cycling](ADAPTIVE.md) lets a lab add acquisitions after reviewing an earlier result. With a fixed reference mask and measured parent, Prep retains previous values and quantifies the new channels. A new report lists the regions to review.
- [Tissue support](LOSS.md) distinguishes possible signal loss, missing coverage and uncertain regions. The optional review table blanks affected marker values for candidate loss and missing coverage. The analysis table stays intact.
- [Local registration](LOCAL.md) applies a smooth, bounded correction to the moving acquisition. Inspect suggested landmarks or add a point manually. A new revision can remeasure just that acquisition on a fixed mask.
- [Resumable batches](BATCH.md) accept existing projects, raw fields or prestitched images. Use Batch Manager or a JSON manifest. Pause after a stage, close Prep, then resume from the same output directory. Processing failures are tracked separately for each slide.

[Exemplar-002 validation](validation/v09/) compared a paused, restarted 8 → 9 → 10 cycle run against a single ten-cycle run. Before local correction, all 1,727,000 means agreed exactly with the fixed 43,175-nucleus mask. A cycle-10 correction preserved all 1,554,300 earlier values. These are consistency checks on a single sample.

[![Exemplar-002 registration QC and tissue support overlay](docs/assets/adaptive.png)](https://jrlin1001.github.io/mosaic-prep/#adaptive)

## Registration, import and acceleration

- [Interactive registration QC](QC.md) compares a repeated channel in two acquisitions. Overlay, split or blink the images, inspect a flagged field and preview a shift. Save the result as a new project to preserve the original analysis.
- [Prestitched Orion import and append](ORION.md) reads fluorescence OME-TIFFs and folders of single-channel TIFFs. Register later stitched acquisitions by translation using a marker such as Hoechst. Keep the raw fields or the original prestitched images available for virtual reads.
- [Optional CUDA processing](GPU.md) covers supported registration, correction, resampling, Cellpose and quantification operations. The standalone starts on CPU until a compatible add-on passes its self-test. The source edition needs CUDA PyTorch and a compatible NVIDIA GPU.
- [Exemplar validation](validation/v07/) includes the comparison harness for Exemplar-001 and Exemplar-002. Prep uses Cellpose and a rewritten MCQuant-compatible reducer. [Earlier append validation](validation/v05/README.md) covers adding raw fields to a stitched reference.

[![Exemplar-002 after appending two cycles](docs/assets/prep.png)](https://jrlin1001.github.io/mosaic-prep/#append)

## Windows x64 standalone

[Windows x64 2.2.0](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip.sha256) · [Previous v2.1.0](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.1.0)

**Windows validation** · [2.1.0 RTX 3060 test](validation/v21/windows-rtx3060/) · [GPU detection on the CPU runner](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/gpu-status.json) · [Batch24 and Quick50](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/batch-datasets.json) · [Batch Manager GUI](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/batch-manager.json) · [Four-slide Orion cohort](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/orion-cohort.json) · [Workspace regression](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/workspace.json) · [Windows test results](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/exemplar.json) · [Synthetic Orion test](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/orion-demo.json) · [Three-cycle append test](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/append-demo.json)

Check the downloaded ZIP against the published SHA-256. Extract the entire folder to a short writable path and double-click **Start Mosaic Prep.exe**. Keep the console open. The unsigned package includes Python, Java, both Cellpose models and the Mosaic Data review interface. The GitHub-generated source archives require the installation steps below.

Try the built-in synthetic slide or follow the [interactive Exemplar-002 example](https://jrlin1001.github.io/mosaic-prep/#append). For a quick offline check, launch `".\Start Mosaic Prep.exe" --check` from Command Prompt. To build from source, see the [Windows build guide](BUILD.md).

## Install from source on Windows

1. Install 64-bit Python 3.12 with the Python launcher and Tcl/Tk. Extract the entire ZIP into a short, writable local folder.
2. Double-click **Start Mosaic Prep.cmd**. The first start downloads PyTorch CPU, ASHLAR, a Java runtime, BaSiCPy and other dependencies into a local virtual environment. Allow several GB of free disk space for setup. An internet connection is required for setup and optional example download. The first use of each Cellpose model also needs internet access to download its weights.
3. Leave the terminal open. The interface opens in your browser on this computer. If necessary, copy the printed local address into Chrome or Edge. Press Ctrl+C in the terminal after the job finishes to exit.
4. Click **Try synthetic demo** and then **Build virtual assembly**. This small example includes a known shift between cycles. For your own data, paste a local path and select **Check input**, or use the file and folder pickers.

**Linux** with Python 3.12 and venv installed can use `sh start.sh`. The application and CPU pipeline were exercised on Linux with Python 3.12 and Chromium. The standalone tests use a Windows CPU runner. The default install uses CPU PyTorch. For CUDA, follow the [source setup instructions](GPU.md#set-up-the-source-edition). If a native file picker is unavailable, paste an absolute path. On a failed install check the terminal, confirm Python 3.12, network access to PyPI and download.pytorch.org and an available Java runtime. The launcher retries setup on the next start.

## Start with a previously stitched slide

1. Select **Stitched / Orion**, choose the file and click **Inspect**. Use one self-contained OME-TIFF with one 2D image (YX or CYX), unsigned 8- or 16-bit channels and square pixels. Native measurements use level zero. Overview images can use pyramid levels. Provide the pixel size in µm if missing. Check marker names and select a reference channel such as DNA.
2. Optionally supply an integer TIFF label plane matching the native dimensions. Choose nuclei or cells. Labels must run from 1 through N with 0 as background. With a mask you can supply its original unannotated CSV, sorted by CellID and containing the TIFF marker names, X_centroid, Y_centroid and Area, optionally with Prep morphology columns. Prep checks IDs, pixel areas and centroids (0.001 px tolerance). Confirm that the old intensities correspond to this TIFF yourself. If uncertain, import only the mask and quantify again. Without a mask you can append first and run Cellpose afterwards.
3. Select **Create project** and then **Assemble → Append cycles**. Choose only new cycles, either an MCMICRO folder with raw/ and markers.csv, one multi-series OME-TIFF, or regular rXX_cYY grid fields. Use matching calibration, orientation and field of view. Select the corresponding channel in the incoming cycles, which may have a different index from the reference. For grids, enter the actual overlap. The default uses supplied flat/dark profiles if both are available and otherwise warns and skips correction. You can request BaSiCPy fitting, require both profiles or turn correction off. These settings apply only to the incoming channels.
4. Keep reuse on to retain the original mask and table and measure only new markers. Inspect alignment in native crops and check **Details** for per-cycle match statistics. Uncovered pixels are zero and any overhang is clipped to the reference. Review tissue loss, especially when carrying previous labels forward. The old TIFF stays untouched.
5. Keep the stitched reference and newly added tiles in place for virtual reads. To retire the new tiles, choose **Share → Export image → All channels · OME-TIFF** and verify the new file. Reimport it with the latest labels and table as a new base for the next round. This creates a tiled, single-resolution, lossless BigTIFF with channel names and physical pixel size. Scanner-specific metadata, ancillary images and pyramids are not copied. The project folder contains the registration audit.

**Registration.** The stitched path uses local translation matching. It centers the stage layout on the reference, compares a high-pass-filtered interior of each incoming field to the shared reference marker and refines correlation peaks at native resolution. The nominal search margin is 20% of the larger field dimension, at least 24 pixels. Direct matches require correlation ≥0.20. A stage-based affine fit screens inconsistent positions and can estimate unmatched fields with a warning. Too few usable matches stop the append. See project.json for positions in y,x order, scores and zero-based estimated field indices. Only the fixed base channel is used to place successive cycles. Major rotations, flips, large offsets, partial acquisitions, anisotropic scaling or elastic deformation require preprocessing. Review each cycle before relying on inherited measurements.

## Open in Mosaic Data

After quantification, choose **Share → Open in Mosaic Data**. **Review story** produces a local display story from the virtual image. All markers are selected by default. **Review native TIFF** writes a full-resolution image of all markers and takes additional time and disk space. Use this option for native image QC. Select **Launch Mosaic Data** when ready. The local app must stay running.

For an adaptive review, the default working table includes per-cycle status and excludes affected measurements. Inspect the valid counts in source.json before comparing marker fractions. Choose **Original measurements** for a separate unfiltered copy. See the [QC handoff](QUALITY.md).

Each Review folder holds a self-contained image, a native label copy, a writable cells.csv, session.json and source checksums. The local bridge opens Mosaic Data 1.8.1 in a second tab with CellID, label type and native bounds set. Gating edits saved to the review table stay separate from the Prep analysis. **Resume last review** returns to the latest review of that analysis. Use the CLI to reopen older folders. Reappending uses the unedited Prep measurements. Carry custom annotations forward separately by CellID after verifying the mask identity. Allow space for the copied mask and table. The Data CSV limit is 256 MiB.

### Example commands

Use Python 3.12 in the activated application environment. The two anchor indices below are zero-based. Omit both mask and table arguments for image-only import. If a mask has no measurements, run `python workflow.py quant extended` before opening Data.

```sh
python stitched.py import old.ome.tif base --anchor 0 --mask labels.tif --table cells.csv --kind nuclei
python adaptive.py base later extended --moving-anchor 0 --correction auto
python review.py extended --scale 4
python review.py extended --native
python review.py extended/Review-YYYYMMDD-HHMMSS-id --resume
python stitched.py export extended combined.ome.tif
```

## Prepare and review a slide from raw tiles

- For an MCMICRO sample, select its top-level folder. Each cycle is one multi-series OME-TIFF in `raw/`. Each series is a field with stage coordinates. Matching profiles in `illumination/` use the cycle basename followed by `-ffp.tif` and `-dfp.tif`. If present, `markers.csv` needs one `marker_name` row per channel in acquisition order.
- Other inputs include one multi-field OME-TIFF, a small single field, or one folder per cycle named `cycle01`, `cycle02` and so on, containing TIFFs such as `r00_c00.ome.tif`. Grid overlap applies to both axes. Each field must have matching dimensions, square pixels and unsigned 8- or 16-bit YX or CYX planes. Use single time point and focal plane data. OME stage Y is inverted. Verify the orientation and pixel size for your instrument. Grid coordinates increase right and down.
- Confirm channel names and the matching reference channel index across cycles, typically DNA at position 1. The maximum shift is in micrometers and must be chosen for the acquisition. Review registration even when there is no warning. The 30 µm default was selected using Exemplar-002.
- Use supplied flat and dark fields when available. Alternatively, estimate a flat field per cycle and channel with BaSiCPy using at least four fields. The default uses up to 16 evenly spaced fields. Fresh fitting uses a zero dark field. Inspect results on sparse, nonuniform or saturated tissue. A single field bypasses fitting and registration.
- Choose **Build virtual assembly**. The output goes into a unique run folder under **Mosaic Prep** in your home directory unless you change the output path. See **Details** for the path. **Open project** loads the folder or its project.json. Projects reference absolute source paths. Keep the inputs and fitted profiles in place. Rebuild after a change. Source file size and modification time are checked.
- Toggle up to four channels. Select **Tiles** for the reference fields, click tissue for a native crop, click again to recenter, and choose **Fit slide** to return. **Raw** bypasses correction while keeping the registered positions. The default lock uses each marker’s overview limits. Turn it off to stretch individual crops. For a numerical comparison use the Python reader with fixed bounds.
- **Share → Export image → Create offline HTML** writes a standalone HTML and display-limit JSON to the run folder. Export visible channels or all channels. The first selected marker repeats across panels. Open the HTML in a browser without running Prep. The story always uses the full slide at the chosen scale and the project's correction settings. It contains 8-bit display pixels with percentile contrast, even at native scale. Use the original images and virtual reader for measurements.

The interface is a local single-user service bound to 127.0.0.1. Use trusted local projects only. Keep the session address private. Processing does not upload your samples. The HTML contains actual tissue images, channel labels and the title. Review these before sharing. The project JSON contains local paths and is not needed by collaborators.

## Segment and quantify

In **Measure**, use **Pin crop** on representative tissue regions, then **Cell analysis → Compare settings across tissue regions** to try two to four configurations. Inspect the [examples and settings](SEGMENTATION.md).

1. Inspect the DNA channel, check registration and click a representative region to center the native crop. Open **Cell analysis**. Pick **Nuclei** with the DNA marker for nuclear masks, or **Cyto3** with an appropriate cytoplasmic or membrane marker and optional DNA counterstain for whole cells. Cyto3 suitability depends on the tissue and stains.
2. Choose an approximate diameter in native pixels. Select **Test crop** to check a disposable region of up to 512 × 512 pixels. Yellow outlines show the predictions. Test several locations, including sparse and crowded tissue. A crop estimates contrast locally, so it can differ from the final result.
3. Choose **Segment and quantify all markers**, **Segment only** or **Quantify the current mask**. Full quantification includes MCQuant geometry by default. Uncheck morphology for a shorter table with area and centroids. Keep full precision unless you specifically need rounded intensities.
4. Click **Run analysis**. Wait for **Cell analysis results**. Click **Review mask**. Overview pixels are tinted at sampled label locations. Native pixels show object outlines. Use **Results** to save a copy of the CSV or mask. The analysis is already stored in the indicated local folder.
5. The output folder contains a uint32 label TIFF with zero background and one integer per object. The CSV contains CellID, channel means, zero-based X and Y centroids in full-resolution pixels, area in pixels squared and optional major and minor axes, eccentricity, solidity, extent and orientation in radians. CellID matches the TIFF label. The mask is at full resolution even for a downsampled HTML story. A nuclear mask measures nuclear signal. It does not substitute for whole-cell or membrane segmentation.

**Implementation.** Cellpose 3.1.1.3 operates on balanced windows up to 1,280 pixels per side with 64 pixels of neighboring context. The engine uses fixed per-channel 1st and 99.8th percentile limits from a regular native-pixel sample. Each core writes its own pixels. Instances are joined when the intersection covers a strict majority of both labels in the already processed part of the overlap. After joining, a final minimum-area pass removes small fragments and compacts IDs. The match rule can split or merge ambiguous nuclei at block boundaries. Check these areas.

The reducer uses NumPy grouped sums and a global count per label. Each spatial block reads registered, corrected, original-bit-depth pixels for one channel. Uncovered image pixels have value zero. The program counts all pixels in each mask, including zero intensity. It computes morphology once and parallelizes across markers. There are no whole-slide multichannel arrays. The label plane is disk backed. Extra per-marker features beyond the mean and arbitrary third-party masks are outside this release.

## Add cycles to a raw-tile project

Open the parent project, then choose **Append cycles**. Select either a folder of new cycles or the same sample folder with the original files first and new cycles at the end. If the parent was built using supplied profiles, include matching new flat and dark fields. Keep the old markers.csv intact when working in a separate new folder. To extend the original sample folder directly, add the corresponding marker rows to its CSV. Check the names and ensure the same DNA index, pixel calibration, field dimensions, stage convention and correction policy are appropriate.

**Create extended project** creates a sibling run and leaves the original untouched. The reference canvas and all original positions stay fixed. By default, new cycles use the saved reference geometry and ASHLAR's layer alignment. To match fields directly to another cycle or place a cropped grid, [choose a registration marker or origin](FOLLOWUP.md). With reuse enabled, the new project gets a copy of the latest mask. If the parent has a table, the program checks the mask, prior marker order and CSV integrity, then computes only the new columns. If the parent only has a mask, select **Quantify the current mask** afterwards. To rerun segmentation on a new stain, disable reuse. IDs are stable only when the original mask is reused.

Raw-tile projects need their original source files. To start instead from a previously stitched slide, use Open stitched / Orion. A portable story cannot serve as a quantitative reference. A v0.2 tiled project lacking the saved affine model must reproduce its original reference positions before append can continue. The reference frame clips new tissue outside its bounds. Inspect each added cycle for image shifts, missing tissue and deformation before using inherited masks. Quantitative measurements include uncovered pixels as zero. The separate adaptive review table uses blanks for candidate loss and uncovered labels.

## Command line

After starting the app once, activate its environment (see below). From the application directory run the following commands with paths of your choice.

```sh
python project.py sample run1 supplied
python workflow.py both run1 --channel 0 --diameter 17 --workers 2
python workflow.py append run1 --new-cycles additional --destination run2
python workflow.py quant run2 --basic --round 2
```

The CLI uses zero-based channel indices. Use `--model cyto3 --channel 1 --secondary 0` for two input channels or `--device cuda` in a compatible environment. `analysis.json` points to the latest completed Cells folder. Prior snapshots are preserved. Only open projects from trusted sources. A failed analysis can leave an unreferenced partial Cells folder.

## Reproduce the Exemplar-002 test

For the paired comparison with the MCMICRO components on both acquisitions, see [v0.7 validation](validation/v07/README.md). Download the smaller six-field example with `python get_example.py --sample 001 exemplar-001`.

From the extracted application directory, after first setup, activate the environment using `.venv\Scripts\activate.bat` in Windows Command Prompt or `. .venv/bin/activate` on Linux. Pick a fresh project location for each run. The optional download is about 3.6 GiB. The script checks all 31 files against the SHA-256 values measured in the test.

```sh
python smoke_test.py
python test_v04.py
python test_v05.py
python get_example.py exemplar-002
python project.py exemplar-002 supplied-run supplied
python project.py exemplar-002 fitted-run fit
python story.py supplied-run example.html --scale 4 --title "Exemplar-002 · CyCIF" --channels DNA_1 KERATIN CD45 SMA CD3D CD4 CD8A ECAD CD31 CD163 --remaining
python validate.py supplied-run checks.json example.html
python validate.py fitted-run fit-checks.json
```

To use the GUI, select the downloaded **exemplar-002** directory. The first ten named markers in the command give the distributed story its initial panel ordering. Validation uses the specific dimensions and channel layout of this sample. Run without Python's optimization flag so assertions remain enabled. The full regression check re-runs standard ASHLAR independently with the same input adapter. The story validator loads the HTML into memory.

## Virtual reader

```python
from virtual import VirtualImage
slide = VirtualImage("supplied-run")
dna = slide.read(slide.names.index("DNA_1"), x=500, y=1200, w=1024, h=1024)
cd45 = slide.read(slide.names.index("CD45"), x=500, y=1200, w=1024, h=1024)
overview = slide.read(0, scale=8)
```

Coordinates are zero-based full-resolution pixels from the upper left. Width and height describe the requested source rectangle. Arrays are indexed by row then column. Scale is a power of two from 1 to 128. The reader blends only fields intersecting a requested block, clips negative or saturated corrected values and returns the source integer dtype. Uncovered pixels are zero. It uses the reference canvas and clips later-cycle overhang. ASHLAR estimates positions from the uncorrected reference channel. Illumination correction is applied to native tiles before bilinear placement and normalized edge feathering. Downsampling uses a box mean with edge padding. A bounded tile cache supports repeated reads.

Each raw acquisition field, requested region and rendered story plane is limited to 18 million pixels. Increase the story downsampling factor for larger assemblies. The story writer uses temporary storage and stops above 500 MB of compressed PNG data before base64 encoding. It holds one output channel at a time. Very large slide performance and scanner-specific file formats remain untested. Stitched input and output can exceed 18 MP because they are processed blockwise.

For the new measurements, cycle-append test and upstream comparisons follow [validation/v04/README.md](validation/v04/README.md).

## Components and credits

- [Mosaic Data](https://github.com/jrlin1001/mosaic-data) 1.8.1 is bundled for local review. See mosaic_data/NOTICE.md.

- [Cellpose](https://github.com/MouseLand/cellpose) supplies the nuclei and cyto3 models, downloaded on first use. Project metadata records the model weights checksum.
- [MCQuant](https://github.com/labsyspharm/quantification) defines the default feature names and comparison implementation. The new reducer is independent of the upstream executable. For reproducing the comparison, upstream sources are fetched separately by Git blob ID.

- [ASHLAR](https://github.com/labsyspharm/ashlar) 1.20.0 supplies reference registration and cycle alignment. Prep adds spatial indexing, threaded pair registration, a bounded reader and an independent virtual renderer. The adapters depend on version-specific methods.
- [BaSiCPy](https://github.com/peng-lab/BaSiCPy) 2.0.0 supplies illumination fitting. Prep uses deterministic field sampling and batched resizing.
- [Mosaic Viewer](https://github.com/jrlin1001/mosaic-viewer) 2.7.0 provides the offline viewer shell in viewer.html. The example payload in index.html (Git blob 06606d9caf8609fb2513b8ebd6add535691039a4) was replaced by a placeholder. Keep viewer.html beside story.py.
- [MCMICRO](https://mcmicro.org/) provides [Exemplar-002](https://mcmicro.s3.amazonaws.com/exemplars/002/exemplar-002/markers.csv). Source images are downloaded separately. See validation/v02/REPORT.md and validation/v04/README.md for acquisition details, checks and limits.
