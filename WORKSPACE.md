# Mosaic Prep slide workspace

Mosaic Prep v1.9 connects the slide workspace to [Batch Manager](BATCH_MANAGER.md). Select a field in **Cohort QC** and choose **Open project** to inspect the registration, image quality and measurements. Use the [Windows standalone](README.md#windows-x64-standalone) or [source launchers](README.md#install-from-source-on-windows).

## Open a slide

Paste an absolute path and choose **Check input**, or browse to a local file or folder. Prep checks the metadata before offering an action. A browser may remove the absolute path when you drop a file. In that case, use the picker or drop the path as plain text. The browser sends the path to Prep on this computer.

| Input | Suggested action |
| --- | --- |
| MCMICRO sample, raw folder or tile grid | Check the reference marker, overlap and illumination settings |
| Prestitched Orion or IF stack | Check the pixel size and reference channel |
| Saved project folder or project.json | Reopen the virtual assembly |
| Additional acquisition with a project open | Append after checking the source and calibration |
| Companion histology image | Open the corresponding IF project first, then pair the image |
| Excel or CSV sample sheet, JSON manifest or saved batch directory | Review the slide list or resume a saved run |

Automatic detection is a suggestion. For an ambiguous single-field TIFF, choose **Raw tiles** or **Stitched / Orion** manually. **Import → Back to slide** returns to the existing view. Use **Assemble** to append cycles, pair histology, edit background correction, revisit tissue or start a batch.

## Inspect the same tissue across steps

Click tissue to inspect a crop. Scroll to zoom toward the pointer, drag to pan, or click the overview inset to recenter. With the slide focused, use **+**, **−** and **F** for zoom and fit. The percentage is relative to the fitted slide. The scale bar uses the calibrated IF pixel size.

- **IF** shows up to four markers. Filter them by name. Click a name to toggle visibility, drag the slider for gain and select the color swatch to change a tint. Hiding CD45 leaves the SMA color unchanged. **Save group** stores the selected markers, colors, gains and contrast mode in this project. To replace or remove a group, load it and open **Save group** again.
- **Lock contrast to slide overview** uses the overview percentile limits for each marker in every crop. Uncheck it for local contrast. The overview may be downsampled. Display controls do not affect the data, analysis or exported story rendering. Compare quantitative intensities in the measurement table.
- **Compare** shows two grayscale markers on the same IF canvas. Choose the left and right markers, switch sides or drag the divider. Arrow keys move a focused divider. Use **Local contrast** to examine dim fields and turn it off to return to the overview limits. A region selected in Review opens its actual repeated markers at the field center.
- **H&E / IHC** opens the pairing workflow if needed. In **Images → Match → Review**, check the fit, then select **Compare on slide**. Switch between aligned and original views. Original uses a common top-left origin and matched pixel size when calibrated. Without calibration it assumes equal pixel sizes. Serial sections support region-level comparison only. Use the pairing dialog to review landmarks and export transfers.
- **Tiles**, **Raw** and **Mask** depend on the project. Raw bypasses intensity correction but retains registration. Mask shows coverage in an overview and outlines at native sampling.

## Review

1. Open **Review**. Valid adaptive reports load automatically. Otherwise select a marker pair or **All cycle pairs** and start the scan. Check that both markers label the same structures. A scan can stop after the current pair.
2. Select **Next flagged** or **Next pending**. Inspect the split image, reason, residual shift and correlation. **Registration tools** opens the same location for overlay, blink, local correction and revision controls. Saving a correction creates a separate project.
3. Record a short note and choose **Accept**, **Revisit** or **Set pending**. A decision applies to the selected field or tissue region. Automated flags stay visible. Select a decision before closing the project to save the note. Expand **Review history** to see the sequence of decisions and timestamps.
4. For adaptive results, select a cycle and inspect possible loss, missing coverage and uncertain regions. The tissue percentages describe sampled tissue. Counts refer to labeled objects when a mask is available. An uncertain region retains its values. Missing coverage and possible loss can leave blank marker values in a QC-adjusted copy. These blanks are distinct from zero intensity.
5. Choose **Image QC** for a channel survey. The latest complete report for this assembly is available from Review. Markers with warnings appear first. **View** displays the representative crop. Check the report's window maps to locate each specific concern.

## Measure and share

In **Measure**, pin representative regions and try the segmentation preview before a full run. Use the same native field for comparisons. **Share** shows the selected IF group, available measurements, adaptive exclusions and review decisions. Export an IF story or OME-TIFF, or open a separate working copy in Mosaic Data. The IF story uses the chosen IF group even during a split comparison. Use the pairing workflow for a linked histology story.

The app is local and single-user. Channel groups, scan indexes and review history are saved as hidden `.prep-*.json` files in the project. Include them in private backups. Groups are tied to assembly metadata. Review history is tied to the assembly and current analysis, so a new analysis starts a separate record. Scan indexes depend on the original registration CSV. Reviewer notes are local, are not exported to Mosaic Data, and never change cell values or automatic exclusions. Avoid identifying information in notes and check the sharing destination before sending any project files.

[Validation and repeatable browser checks](validation/v18/README.md)
