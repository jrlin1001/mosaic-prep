# Adaptive cycling in Mosaic Prep

A lab can analyze the first acquisition, decide which markers to collect next and return to the same tissue section. The decision to stain or reacquire stays with the lab. Prep keeps a fixed coordinate system and records each new acquisition in a separate project. It does not control the microscope.

See the [follow-up acquisition guide](FOLLOWUP.md) for a new grid, a cropped field, an alternate reference, or transfer of prior review columns.

## Add an acquisition

1. Open or assemble a reference slide. Check the pixel size, orientation and DNA marker. For cell-level comparisons, perform segmentation on the reference and save a measurement table before adding another acquisition.
2. Choose **Append cycles**. Select raw fields or **Open stitched / Orion** for an already assembled acquisition. Select the repeat of the reference marker in the new image. Confirm acquisition order, channel labels and calibration. Adjacent sections and different specimens are unsuitable for cell-level matching.
3. Enable **Adaptive cycling**. Keep mask reuse enabled only if the original labels remain meaningful. For a measured parent this retains cell IDs, shape and earlier intensities, then measures only new channels. With no labels, Prep still checks regions. Original inputs for the saved project must remain accessible. An imported prestitched image can serve as the reference without its raw tiles.
4. Open **Cycle report**. Inspect flagged fields in **Registration QC** with the reference and new DNA channels. Use **Scan pair**, then **Tissue** to overlay support classes on the slide or a native-resolution crop. Compare the unstretched measurements before drawing conclusions from the independently stretched display.
5. If there is a consistent spatial discrepancy, preview a translation or [local landmarks](LOCAL.md). Review before saving. **Keep the fixed mask** remeasures every marker of the adjusted acquisition if a measured mask is available. Repeat segmentation when a moved marker contributed to the mask. Verify imported masks independently. Confirm the rechecked results and inspect the overlay before another append.
6. To repeat the same plan across slides or resume from a saved stage, use [Batch](BATCH.md). Keep the saved projects, input images and checkpoint directories in place.

## Review files

Open the new project's `adaptive/index.html` locally or use the app. The report covers pairs assessed by adaptive cycling. Older unassessed acquisitions are outside its scope. A changed assembly or new analysis pointer retires the displayed report. A subsequent adaptive append checks earlier pairs again when the same project has a changed mask or geometry. Keep the generated files intact. Editing CSVs or label files in place can invalidate their relationship to the review. Prep checks hashes before reusing measurements.

| Output | Interpretation |
| --- | --- |
| `review_fields.csv` | Flagged fields, coordinates and reasons for manual review |
| `cycle-009/registration.csv` | All fields for cycle 9, including direct matches and estimated shifts |
| `cycle-009/tissue/` | [Support map, fractions, regional results and optional per-cell flags](LOSS.md) |
| `cells_review.csv` | Derived copy with a status per assessed cycle. Only candidate loss and uncovered labels have blanks in that cycle's columns. Uncertain or background labels retain values and require separate review. |
| `summary.json` | Channel counts, pair indices, QC metrics, warnings and hashes |

The active analysis folder contains the original quantitative table for that revision. Blanks in the review copy are missing values. Do not treat them as zero intensity. Possible loss can also reflect staining, focus or registration changes. Correcting registration cannot recover missing tissue.

## Command line

Use a new destination each time. Channel indices start at zero. The following example assumes a repeat DNA marker at index 0 in the second image.

```sh
python adaptive.py first_project second.ome.tiff second_project --stitched-input --moving-anchor 0
python adaptive.py second_project third_tiles third_project
```

For a local revision with a checked fixed mask, call `adaptive.correct(project, destination, reference, moving, points=landmarks, radius=1536, reuse=True)` with a VirtualImage, channel indices and native-pixel landmarks. The default is to omit the mask. [Validation](validation/v09/README.md) covers a repeated acquisition, a deliberate stop and restart, and an optional local correction.
