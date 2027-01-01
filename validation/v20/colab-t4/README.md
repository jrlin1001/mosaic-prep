# Mosaic Prep 2.0.0-beta.1 • CPU and T4 comparison

[Full comparison in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.0.0/notebooks/Mosaic_Prep_v2_Benchmark.ipynb) - [Results archive](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0/Mosaic_Prep_v2_Colab_Benchmark.zip) - [Interactive guide](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html)

The test ran on the pinned 2.0.0-beta.1 source. These data are included with 2.0.0 as evidence for the Linux processing engine.

Google Colab, January 1, 2027 · Linux · 2 Intel Xeon vCPUs at 2.00 GHz · NVIDIA Tesla T4 · Python 3.12.3 · PyTorch 2.7.1+cu126 · CUDA 12.6

[Source revision](https://github.com/jrlin1001/mosaic-prep/tree/f17c4bdc7b18cef2bcd83d86a74d0caaf660b1ee)

## Findings

Cellpose accounted for 94% of the time saved on Exemplar-002. The small synthetic queues had similar runtimes on the two devices. Use the T4 for whole-slide segmentation when available. CPU remains a reasonable choice for short QC and story queues.

| Workload | CPU, seconds | T4, seconds | CPU time ÷ T4 time |
| --- | ---: | ---: | ---: |
| Exemplar-002 registration | 40.85 | 12.53 | 3.26× |
| Exemplar-002 Cellpose | 1,023.17 | 52.26 | 19.58× |
| Exemplar-002 quantification | 75.52 | 38.79 | 1.95× |
| Exemplar-002 three-stage total | 1,139.54 | 103.58 | 11.00× |
| Batch24, 24 images | 54.26 | 52.64 | 1.03× |
| Quick50, 50 images | 8.54 | 8.91 | 0.96× |

Each Exemplar-002 stage ran once per device. Both used a common prestitched first cycle and nine additional raw cycles. The timer excluded setup, downloads, preparation of that reference and verification. The three-stage total excludes QC, story generation and full-resolution image export. The source engine ran on Linux. See the [separate Windows RC1 hardware test](../windows-rtx3060/) for CUDA execution on a GeForce RTX 3060. Results depend on workload, CPU allocation and hardware. All comparisons measure technical agreement. They do not establish segmentation accuracy against manually annotated tissue.

## Numerical checks

- Both devices registered all 270 incoming fields directly. The largest difference along either axis was 0.00000455 pixels.
- Independent Cellpose runs detected 43,175 nuclei on CPU and 43,083 on T4. Foreground Dice was 0.993705 and instance F1 was 0.993485. A total of 42,848 nucleus pairs had intersection over union above 0.5. Avoid reusing label IDs across independently generated masks.
- With a shared CPU mask, 1,649,409 of 1,727,000 marker means matched exactly. Mean absolute CPU–GPU difference was 0.0004384 intensity units. The largest was 0.11538 for DNA_6. Independent NumPy measurement on GPU-rendered pixels with the same labels matched all 1,727,000 GPU means exactly.
- Batch24 used supplied masks. Both devices preserved the labels and matched every reference mean for 9,992 objects and eight channels. All six intentional QC defects were found. The largest H&E landmark error over all timed runs was under 0.069 pixels. All 24 H&E fits remained unapproved for review.
- Quick50 preserved 100 input planes and detected all five CD45 clipping controls. The additional check of 400 region means exercises the GPU separately from the ordinary QC and story queue.
- All 74 slides had the same channel QC flags across all four passes. Resuming each completed pair of queues reused all 294 stages.

## Protocol and files

Both queues used one active slide at a time and one PyTorch thread. Each was timed twice per device in fresh output directories, in CPU, GPU, GPU, CPU order. Queue order alternated within each pass. Timings include processing and queue management. Post-run verification and resume checks are separate. The comparison uses all 24 Batch24 images by overriding the four-slide CPU pilot selection in the validation harness. The application code was unchanged. The small differences between queue means have limited precision with two observations per device.

- Open timings.csv for stage and queue averages. paired.json has each fresh queue run. qc_flags.json lists the marker flags for each slide and pass.
- exemplar/ contains the three-stage summary, all 270 field comparisons, all 40 marker comparisons and the NumPy control.
- gpu_check.json describes the initial hardware checks, including the four Exemplar-002 field pairs and a 512 × 512 Cellpose crop. Its check_seconds includes validation overhead. The full-slide comparison is in exemplar/summary.json.
- logs/ contains run logs. paired.py is the executed timing script. Mosaic_Prep_v2_rerun.ipynb packages the benchmark steps for a fresh Colab GPU session. It retrieves public inputs and the pinned source code. Allow several GB of disk space and roughly 35–45 minutes on similar hardware. Disconnect and delete the runtime after saving results.
- To audit the saved results with Python 3, extract the package and run python verify.py PATH_TO_THE_ORIGINAL_PACKAGE_ZIP. This writes timings.csv alongside the audit script. The archive contains no tissue images.
