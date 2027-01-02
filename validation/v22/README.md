# Exemplar-002 · Mosaic Prep 2.2.0

### 2.2.0 · Paired Colab T4 comparison

On the same T4 host, the ten-cycle workflow through compact TIFF took **303.760 s** in 2.2.0 and **322.861 s** in 2.1.0. Native export alone took 105.923 s versus 112.895 s. Measurement was 3.148 s slower. One run per version, 2.1.0 first. Caching may benefit the second run. Setup, verification, QC, seam testing and multiscale exports are separate.

All 40 native planes and 43,083 nuclear labels matched. Each run reproduced all 1,723,320 means exactly. Both multiscale formats passed all five levels across 40 channels. Two separate tile groups and flagged regions still need inspection. The proposed move on cycle 2 worsened alignment and was rejected. Windows automation used a CPU. The physical RTX 3060 run below used 2.1.0.

[Explore General QC](https://jrlin1001.github.io/mosaic-prep/benchmark-22.html) · [Compare timings](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#v22) · [Repeat in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.2.0/notebooks/Mosaic_Prep_2.2.0_Exemplar002.ipynb) · [Download T4 data](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.2.0/Mosaic_Prep_2.2.0_GPU_Results.zip)

## Read the evidence

- [Stage times](comparison.csv) and [run metadata](result.json) record both pinned revisions, CUDA validation and auxiliary stages.
- [Rotations](rotation.csv), [channel checks](checks.csv) and [multiscale checks](levels.csv) cover 300 fields and 40 channels. Each multiscale row compares both formats to the expected level.
- [Cycles](cycles.csv), [image survey](channels.csv) and [all overlaps](seams.csv) are extracts of the 2.2 report. Uncertain matches are review flags. The four-pixel recovery and blank refusal are synthetic controls.
- [Input checksums](exemplar-002-sha256.json) identify the public data. Use a fresh T4 runtime with 28 GiB free. Save the results ZIP before disconnecting and deleting the runtime.

The archive includes both label masks, cell tables, stage logs, General QC and validation records. Full registered volumes are excluded. Run `python release/check_colab22.py output` in the repository root to reconstruct the release data and verify the manifest.
