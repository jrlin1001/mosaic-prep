# Adding a cycle and pairing a histology image

For the standalone Windows app, extract the entire ZIP and open **Start Mosaic Prep.exe**. For a source installation, use 64-bit Python 3.12. On Windows, run **Start Mosaic Prep.cmd**. On Linux, run `sh start.sh`. In a configured Prep environment, run `python app.py`. The app opens a browser tab on the local computer.

Use a copy of your project for evaluation. Keep the original tiles and any previous review in place. Use only trusted local files. New acquisitions create sibling projects. Pairing and review outputs go into new folders in the current project. The records can include local paths and the images may be identifiable. Check files before sharing.

## 1.5 · Revisit a region

### Try a three-cycle experiment

1. Download the [synthetic adaptive example](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_Append_Demo.zip) and extract it. Under **Stitched / Orion**, choose the reference OME-TIFF in the reference folder. Include the nuclei mask and cell CSV. Check the DNA marker and create the project.
2. Click a region in the IF image and choose **Pin crop**. Open **Revisit → Plan regions**. Set the crop size in native pixels and choose the repeated DNA marker. Enter extra markers if needed. Select the regions and save the plan.
3. **Revisit → Find new cycles** lists the subfolders in the tiles folder. Inspect cycle 2, select the incoming DNA marker, set grid overlap to 25% and correction to **None** for this example. Leave reuse and adaptive cycling enabled. Create the extended project.
4. Export a Mosaic story. In Mosaic Data, optionally make a gate and save it to the review CSV. Return to Prep. Scan the same tiles folder. Only cycle 3 should remain. Choose the DNA marker from cycle 2 as the earlier reference and the incoming DNA marker from cycle 3. Use 25% overlap again.
5. After appending, open **Cycle report**. Check the regions with suspected signal loss. Compare the last DNA channel with the first in **Registration QC**. A good fit to the preceding cycle can still be locally inconsistent with the original reference.
6. Export the extended story at the same scale. Open **Mosaic Data** to create a fresh review. To retain compatible columns, select **Carry over gate and annotation columns**. Recheck any transferred gates before interpretation.

### What the controls do

- **Plan regions** combines up to six pinned crop centers with up to 30 QC suggestions. Registration flags have priority. Tissue windows with at least 100 supported samples and at least 5% uncertain or possibly lost signal also appear. Weak staining, damage and failed registration can look similar. A flag calls for inspection. The app never controls a microscope.
- Each Revisit folder contains **plan.json**, **regions.geojson** and **positions.csv**. X increases rightwards and Y downwards from the original image origin. Micrometer positions describe crop centers relative to the canvas. Confirm orientation, offsets and stage mapping with the instrument operator.
- **Find new cycles** checks a selected folder once or every ten seconds while the tab is open. It recognizes cycle folders with row/column tiles, raw TIFFs and individual stitched slides. Files already in the project are skipped. Unchanged sizes and times across scans help spot ongoing writes. Confirm completeness with the operator before importing.
- **Match to an earlier acquisition** uses a global channel on the fixed canvas. Select the matching marker index in the incoming cycle. With a new grid, choose an explicit reference and confirm the new overlap and illumination settings. For a partial acquisition enter its approximate top-left X and Y in native IF pixels. The matcher refines that seed. A known stitched translation bypasses estimation and cannot be combined with a seed.
- Keep orientation, calibration and bit depth consistent. A cropped stitched acquisition may consist of one image. Use multiple fields for tiled input, with consistent dimensions within the incoming grid. Separate acquisitions can have different field sizes. Content outside the first canvas is clipped.
- For batch manifests, use **reference_channel** for the zero-based global marker, **moving_anchor** for the incoming index, and **origin_yx** for an optional estimate in Y, X order. The regular append path remains available for matching tile layouts.

Example of an append entry for a partial third scan with cycle 2 DNA at global channel 4.

```json
{
  "path": "tiles/cycle03",
  "reference_channel": 4,
  "moving_anchor": 0,
  "origin_yx": [240, 180],
  "overlap": 25,
  "correction": "none",
  "reuse": true
}
```

### Preserve cell identity

Mask reuse keeps the existing IDs. The analysis directory retains measured values. The separate QC review blanks measurements affected by candidate tissue loss or missing coverage, including partially covered cells in a cropped scan. A blank means no usable measurement for that marker.

The optional transfer reads extra columns from the latest saved review of the immediate parent. It checks the mask, unique CellIDs, earlier values, missingness and QC fields. Conflicts stop the transfer. It copies cell annotations and gate calls saved as columns. Gate definitions, display settings, freehand drawings and edits confined to a browser session are outside this transfer. Check the biological validity of custom columns independently.

