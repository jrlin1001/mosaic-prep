# Mosaic Prep 0.7 validation

The [registration guide](../../QC.md), [Orion validation](../../ORION.md) and [GPU tests](../../GPU.md) describe individual checks. The scripts in this directory reproduce a matched comparison with the upstream ASHLAR and MCQuant components used by MCMICRO.

## Results on two ten-cycle acquisitions

Each workflow ran once per sample on a shared Linux host with an AMD EPYC 9V74 processor and nine visible logical CPUs. Python 3.12.16, NumPy 1.26.4, tifffile 2024.9.20, ASHLAR 1.20.0, Cellpose 3.1.1.3, PyTorch 2.7.1+cpu and the pinned MCQuant sources described below. OpenMP, MKL and OpenBLAS were limited to one thread each. Cache state was uncontrolled and some other tests shared the host. The measurements describe these runs only.

| Measurement | Exemplar-001 | Exemplar-002 |
| --- | ---: | ---: |
| Native width × height (px) | 2,508 × 3,137 | 6,192 × 6,225 |
| Fields per cycle | 6 | 30 |
| Nuclear labels | 13,685 | 43,175 |
| Nuclear means across 40 channels | 547,400 | 1,727,000 |
| Prep virtual assembly (s) | 32.6 | 68.8 |
| Prep virtual quantification (s) | 32.6 | 100.8 |
| **Prep total (s)** | **65.2** | **169.6** |
| Upstream ASHLAR registration, rendering and TIFF write (s) | 112.4 | 469.5 |
| Upstream MCQuant (s) | 39.5 | 144.5 |
| **Upstream total (s)** | **152.0** | **613.9** |
| Upstream time / Prep time | 2.33× | 3.62× |
| Prep peak sampled RSS (MiB) | 585.2 | 945.0 |
| Upstream peak sampled RSS (MiB) | 423.2 | 690.6 |
| Prep project metadata (bytes) | 37,738 | 136,573 |
| Upstream uncompressed TIFF (bytes) | 629,421,862 | 3,083,630,182 |
| Maximum absolute tile coordinate difference (px) | 0 | 0 |
| Median marker Pearson r across nuclei | 0.999945 | 0.999959 |
| Lowest marker r | 0.999901 (DNA_2) | 0.999902 (A647_background) |
| Median normalized mean absolute difference | 0.334% | 0.275% |
| Control using the same TIFF, Prep reducer (s) | 15.0 | 58.3 |
| Control using the same TIFF, peak RSS (MiB) | 871.6 | 3,416.5 |
| Control using the same TIFF, MCQuant time / Prep time | 2.63× | 2.48× |
| Control using the same TIFF, maximum numeric difference | 0 | 0 |

Prep used more peak resident memory than the upstream components on both datasets. The largest time saving came from skipping the full-resolution intermediate. The virtual project still depends on the raw sources and illumination profiles. The storage figures exclude those shared inputs, masks and output tables. Workflows requiring a new stitched OME-TIFF must also budget for its export. Process RSS includes mapped file pages and excludes other processes. The separate same-TIFF control is excluded from both totals.

Both arms used the same masks. Exemplar-001 used a newly generated DNA_1 nuclear mask (352.8 s for the Cellpose run, outside the comparison). Exemplar-002 reused the [archived mask from the first eight cycles](../v04/comparison.json), verified by SHA-256. In each case the mask was held fixed across all 40 channels. Segmentation times cannot be compared from this design. The virtual reader uses bilinear shifts and normalized edge feathering, so virtual and fully rendered pixel values can differ even at identical positions.

### Repeated nuclear channel QC

Each field of every later DNA channel was compared to DNA_1. A flag means the field merits visual review. It does not establish a registration error or tissue loss. The median shift is calculated over reliable matches only. Exemplar-002 showed two separate tile groups in the reference geometry.

| Acquisition | Comparisons | Reliable | Flagged | DNA_1 vs DNA_10 median residual | Median NCC for DNA_10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exemplar-001 | 54 | 54 | 0 | 0.127 px | 0.928 |
| Exemplar-002 | 270 | 270 | 11 | 0.281 px | 0.887 |

On Exemplar-002, tile **28** was flagged for possible signal loss in all nine later cycles. Cycle 10 also flagged tiles **15** and **23**. These are the one-based numbers displayed in the GUI. The corresponding zero-based CSV IDs are 27, 14 and 22. The flags reflect unsupported image texture, which may also arise from weak signal, incomplete coverage or a change in contrast. Inspect the reference and moving images before excluding cells or applying any shifts.

