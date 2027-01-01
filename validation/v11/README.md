# QC and background checks on CPU

[Recorded outputs](results.json) · [Method](check.py) · [Guide](../../QUALITY.md)

The ten-cycle assembly used the [1.0 benchmark inputs](../v10/), a stitched cycle 1 reference with 270 raw fields across cycles 2–10. The software subtracted A488_background from CD4 using a scale and exposure ratio of one. Both markers used the FITC filter. All 38,545,200 native pixel values matched independent signed integer subtraction with clipping. This tests the arithmetic only. Exposures must be determined independently.

The [synthetic example](../append_demo/) starts with a stitched image and two tiled acquisitions. Of 103 nuclei completely inside the simulated dropout, 84 were flagged and 19 were missed. All 2,780 IDs persisted. The reviewed copy retained 2,696 measurements per cycle 3 channel, with 336 blanks across four channels. The measured copy was byte-identical to the original. A separate numerical stress test used CD68 as an artificial control for CD20. This pair has no biological interpretation. All 1,916,928 pixels and 2,780 refreshed per-cell means agreed with direct reference calculations.

Both image QC scans used 16 windows per channel at 256 × 256 pixels. They sampled 2.72% of Exemplar-002 and 54.70% of the synthetic image. The 18 of 40 and 1 of 12 flagged channels, respectively, warrant inspection. These are heuristic flags, not annotated failures.

Run from the repository root in the CPU environment. Supply an uncorrected ten-cycle virtual project and the extracted demo. This creates disposable revisions in temporary storage and leaves the source projects untouched.

```sh
python -m validation.v11.check --project path/to/exemplar-project --demo path/to/AppendDemo/batch.json --out rerun.json
python -m unittest -v test_review_qc test_background test_image_qc
```
