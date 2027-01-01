# Batch registration of H&E to fluorescence

Each slide can have one H&E companion. Choose the DNA marker on the final fluorescence canvas, including any added cycles. Check whether both images show the same tissue section. Use **Serial sections** for adjacent sections. A visually plausible match across adjacent sections cannot establish the identity of individual cells.

## Run a slide

This example uses a stitched two-cycle specimen with an existing nuclear mask. Paths are relative to the manifest. Channel numbers start at zero. Check the slide ID, H&E file and reference channel before starting a batch.

```json
{
  "version": 1,
  "slides": [
    {
      "id": "Orion-01",
      "kind": "stitched",
      "path": "Orion-01/cycle1.ome.tif",
      "options": {"anchor": 0, "mask": "Orion-01/labels.tif", "kind": "nuclei"},
      "analysis": {"mode": "quant", "measurement": {"detail": false}},
      "append": [
        {"path": "Orion-01/cycle2.ome.tif", "stitched_input": true,
         "reference_channel": 0, "moving_anchor": 0, "reuse": true}
      ],
      "histology": {"path": "Orion-01/HE.ome.tif", "channel": 0,
                    "section": "same", "mode": "affine"},
      "image_qc": {"grid": 2, "size": 256},
      "story": {"scale": 2}
    }
  ]
}
```

Histology runs after the last appended acquisition. Choose `rigid`, `similarity`, `affine` or `deformable` registration. The default is affine. The fitter can retain a similarity transform when the images support it better. Check the recorded method as well as the requested mode. If omitted, the channel defaults to the project's reference marker and the section relationship defaults to `same`. Supply the relationship explicitly for each specimen. Omit the entire `histology` entry for slides without H&E.

## Review a result

1. In the batch output, open `Orion-01/histology/index.html`. Move the blend slider between DNA and aligned H&E to inspect tissue edges and internal landmarks. The overlay and the small dashboard image use downsampled previews.
2. Check `summary.json` for the agreement score, overlap, method, warnings and number of matched points. The RMS residual is in **fixed thumbnail pixels** and uses the fitted points. Small residuals alone do not establish good local alignment. Review low agreement, limited overlap, large residuals or reliance on phase correlation particularly carefully.
3. Open `Orion-01/histology/project` in Mosaic Prep. In **Assemble → Pair H&E / IHC**, load the saved fit and inspect native crops across the tissue. If needed, create a separate fit using paired landmarks. The paired workflow verifies the project, original companion and transform when reopening.
4. After review, export a registered image or linked story from the paired workspace. Cell and label transfer stays disabled for serial sections. The batch story contains IF only. Automatic fits remain marked as unreviewed in the batch summary, which records the state at creation.

The histology checkpoint takes a private copy of the project, fitted profiles, active analysis and adaptive QC. It references the original microscopy files. Plan for storage of an additional label image and cell table on measured slides. Keep all original inputs in place. A resume checks both the companion file and saved outputs. Changed inputs or settings require a fresh output directory.

## Repeat the four-slide synthetic test

Use the Mosaic Prep source environment. Choose new folders outside the repository for inputs and results. The generator makes about 40 MiB of synthetic data. No download or model weights are needed.

```sh
python validation/v19/orion_cohort.py generate ../OrionCohort
python batch.py ../OrionCohort/batch.json ../OrionResults --max-parallel 2
python validation/v19/orion_cohort.py check ../OrionCohort ../OrionResults --report ../orion-check.json
python batch.py - ../OrionResults
```

For a GUI run, open the generated `batch.json` in Batch Manager and choose a fresh output folder. Run the same check command on the completed batch. On repeat, the queue should verify and skip all 24 completed stages.

Each synthetic specimen has two four-channel IF acquisitions, an H&E stain simulation and a separate nuclear mask. The generator varies nuclear positions and marker expression with a distinct seed. Cycle 2 undergoes a known translation. H&E undergoes a rotation around the image center, scaling and translation. Exact pixel-center mappings are stored in each slide's `truth.json`.

| Slide | Cycle 2 shift (x, y), px | H&E angle | H&E shift (x, y), px | H&E scale | Labels | Mean H&E error, px |
| --- | --- | --- | --- | --- | --- | --- |
| Orion-01 | +13, −9 | +7° | +8, −5 | 1.000 | 663 | 0.0083 |
| Orion-02 | −7, +14 | −5° | +14, +8 | 1.012 | 688 | 0.0118 |
| Orion-03 | +18, +6 | +3.5° | −12, +11 | 0.987 | 686 | 0.0148 |
| Orion-04 | −12, −16 | −9° | −9, −7 | 1.000 | 666 | 0.0058 |

The [recorded Linux CPU run](validation/v19/orion-results.json) retained 2,703 label IDs, exactly recovered each IF translation and reproduced 21,624 mean intensities from the source TIFFs. The checker independently moves the labels by the known acquisition displacement and computes means with SciPy. All four fitted transforms reopened. The checker also confirmed the eight-channel stories and the four QC windows per channel.

The H&E test maps 35 fixed grid points per specimen into the simulated histology image with the known transform, then back to the IF canvas with the fitted transform. Across 140 points the mean displacement was 0.0102 native pixels and the maximum was 0.0256 pixels. These values describe recovery of known synthetic geometry. They do not estimate accuracy on independently acquired or serial sections. The supplied masks test label preservation and quantification. They do not evaluate segmentation accuracy.
