# Reviewing tissue retention in Mosaic Prep 0.9

Compare the same repeated structural stain, such as DNA in cycles 1 and 10, **after** reviewing registration. A later marker can look negative where the tissue has detached or where the acquisition no longer covers a cell. The tissue review separates those possibilities. A candidate means the repeated signal has largely vanished. Focus, uneven staining, folds, saturation and registration errors can produce a similar pattern.

## Read the overlay

| Status | Display | Interpretation |
| --- | --- | --- |
| `candidate` | Pink | The reference contains structure, the later signal is locally absent and nearby tissue still matches. Review the original markers. |
| `uncovered` | Blue | Reference tissue falls outside the geometrically acquired area of the later image. |
| `uncertain` | Amber | Texture is weak or discordant, the sample lies near a coverage edge, or too little nearby tissue matches to distinguish loss. Check alignment before interpreting it. |
| `retained` | Transparent | The two repeated signals agree locally. |
| `background` | Transparent | The reference lacks sufficient evidence of structure here. A segmentation label can still fall in such a region. |

Review the overlay at native resolution. Compare several areas with the original fluorescence and label outlines. A shift affecting many cells calls for [registration review](QC.md). After [a local correction](LOCAL.md), regenerate tissue review and verify any inherited mask against the corrected channels. Strong signal loss across the entire acquisition needs manual inspection because a reliable internal comparison may be unavailable.

The original label image, cell IDs, marker intensities and assembly stay unchanged. The paired detector writes a separate status table. The adaptive workflow may use these statuses to leave affected measurements empty in a separate review table. Keep unmeasured values distinct from genuine zero intensity. Avoid interpreting the fraction of unsupported texture as the percentage of tissue physically detached.

## Command line

Run in the source environment on a registered project. Reference and moving channel indices start at zero and refer to the complete channel list. The destination must be new. This example uses the [ten-cycle Exemplar-002 setup](validation/v07/README.md) with supplied profiles and full-resolution DNA markers at indices 0 and 36.

```sh
python tissue_loss.py /path/to/virtual 0 36 /path/to/dna10-review --labels /path/to/analysis/labels.tif --device cpu
```

Omit `--labels` for an image-only comparison. The optional label TIFF must use the same pixel coordinates as the registered reference, unsigned consecutive IDs from 1 through N, zero background and a layout that supports memory mapping, such as Prep's native mask. A matching width and height do not establish spatial correspondence.

| Output | Purpose |
| --- | --- |
| `loss.json` | Selected markers, algorithm settings, calibration, counts, warnings and SHA-256 values for the project metadata and optional mask. |
| `loss.npy` | One unsigned byte per 4 × 4 native-pixel bin. Codes 0 through 4 correspond to background, retained, candidate, uncovered and uncertain. |
| `regions.csv` | Counts of bins by class in non-overlapping 512 × 512 native-pixel regions. The last row and column are clipped. Coordinates are measured from the upper left. |
| `cells.csv` | Optional per-label status and area fractions. Join by `CellID`. Remaining area is background. |

The summary denominator is the number of grid samples with reference structure. Counts include background, which is omitted from the denominator. An empty reference produces a warning and zero-valued placeholder fractions. Each bin is weighted equally, including partial bins along the last row or column. The per-cell calculation uses the exact number of native labeled pixels in each bin and can therefore differ from the grid fractions.

## How a sample is classified

1. Sample up to 100 stratified 224 × 224 patches per marker. Take the difference of Gaussian blurs at σ = 1 and 5 native pixels. Local structure strength is the root mean square of that difference in a 17 × 17 window. Estimate scale as the 99th percentile of sampled strengths and noise from median absolute diagonal Haar detail divided by 0.67449. The marker-specific threshold is the largest of one intensity unit, 0.85 times noise and 6% of scale. This allows for different staining gains.
2. Read overlapping blocks of at most 1,024 × 1,024 output pixels plus a 36-pixel halo. Sample at the center of each 4 × 4 bin. Use the union of registered source rectangles, mapped through any local inverse transformation, to assess acquisition coverage independently of intensity. Ignore reference samples within 12 pixels of a source gap. Flag comparable reference tissue outside the moving acquisition as uncovered. Samples near the moving coverage boundary remain uncertain.
3. Require reference strength above threshold. A marker scale below 1.5 times its threshold or a moving scale below 1% of the reference prevents confident matching. With usable signal, compute normalized correlation of the band-pass images over each local window. A moving strength at least its threshold and correlation of at least 0.50 indicate retention.
4. Flag candidate loss only if correlation is below 0.25 and the strongest moving texture within four pixels is below both 65% of its threshold and 20% of the gain-adjusted reference strength. Flat windows below 0.125 intensity units are treated as uncorrelated to suppress numerical noise. Require at least 16 retained samples within ±128 pixels in X and Y. A large blank area without nearby matched tissue stays uncertain.
5. Count labeled pixels in each class for every cell. Assign background to labels without any supported reference area. Assign uncovered at 25% or more uncovered area and then candidate at 50% or more candidate area. Assign retained at 50% or more retained area when the combined uncovered, candidate and uncertain area is below 25%. All other cells remain uncertain.

These fixed pixel windows and heuristic thresholds are intended for research review. Their physical size depends on magnification. Sparse tissue, substantial deformation or a changed nuclear stain can undermine calibration. Whole-slide summaries are neither pathologist annotations nor calibrated probabilities.

## Checks

Run `python -m unittest -v test_tissue_loss`. The file-backed controls exercise gain changes, weak and missing channels, misalignment, known local signal removal, clipped raw and stitched acquisitions, coverage after a local deformation, block seams, overlay colors, invalid labels and changed source files.

In a synthetic control, the later signal was set to its background value in a 214 × 170 pixel rectangle. The detector flagged 962 of 962 samples in the central test area, 1,511 of 2,226 across the entire rectangle including transition zones, and 0 of 12,054 outside. Boundary windows can contain intact nuclei. A local 100-fold attenuation retaining the same pattern was classified as uncertain in its central area.

A CPU run on the original ten-cycle Exemplar-002 assembly used the same archived 43,175-nucleus mask as the [v0.7 comparison](validation/v07/README.md). For DNA_1 against DNA_10, 12,281 of 993,966 supported reference samples (1.24%) were candidates. The per-label counts were 40,377 retained, 233 candidate, 2,543 uncertain, none uncovered and 22 without supported reference texture. These counts describe this particular assembly and mask. They do not establish sensitivity or specificity for actual tissue detachment.
