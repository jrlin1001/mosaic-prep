# Mosaic Prep 0.7 validation

The [registration guide](../../QC.md), [Orion validation](../../ORION.md) and [GPU tests](../../GPU.md) describe individual checks. The scripts in this directory reproduce a matched comparison with the upstream ASHLAR and MCQuant components used by MCMICRO.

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
