# Mosaic Prep 2.1.0 · Exemplar-002 GPU benchmark

[Windows build](https://github.com/jrlin1001/mosaic-prep/actions/runs/53231909911) · [Source](https://github.com/jrlin1001/mosaic-prep/tree/7e879a753f00e38ec4a677ba83b92774b3032052)

The Windows standalone and Colab runs processed the same 300 fields across 10 cycles and 40 channels at native resolution. Both used the source revision linked above. The Windows archive also passed a separate CPU workflow.

## Windows RTX 3060 vs Colab T4

[Windows results and methods](windows-rtx3060/) · [Stage timings](windows-rtx3060/Timing.csv) · [Channel checks](windows-rtx3060/Channels.csv) · [Rotation](windows-rtx3060/Registration.csv) · [DNA windows](windows-rtx3060/DNA.csv) · [Download comparison ZIP](../../docs/Mosaic_Prep_2.1.0_RTX3060_Results.zip)

| Mosaic Prep 2.1.0 | Windows 11 · RTX 3060 | Colab Linux · T4 |
|---|---:|---:|
| Through quantification | 144.206 s | 220.792 s |
| Including compact image export | 194.043 s | 340.085 s |
| Nuclei | 43,078 | 43,083 |
| Means verified exactly | 1,723,120 | 1,723,320 |

The Windows workstation took 42.9% less time with export. Each system ran once, with different CPUs and storage. All 40 decoded image planes matched. The nuclear masks differed slightly, with foreground Dice of 0.999578 and 43,060 spatially matched nuclei. The same two disconnected reference tile groups require visual review on both systems.

## Colab T4 · 2.0.0 vs 2.1.0

### Runtime

|Stage|2.0.0 (s)|2.1.0 (s)|2.1.0 peak RSS (MiB)|2.1.0 GPU use (MiB)|
|--|--:|--:|--:|--:|
|Assembly|57.835|60.963|1760|381|
|Segmentation|65.563|67.938|2076|2649|
|Measurement|81.371|91.891|1560|235|
|Export|71.487|119.293|1698|203|
|Through quantification|204.769|220.792| | |
|With single-resolution image|276.256|340.085| | |

These single runs took place in separate Colab sessions. Each stage includes process startup and file I/O. Downloads, setup and independent validation are excluded. RSS includes child processes. The GPU column gives sampled device-wide memory use. Both runs used supplied illumination profiles, CUDA and Cellpose 3 nuclei with diameter 17 px on the first DNA channel. Segmentation used 50 CUDA batches and quantification used 100. See `out/packages.txt` for the exact environment.

The earlier run used fast Deflate for image export, raw labels, translation registration and a measurement script that loaded the mask into memory. Version 2.1 used auto rotation, compact Deflate for both outputs and Prep’s full quantification entry point including integrity checks and temporary decoding. The difference in elapsed time cannot be attributed to any single change.

### Registration

The first cycle formed two disconnected tile groups in both runs. Inspect their relative placement and seams before downstream spatial analysis. All 270 moving fields registered without fallback to predicted positions. The rotation check uses CPU OpenCV. Positive correction angles are counterclockwise.

|Cycle|Decision|Applied (°)|Usable fields|Median shift 2.0 (px)|Median shift 2.1 (px)|95th percentile 2.0 (px)|95th percentile 2.1 (px)|
|--:|--|--:|--:|--:|--:|--:|--:|
|1|Reference|0| | | | | |
|2|negligible|0.00000|7/7|0.100|0.100|0.168|0.168|
|3|corrected|0.01715|7/7|0.224|0.283|0.418|0.435|
|4|corrected|0.02774|7/7|0.224|0.224|0.500|0.476|
|5|corrected|0.01641|7/7|0.200|0.141|0.316|0.283|
|6|corrected|0.01095|7/7|0.308|0.338|0.539|0.559|
|7|corrected|0.01685|7/7|0.361|0.361|0.559|0.500|
|8|corrected|0.02636|7/7|0.316|0.291|0.677|0.551|
|9|corrected|0.02305|7/7|0.224|0.224|0.523|0.418|
|10|corrected|0.01840|7/7|0.300|0.300|0.662|0.666|

For each moving cycle, phase correlation measured residual DNA displacement relative to cycle 1 at 0.1-pixel sampling within the same 32 high-contrast 512 × 512 windows as the previous benchmark. Each window was high-pass filtered and Hann weighted. Across 288 observations the median displacement went from 0.224 to 0.224 px and the 95th percentile went from 0.539 to 0.525 px. The maximum went from 1.265 to 1.300 px. Median DNA intensity correlation went from 0.97720 to 0.97734. The windows sample tissue-rich areas and do not establish ground truth or exclude seam errors.

### Storage and integrity

|Output|2.0.0 bytes|2.1.0 bytes|Difference|
|--|--:|--:|--:|
|Single-resolution image|1,972,171,738|1,945,346,824|-1.36%|
|Nuclear mask|154,184,896|1,930,205|-98.75%|

The exported 40 × 6,225 × 6,192 uint16 OME-BigTIFF used level-6 Deflate with horizontal prediction and 512 × 512 tiles. The uncompressed pixel payload is 3,083,616,000 bytes. All 1,541,808,000 pixels matched the rotation-corrected virtual image. The two versions have different moving-cycle pixels because registration changed. The file size comparison therefore measures the combined effect of registration and compression.

The first cycle supplied the segmentation channel for both runs. All 43,083 label IDs and every mask pixel matched the previously saved 2.0.0 mask. Every area matched the decoded label counts. Independent CPU sums divided by nucleus area agreed with all 1,723,320 CUDA means within a maximum absolute error of 0. The matched-cell intensity comparison in `marker_comparison.csv` has a median channel correlation of 0.999886. No manual segmentation ground truth was used.

### Files

[T4 results ZIP](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.1.0/Mosaic_Prep_2.1.0_GPU_Results.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.1.0/Mosaic_Prep_2.1.0_GPU_Results.zip.sha256) · [Run in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.1.0/notebooks/Mosaic_Prep_2.1.0_Exemplar002.ipynb) · [Notebook source](../../notebooks/Mosaic_Prep_2.1.0_Exemplar002.ipynb)

Browse [stage timings](timing_comparison.csv), [rotation decisions](rotation_comparison.csv), [matched windows](dna_matched.csv), [per-marker comparisons](marker_comparison.csv) and [integrity checks](checks.csv) here. The paths below refer to the downloaded archive.

- `out/project/Cells-Exemplar002/labels.tif` and `cells.csv` are the compressed mask and measurements with matching CellIDs.
- `out/rotation.csv`, `out/dna.csv`, `out/checks.csv` and `out/validation.json` contain the individual rotation decisions, residual shifts, per-channel checks and image digest.
- The four comparison CSVs use the earlier T4 run as baseline. The run scripts, input manifest and timings are included. Project paths record the temporary Colab session.
- The accompanying notebook can regenerate the full-resolution OME-TIFF. The benchmark package excludes that large file and the original raw inputs.
