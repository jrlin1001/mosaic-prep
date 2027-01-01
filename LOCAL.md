# Correct local registration in Mosaic Prep 0.9

Use local correction when a repeated marker aligns in most regions but drifts smoothly in others. Start with a coarse global alignment. Inspect the same tissue structures in both acquisitions, ideally repeated DNA or Hoechst. Work at native resolution and check several sites away from the landmarks.

1. Open **Registration QC** and select the same structural marker in the reference and moving acquisitions. Use **Scan pair** to inspect correlation, residual shifts and possible signal loss.
2. For a local adjustment, choose points in intact tissue. The point is the fixed destination. Enter the translation to bring the corresponding moving feature there. Positive X moves right. Positive Y moves down. Units are full-resolution pixels. A zero-shift point can hold a matched structure in place among other corrections.
3. Start with a radius near one or two field widths. A larger radius influences a wider area. With an isolated landmark, the adjustment reaches zero at this radius. Review the overlay, especially between points and around tissue boundaries.
4. Save the correction as a separate project. Reopen the registration panel and rescan. Review cell boundaries and rerun cell analysis in the new project. The parent retains its mask and measurements.

A correction affects **every channel in the moving acquisition**. The first acquisition is fixed. Individual channels from the same acquisition cannot move independently. For a local shift in an otherwise unchanged area, a few well-chosen landmarks are often sufficient. Avoid fitting tissue folds, missing material, focus changes or biologically different markers. A transformation cannot restore missing signal.

## Inspect and apply proposed controls

From the source environment, use the project folder and zero-based channel indices. These commands compare DNA_1 and DNA_10 in a ten-cycle Exemplar project. The first command writes a new JSON file for inspection and saves a registration CSV in the project. Use a fresh destination when committing the revision.

```sh
python local_registration.py virtual 0 36 --suggest proposed.json --radius 1536
python local_registration.py virtual 0 36 --points proposed.json --radius 1536 --destination corrected
python registration_qc.py corrected 0 36
```

To specify landmarks manually, supply a JSON array in the same format. This example moves a feature at (796, 602) onto (800, 600) and pins a second feature at (1400, 900).

```json
[
  {"x": 800, "y": 600, "dx": 4, "dy": -2},
  {"x": 1400, "y": 900, "dx": 0, "dy": 0}
]
```

A proposal uses the center of each sampled QC window. It excludes ambiguous, weak, initially estimated or poorly supported matches. Peak normalized cross-correlation must reach 0.50 and unsupported signal must be measurable and at most 25%. The local consistency test compares each shift with up to six nearby shifts within twice the radius. At least two neighbors must support a comparison. The allowed distance from the component-wise median is the greater of 1.5 pixels and three times the median Euclidean deviation. The algorithm favors high-correlation matches, spaces controls at least one tenth of the radius apart and requires at least three retained points for an automatic proposal. Always review proposals before saving.

## How the virtual image changes

The reader fits a Wendland C² radial basis function to the two components of the inverse displacement. The basis at normalized distance `r = distance / radius` is `max(1 − r, 0)⁴ (4r + 1)`. Each destination landmark samples the source at `(x − dx, y − dy)`. Outside all landmark supports, the corresponding edit has no effect. Stacked edits are evaluated in reverse order to map an output location back to the original assembly. The reader performs one bilinear resampling of the assembled pixels after composing the local corrections. Coordinates beyond the canvas are zero-filled. Raw field translations and whole-acquisition shifts are applied before the local maps. Native reads, exports, segmentation and measurements use the same geometry.

Each edit accepts 1–256 controls with a radius of 16–16,384 pixels. Both ends must be on the slide and the sampled source must have image coverage. For stability, the solver rejects ill-conditioned landmark layouts. It bounds the spatial gradient using the peak kernel derivative, 135/64, and the norms of coefficients with potentially overlapping supports. The bound must be below 0.9 for each edit. This conservative check prevents foldovers and can reject harmless but crowded configurations. Cumulative displacement is bounded at 512 pixels. Reduce conflicting shifts or revisit the global registration if a fit fails. Local resampling runs on CPU, including in a CUDA-enabled project.

Revisions carry their calibration profiles and prior geometry. The project records each local kernel, its controls and radius in the moving alignment, plus a parent metadata hash in the edit history. The local transformation is evaluated on demand. Keep the original image sources at their recorded locations.

## Validation

Run the file-backed tests from the source directory with `python -m unittest -v test_local_registration`. Two optional tests require paths to the [ten-cycle Exemplar-002 project](validation/v07/README.md) and the [public LSP19257 Orion image](ORION.md). In a Linux shell with both inputs available, run

```sh
export MOSAIC_EXEMPLAR002=/path/to/exemplar-002/virtual
export ORION_SAMPLE=/path/to/LSP19257.ome.tiff
python -m unittest -v test_local_registration
```

| Check | Observation |
| --- | --- |
| Exemplar-002, DNA_1 compared with DNA_10 | 27 of 30 matches retained with a 1,536 px radius. The median estimated residual across all 30 windows decreased from 0.281 to 0.086 px. Median correlation increased from 0.887 to 0.889. |
| Exemplar-002, possible signal loss | Fields 15, 23 and 28, numbered as displayed, were excluded as landmarks and remained flagged after adjustment. |
| Simulated deformation of one Orion image | A sinusoidal horizontal displacement with 6 px amplitude was imposed on a 960 × 960 px Hoechst and Pan-CK crop of LSP19257. The 95th percentile absolute position error was 0.184 px over the central 760 × 760 px region after correction. |
| Intensity agreement in that simulated Orion control | Mean absolute intensity differences from the original crop fell 84.2% for Hoechst and 82.2% for Pan-CK. |

The Exemplar comparison reuses the same QC windows to fit and assess the correction. It describes in-sample residuals. The Orion control uses 64 known synthetic landmarks on a regular grid with a 500 px radius and measures interpolation under a prescribed displacement. Validation across independently acquired Orion cycles still requires a paired acquisition.
