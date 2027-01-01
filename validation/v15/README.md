# Adaptive append verification

## Alternate markers and cropped acquisitions

Run the offline regression from the repository root with the Mosaic Prep environment active.

```bash
python -m unittest -v test_adaptive15
```

The test introduces a new structural marker in a translated second acquisition. A later acquisition repeats that marker. The test checks that a stitched crop and overlapping raw fields both align in the original canvas after deliberately perturbing their starting coordinates by three pixels on each axis. It also changes the number and size of the tiles and verifies that earlier virtual pixels and measurements are unchanged. The automatic stitched registration case requires PyTorch.

The label mask includes one cell inside the incoming field, one outside and one crossing the edge. Both the missed cell and the partially covered cell must have blank values for the incoming channels in the review table. The original analysis table retains the quantitative measurements.

## Exemplar-002

Use the original Exemplar-002 marker sheet, the raw OME-TIFF files from cycles 08, 09 and 10, and their supplied flat-field and dark-field profiles. The script selects these three cycles without editing the source data. From the repository root on Linux or macOS, supply a fresh output path.

```bash
export PYTHONPATH="$PWD"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python validation/v15/check_exemplar.py /data/exemplar-002 /data/validation-15
```

Cycle 8 establishes the ASHLAR canvas. Watershed segmentation uses cycle 8 DNA and a nominal diameter of 17 pixels. The script registers cycle 9 against cycle 8, then uses the registered cycle 9 DNA channel to place cycle 10. The reference channel changes from global index 0 to 4. The canvas stays fixed. Each append measures just the four new channels.

The script writes three project revisions and `results.json`. It checks the original geometry, the mask digest, exact preservation of every previous table column and exclusions in the final review table. Open `10/adaptive/index.html` for field and tissue QC. The report numbers acquisitions within this three-cycle subset, so acquisition 1 corresponds to cycle 8.

### CPU observations

[Recorded results](results.json) include both the adjacent comparisons and a separate first-to-last check. One run on the 6,192 × 6,228 pixel canvas retained all 24,451 watershed labels and all earlier measurement values.

| Incoming cycle | Registration marker | Reliable fields | Estimated fields | Median residual (px) | Median NCC | Possible loss (objects) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 9 | DNA_8 | 30/30 | 0 | 0.0366 | 0.9755 | 81 |
| 10 | DNA_9 | 30/30 | 0 | 0.0382 | 0.9393 | 66 |

A separate comparison of registered cycle 10 against cycle 8, without moving either image, found a median residual of 0.0754 pixels and a median NCC of 0.9422. All 30 fields had reliable matches. One field was flagged for possible signal loss.

The residual and normalized cross-correlation (NCC) summarize repeated-marker agreement within registered fields. They do not measure absolute placement error against independent landmarks. Candidate loss flags require visual review. The review table withheld 588 marker values across the two added cycles, with zero cells flagged as uncovered. This three-cycle run did not assess acquisition drift over the complete ten-cycle series.
