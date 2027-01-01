# Review measurements and correct image background

## What changed in 1.0.1

**Open in Mosaic Data** now makes a working copy of the adaptive review table when it exists. It retains the original CellIDs and per-cycle status columns. A candidate tissue loss or uncovered region suppresses values for the affected cycle, including any target that uses an excluded blank. Uncertain values remain flagged for visual review. A blank measurement is unknown. Counting it as a negative would change a positive fraction.

The measured CSV stays in the analysis folder. Select **Original measurements** to review it separately. **Require adaptive QC** rejects ordinary projects. Automatic mode checks correspondence among the project, masks, measurements, cycle assignments and review rows. If new segmentation invalidates a previous report, click **Refresh cycle QC** and wait for a separate revision. Resuming a review reopens its existing working file, including edits. Create a fresh review to change the source.

The review folder contains a native mask, a working CSV, a display story or native TIFF, session.json and source.json. The latter records table mode, original checksums, QC status columns and measured counts per marker at export. Save gates in Mosaic Data and import the working CSV into Mosaic Report. Check the valid cell count for each marker, or the intersection for a multi-marker gate. Use CellIDs only within the same segmentation. Do not fill missing marker or gate values with zeros.

## Correct a channel in 1.1

1. During assembly, prefer supplied calibration profiles when available. With at least four raw fields, the BaSiCPy option estimates flat fields. **Fit dark fields** is optional. It can be unstable on sparse or nonrepresentative images. Check the fitted maps against calibration controls before analysis.
2. After registration, select tissue and choose **Background**. Pick a target and a matched blank or autofluorescence acquisition. Confirm filter, detector settings, linear response and alignment. Use a fixed offset alone for constant subtraction.
3. Enter both exposures in the same units. **Preview crop** shows a native crop at identical limits with and without the proposed subtraction. The first percentile describes the selected crop. It is not an automatic offset. Inspect dim, bright and tissue-free regions and the fraction clipped below zero.
4. Click **Add or update rule** for every target, then **Save new project**. The list replaces the existing rules. Remove every rule to clear a previous correction. Source pixels are never overwritten. The revision still requires the original image files.
5. To keep a fixed, independent mask, opt into reuse. The app rejects known dependencies on a changed segmentation input. Confirm independence yourself for imported masks. Existing measurements are refreshed only for affected markers. Otherwise rerun segmentation and quantification.

Native output is the rounded, clipped value of `target − offset − blank × scale × target_exposure / blank_exposure`. Prep applies this after field correction, blending and registration, before display downsampling, segmentation, measurement and export. The target and control cannot be the same channel. Registration anchors cannot be targets. Chained subtractions are disabled. Missing control coverage contributes zero to subtraction. Inspect coverage and exclude unsupported areas, especially if no adaptive report is available. Orion input must already be unmixed.

## Check the corrected slide

Choose **Image QC**. Use a tissue-associated reference such as the repeated DNA stain, select 1–12 windows per axis and 64–512 pixels per window, then generate the report. The default is 6 × 6 native 256-pixel crops. The reference mask estimates support in those windows. It is not an exhaustive tissue boundary. The report includes intensity percentiles, saturation at the storage limit, zeros, focus, directional banding and regional variation. A flag is a prompt for inspection. Real marker heterogeneity and empty fields can also trigger flags. No cells or channels are removed.

Open index.html locally or use the in-app link. Keep channels.csv, windows.csv and summary.json together with it. The HTML embeds sampled tissue. Treat it as image data when sharing. For targets with subtraction, matched panels compare illumination-corrected input to background-corrected output. Other corrected channels compare pre- and post-illumination correction. The viewer's **Raw** button bypasses both steps.

## Scripts and batches

Indices start at zero. For the standard ten-cycle Exemplar-002 channel order, this example subtracts A488_background from CD4. The supplied marker list gives filters but no exposure times. Unit scaling is a numerical test only.

```json
[{"target":33,"blank":5,"scale":1,"offset":0,"exposure":1,"blank_exposure":1}]
```

Save the array as rules.json and choose new directories for each output.

```sh
python background.py project corrected rules.json
python image_qc.py corrected report --anchor 0 --grid 4 --size 256
```

A slide in a batch manifest can include `"background": {"rules": [{"target": 1, "offset": 20}], "reuse": false}` before analysis and `"image_qc": {"grid": 4, "size": 256}` after all append stages. To subtract a blank from a newly appended cycle, start a new batch with that project as input. Both stages participate in checkpoint verification.

[Reproducible checks for both examples](validation/v11/)
