# Exemplar-002 on Windows 11 and Colab

**Mosaic Prep 2.1.0 passed the automated Windows checks on a GeForce RTX 3060 (12 GB).** Both runs produced the same decoded pixels on all 40 image planes. Cellpose produced slightly different nuclear masks. Review the two separate tile groups in the reference cycle before spatial analysis.

[Interactive comparison](https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#v21-windows) · [Windows tutorial](https://jrlin1001.github.io/mosaic-prep/#windows-test) · [Colab baseline and earlier versions](../) · [Tested source](https://github.com/jrlin1001/mosaic-prep/tree/7e879a753f00e38ec4a677ba83b92774b3032052)

## Processing time

| Stage | Windows RTX 3060 (s) | Colab T4 (s) | T4 time ÷ Windows time |
|---|---:|---:|---:|
| Assembly and registration | 28.398 | 60.963 | 2.15× |
| Cellpose segmentation | 54.433 | 67.938 | 1.25× |
| Quantification | 61.375 | 91.891 | 1.50× |
| Full-resolution export | 49.837 | 119.293 | 2.39× |
| Through quantification | 144.206 | 220.792 | 1.53× |
| **Including export** | **194.043** | **340.085** | **1.75×** |

The Windows workstation took 146.042 seconds less (42.9%). Export accounted for 69.456 seconds of the difference. Each system ran once. The workstation had 20 logical CPUs and the Linux Colab host had two virtual CPUs. Storage, CPU work and worker startup contribute to these elapsed times. Downloads, setup and verification are excluded. The separate Windows validation took 53.232 seconds.

## What ran

The Windows validator checked the standalone launcher and used its bundled Python interpreter, application modules, model and CUDA add-on. It exercised the processing pipeline independently of the GUI. Both runs used the same application revision, PyTorch 2.7.1 with CUDA 12.6 and all 31 verified Exemplar-002 inputs.

- Assemble 10 cycles of 30 fields each with supplied flat and dark profiles, two workers, 30 µm maximum shift and automatic rotation correction. The CPU estimates rotation.
- Segment DNA_1 with the Cellpose 3 nuclei model, 17 px diameter and zero expansion. Measure all 40 channels. Windows recorded 50 CUDA inference batches and 100 CUDA reduction batches with no out-of-memory retries.
- Use compact Deflate for the nuclear mask and the single-resolution, tiled OME-BigTIFF. The image uses horizontal prediction. Each image file occupied 1,945,346,824 bytes versus 3,083,616,000 raw pixel bytes. The Windows mask occupied 1,930,059 bytes versus 154,246,336 before compression. The T4 mask occupied 1,930,205 bytes.

## What agreed

| Check | Windows RTX 3060 | Colab T4 |
|---|---:|---:|
| Nuclei | 43,078 | 43,083 |
| Per-nucleus channel means | 1,723,120 | 1,723,320 |
| Exported pixels differing from the local virtual image | 0 | 0 |
| Maximum absolute error against locally recomputed means | 0 | 0 |
| Corrected cycles | 3–10 | 3–10 |
| Median DNA displacement (px) | 0.224 | 0.224 |
| 95th percentile displacement (px) | 0.525 | 0.525 |

**Local integrity.** On Windows, the validator checked compression, verified the mask checksum, label IDs and areas, and recomputed each mean from the decoded image and mask. All 1,723,120 means matched exactly. The pixel check covered 1,541,808,000 intensity values.

**Agreement between systems.** Each Windows plane's SHA-256 digest matches the corresponding [T4 decoded plane](../checks.csv). The mask digests differ. Foreground Dice was 0.999578. Matching nuclei by intersection over union greater than 0.50 paired 43,060 objects, leaving 18 Windows and 23 T4 objects unmatched. Across these pairs, the median of the 40 channel-wise Pearson correlations was 0.99999942. These comparisons measure reproducibility. Neither run used manually annotated segmentation ground truth.

**Registration review.** Both runs kept cycle 1 fixed, classified cycle 2 as negligible and corrected cycles 3–10. All 270 moving fields registered without predicted positions. All 288 sampled DNA shifts matched. Inspect the boundaries of the two disconnected reference tile groups. Also check the 512 × 512 window starting at (x, y) = (0, 4608) in cycles 8 and 10. Its residuals were 1.14 and 1.30 px on both systems. These were the only two observations above 1 px.

## Data files

- [Summary.json](Summary.json) records the environment, per-stage PyTorch allocation peaks, local checks and T4 reference statistics. The public copy retains the run date and omits the exact start time, CPU identifier and Windows build. PyTorch allocation peaks and sampled device-wide memory use in the separate T4 report measure different quantities.
- [Timing.csv](Timing.csv) includes four stages and two cumulative totals. The ratio divides T4 elapsed time by Windows elapsed time.
- [Registration.csv](Registration.csv) records the decisions and applied angles for all ten cycles.
- [DNA.csv](DNA.csv) pairs 32 fixed windows per moving cycle with the T4 measurements. Coordinates use the top-left corner in native pixels.
- [Channels.csv](Channels.csv) gives local readback errors, decoded image digests and statistics for spatially matched nuclei. The columns beginning with `t4_matched_` compare systems.

The data come from the Windows validator's summary export. The full Windows image, mask, cell table and stage logs are outside this archive. The reviewer cross-checked the exported tables with the [T4 reference](../). Recomputing mask overlap independently requires both original masks.
