# Mosaic Prep 0.9.0 on a Colab Tesla T4

[Illustrated results](https://jrlin1001.github.io/mosaic-prep/gpu-benchmark.html) · [Download the comparison](https://jrlin1001.github.io/mosaic-prep/Mosaic_Prep_T4_comparison.zip) · [Repeat in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_T4_rerun.ipynb) · [Tutorial](https://jrlin1001.github.io/mosaic-prep/#gpu-benchmark)

On January 1, 2027, Mosaic Prep passed [nine CUDA tests, seven CPU tests and two device checks](checks.csv) on one Colab host. All 18 checks ran without skips. GPU registration reduced the median elapsed time by 80% on the selected Exemplar-002 fields. The synthetic append and export workflow took 25% less time on the T4.

| Workload | CPU median | T4 median | CPU time ÷ T4 time |
|---|---:|---:|---:|
| [Exemplar-002 registration](registration-times.csv) · 60 incoming fields | 8.2446 s | 1.6534 s | 4.99× |
| [Synthetic append and export](synthetic-times.csv) · 40 incoming fields | 9.4800 s | 7.1365 s | 1.33× |

## What was timed

Each workload used four paired repetitions on the same data, alternating the order of the devices. The CSV rows preserve execution order. Timings include synchronization at the CUDA boundaries. Each speedup is the ratio of the two medians. Repetition measures variation within one session, with no claim of biological replication.

- **Exemplar-002.** The benchmark registered 30 fields each from cycles 9 and 10 to a stitched cycle 1 DNA reference. Each device processed the full set once for warmup. The timer covered both registration calls, excluding reference generation, segmentation, quantification and export.
- **Synthetic slide.** Each run started a fresh worker for the [three-cycle append demo](../../append_demo/). The batch timer included registration, reuse of the supplied mask, measurements, QC, story generation and OME-TIFF export. Device initialization, independent validation and the initial pair of checks (8.432 s CPU, 7.886 s T4) were excluded from repeated timings.

The host had two Intel Xeon vCPUs at 2.00 GHz and an NVIDIA Tesla T4 with 15,360 MiB. The worker used Python 3.12.3, PyTorch 2.7.1+cu126 and CUDA 12.6. OpenMP, MKL and OpenBLAS were limited to one thread. The registration comparison used one thread each for PyTorch and OpenCV. These results exclude Cellpose inference and BaSiCPy fitting. They are specific to this host and these inputs.

## How closely did the outputs agree?

- **Registration.** Both devices matched all 60 fields directly in every run. Across 240 field comparisons, coordinates differed by at most 0.00000194 pixel per axis and normalized cross-correlation by at most 0.000000954. These [per-cycle maxima](registration-agreement.csv) measure CPU–GPU agreement. The [separate ninth test](exemplar-test.csv) compared eight placements with OpenCV and four pairs with ASHLAR.
- **Measurements.** On each device, all 33,360 cell means matched independent reductions from that device’s exported pixels. All 11,120 original means were preserved. For 22,240 appended means, 20,874 matched exactly across devices. The [mean absolute difference](marker-differences.csv) was 0.000751 intensity units and the largest difference was 0.0494 for SMA. Each device reproduced its own cell table byte for byte.
- **Tissue loss.** All 2,780 cycle 3 QC calls agreed. Both devices identified 84 of the 103 fully blank nuclei as loss candidates and labeled 19 uncertain. None of the other 2,677 nuclei was called a candidate.

## Reproduce the run

Open the [full benchmark notebook](../../../notebooks/Mosaic_Prep_T4_rerun.ipynb) in a fresh Colab GPU runtime and run all cells. It downloads the public fixtures, including about 1.1 GB for Exemplar-002. Save the results archive before releasing the runtime. It contains full logs and per-field coordinates for your run. For a shorter check, use the [standard notebook](../../../notebooks/Mosaic_Prep_Colab_GPU.ipynb).

The application was pinned to [e0edeb7](https://github.com/jrlin1001/mosaic-prep/tree/e0edeb79d4a28d1c04f601bd9ddd2b55ba7e3469). Virtual assembly initially failed during import because the isolated worker inherited Colab’s plotting backend. The [worker fix](https://github.com/jrlin1001/mosaic-prep/commit/08ea91c9d70693c3513d63cd606e9afe3bb34bc9) set `MPLBACKEND=Agg`. The rerun used unchanged algorithms and test thresholds.

The [summary](summary.json), CSV tables and [log excerpts](test-output-excerpts.txt) were transcribed from the displayed Colab output after the original archive download timed out. The published ZIP combines these results, an offline report and a clean rerun notebook. Use [SHA256SUMS.txt](SHA256SUMS.txt) from this directory to verify the published files with `sha256sum -c SHA256SUMS.txt`.