The [browser test](ui.py) shifted Exemplar-001 cycle 10 by (+4, −3) px in X and Y. All six fields were flagged. The proposed correction (−3.951, +2.884) px recovered the original positions to within 0.126 px. The median image residual changed from 0.127 px in the original project to 4.892 px after the shift and 0.032 px after correction. Recovery of a known added shift and alignment of biological signals measure different quantities. The [interactive example](https://jrlin1001.github.io/mosaic-prep/#qc) uses the same biological channels, a rendered translation and a rounded suggestion. The native preview images can be reproduced with [tutorial.py](tutorial.py).

| Results | Markers | QC by field | QC by cycle |
| --- | --- | --- | --- |
| [Exemplar-001](exemplar-001/comparison.json) | [40 channels](exemplar-001/per_marker.csv) | [CSV](exemplar-001/registration.csv) | [JSON](exemplar-001/registration.json) |
| [Exemplar-002](exemplar-002/comparison.json) | [40 channels](exemplar-002/per_marker.csv) | [CSV](exemplar-002/registration.csv) | [JSON](exemplar-002/registration.json) |

The Windows archive was tested independently with Exemplar-002 cycles 9 and 10. Its control regions are synthetic, and the Cellpose crop is separate from the whole-slide masks above. [Windows test results](windows-results.json) · [Build log](https://github.com/jrlin1001/mosaic-prep/actions/runs/53084924815).

No physical GPU was available. The PyTorch kernels were tested on CPU, including the complete QC search window. The optional hardware benchmark refuses to run without CUDA.

## Run the comparison

Use Linux or an equivalent Python 3.12 environment with [the source dependencies](../../README.md). Allow 12 GB of free space for the larger experiment. Each example starts in a new directory. From the repository root, activate the environment and run

```sh
export APP="$PWD" PYTHONPATH="$PWD"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m pip install h5py==3.16.0
for sample in 001 002; do
  mkdir "test-$sample" && cd "test-$sample" || exit 1
  python "$APP/get_example.py" --sample "$sample" source || exit 1
  python "$APP/validation/v04/reference.py" || exit 1
  python "$APP/validation/v07/benchmark.py" run || exit 1
  python "$APP/validation/v07/scan_pairs.py" virtual qc || exit 1
  cd "$APP"
done
```

The downloader checks SHA-256 against the included manifests. The [reference downloader](../v04/reference.py) retrieves four fixed upstream files and checks Git object IDs. Review the retrieved implementation before executing. Keep Python assertions enabled. The test writes the output of each stage, logs, timings, peak resident memory, `per_marker.csv`, `comparison.json` and registration tables. Follow [the optional CUDA instructions](../../GPU.md) to measure a workstation with an NVIDIA GPU.

## What the comparison measures

Each acquisition has ten cycles and four channels per cycle. Both arms use the same TIFF input adapter, raw stage coordinates, channel names and supplied flat and dark fields. ASHLAR 1.20 uses DNA as anchor, a 30 µm maximum shift and a filter sigma of 1. The upstream arm registers and renders one uncompressed 16-bit OME-TIFF and runs the upstream [MCQuant command](https://github.com/labsyspharm/quantification) on the same mask. Prep registers the raw sources, records positions and reads corrected native blocks on demand during quantification. Prep uses two registration and two measurement workers on CPU. Both arms include CSV output, channel means and full morphology.

The extra `same` control reads the exact ASHLAR pixels through a memory map and applies Prep's reducer. It isolates differences in reduction from interpolation and blending at image seams. The summary checks the mask hash, matching columns, cell IDs, geometry, numeric agreement on shared pixels and field positions. It reports per-marker Pearson correlations and the mean absolute difference divided by the mean reference intensity. Correlation alone cannot establish absence of bias.

Timing uses a new process per stage, includes Python startup and samples the main process resident set every 50 ms. The two-stage sums exclude downloads, profile estimation, segmentation, the shared-pixel control, QC scans and exports outside the indicated paths. This component test does not run Nextflow, containers, TMA dearraying, UnMICST, S3segmenter or a complete default MCMICRO pipeline. It does not evaluate segmentation accuracy or biological validity.