Story generation can reuse verified IF display planes in the project or its immediate parent. The hidden **.story-cache** directory is disposable and limited to 128 MiB per project. Changes to scale, source stamps, registration or dependent corrections invalidate affected entries. Each export still writes a complete new HTML file. The cache contains image data.

[Reproduce the Exemplar-002 run](validation/v15/) · [Adaptive QC](ADAPTIVE.md) · [Tissue loss](LOSS.md)

## 1.6 · Pair IF with H&E or IHC

### Try two synthetic Orion cycles with H&E

1. Extract the [Orion-style demo ZIP](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_Orion_Demo.zip) separately from the app. The images are synthetic. The companion H&E has a known transform.
2. Open **Batch** and load **OrionDemo/batch.json**. Choose a fresh output folder. Open the two-cycle project from the append step after processing completes.
3. Click **Assemble → Pair H&E / IHC**. Set the fixed channel to **DNA_1** and choose **HE.ome.tif** as the companion. Inspect the automatic fit and check several native crops in the blend view.
4. Export the linked story and compare the stains side by side. See the [interactive walkthrough](https://jrlin1001.github.io/mosaic-prep/#pair) and the [Windows test report](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/orion-demo.json).

### Try the public example

Run this from the repository root in the activated Prep environment. The command fetches selected pyramid blocks, verifies pixel checksums, writes two small calibrated TIFFs into a new folder, and repeats 12 known-transform recovery checks.

```bash
python -m validation.v16.check --fetch --save-pair ../CRC33-demo --out ../CRC33-check.json
```

Open **DNA.tif** with **Stitched / Orion** and create a project. Choose **Assemble → Pair H&E / IHC** and inspect **HE.tif**. The images are 32-fold downsampled views of the same pre-aligned Orion CRC33_01 section. Both have nominal spacing of 10.4 µm/px. Native detail in this example refers to the extracted image resolution. [Data sources, validation and limitations](validation/v16/)

### Fit and review

1. Select the fixed IF marker and the companion slide. Use a DNA marker with visible nuclei and an 8- or 16-bit RGB or grayscale slide. Small PNG and JPEG images up to 36 megapixels are also accepted. If companion calibration is missing, enter the known µm/px before inspection. Otherwise the search starts with equal native pixel sizes.
2. Specify the stain and whether the images show the **same** or **serial** sections. Begin with a rigid fit for known pixel spacing, similarity for a scale difference, or affine for shear. Local refinement starts with a global fit and retains a bounded displacement field only when the supported structural match improves.
3. **Align automatically** matches nuclear texture. For a manual fit, alternately click the same landmark on IF and on the companion. Use at least two well-separated pairs for rigid or similarity and at least three non-collinear pairs for affine or deformable fitting. Spread points around the tissue. Clear the landmarks to return to automatic matching.
4. Move the blend slider. Click the overlay or agreement map to inspect native IF crops with the corresponding resampled companion. Check multiple sites at the edges and center, ideally using landmarks omitted from the fit. Low or absent local correlation can reflect folds, missing tissue, different stains or misalignment. The scale shows local structural agreement and has no probability interpretation. RMS is an in-sample residual in thumbnail pixels.
5. Reopen a saved fit to review it again. Each Pair folder records the transform, source stamps, thumbnail geometry, fitting method, warnings and checksum. A changed source, project or fit invalidates export. Select outputs and confirm review. The original IF project and companion remain unchanged.

### Outputs and interpretation

| Output | Coordinates and use |
| --- | --- |
| Paired HTML | The fixed marker and selected IF channels share a canvas with the registered companion. Open in Mosaic Viewer for linked side-by-side navigation. |
| Registered OME-TIFF | Optional tiled rendering of the companion in the fixed IF frame with bilinear sampling. |
| GeoJSON | Map pixel-space regions in either direction. For serial sections only polygons and multipolygons are accepted. Recheck all transferred boundaries. |
| Cells and labels | Same-section only. Choose the coordinate direction and a CSV with X_centroid/Y_centroid or x/y, or an integer label mask on the source grid. **Use IF analysis** selects the current IF files and direction. |
| Review and mapping records | Check review.json and mapped/manifest.json for the transform, direction, input stamps and off-canvas counts. |

Coordinates are zero-based X, Y pixel centers at full resolution. Vector coordinates outside the target remain in the output. The mask uses nearest-neighbor resampling. Small or clipped objects can disappear. Existing intensities and morphology describe the source image. Recompute measurements on the destination if needed.

The automatic fit uses downsampled tissue structure. Reviewers should verify new stains and sections with independent landmarks before cell-level use. Adjacent sections do not establish correspondence between individual cells.

## Regression tests

```bash
python -m unittest -v test_adaptive15 test_revisit test_multimodal test_modality_io test_story16 test_paired
```
