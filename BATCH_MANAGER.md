# Mosaic Prep 1.9 • Batch Manager

Use **Batch** on the import page or **Assemble → Batch processing** with a slide open. A queue runs on the local computer. Keep the source images available and leave the application running.

## Try the four-slide Orion example

With the [source environment](README.md) active, run the following command from the repository root. Use a new destination.

~~~sh
python validation/v19/orion_cohort.py generate OrionCohort
~~~

1. In **Set up**, choose **Folder**, browse to **OrionCohort** and select **Discover**. Verify four rows. Each should have two IF inputs, a mask and one H&E companion. Expand a row to inspect the reference marker and section relationship. Channel indices begin at zero.
2. Select **Existing masks + QC + story**. This template quantifies the provided labels, registers the later cycle and H&E, samples a 2 × 2 grid per channel and exports an eight-marker IF story at 2× downsampling. The H&E fit is saved separately pending review.
3. Choose an empty output directory outside the input folder. Select **Check inputs**. Use the radio button to pick a representative slide, then **Test one slide**. The pilot uses its own timestamped sibling folder. It leaves the main output folder empty.
4. Review the pilot. Select **Back to setup** to refine the settings, then **Save as…** to reuse them in another session. Choose **Start batch**. The final run processes all four slides including the pilot slide.
5. Check **Run monitor** for progress, stage timings, retries and reused stages. **Pause after stage** lets active stages finish. After a restart, enter the same output directory and choose **Open saved run → Resume**.
6. In **Cohort QC**, filter by **QC warnings** or **H&E fits**. Select a slide to inspect channels, object counts and alignment. Use **Open project** and inspect several native-resolution tissue regions before accepting a fit for export. Download the full cohort as a **QC table** or a self-contained **HTML report**. Both exports include all slides, regardless of filters.

![Cohort QC with paired IF and H&E images and the unreviewed Orion-01 fit](validation/v19/cohort-view.png)

To try spreadsheet import, save the [Excel example](validation/v19/sample-sheet.xlsx) or [CSV example](validation/v19/sample-sheet.csv) directly inside **OrionCohort**. Open it from the import page or choose **Excel / CSV** in Batch Manager. Eight rows describe the two IF acquisitions on each of four slides. Choose the template from step 2 before starting.

## Use your own samples

- **Folder** finds raw samples, saved projects, and prestitched acquisitions. Check every automatic pairing and all discovery warnings, especially for serial sections. Use **+ Add slide** to enter an additional specimen manually. Select **+ Later acquisition** for the same specimen.
- **Excel / CSV** accepts one row per acquisition. The sheet buttons export the input list or a blank header when no slides are listed. Store the sheet with the original images if using relative paths. [File naming, columns and examples](BATCH_INPUTS.md)
- **JSON manifest** retains per-slide settings. Select another template to override the common processing and output settings. **Save run plan** downloads the resolved JSON including absolute paths. Templates save the common analysis, diameter, illumination, H&E method, image QC and export settings locally under the user's home directory in .mosaic-prep/batch-templates.json. They exclude source paths, section identities and hardware settings. [Manifest options](BATCH.md)
- **Resources** sets an automatic or explicit concurrency limit. The planner considers logical CPU availability, estimated RAM per slide and CUDA demand. Default GUI estimates reserve 3 GiB per slide with 1 GiB headroom. Increase this for large fields, dense masks or heavy models. Estimates control admission and do not enforce a memory limit. CPU slides can overlap. One CUDA slide runs at a time. The packaged Windows edition uses CPU. [Scheduling and recovery](BATCH_SCHEDULING.md)

## Interpret the results

Completed means the processing stages finished. It does not certify registration or segmentation accuracy. Check image QC coverage and inspect the sampled windows. The IF preview uses the reference marker and a center crop on images larger than 8,192 pixels per axis. Each thumbnail has independent contrast. Empty measurements are displayed as a dash. The H&E overlap and structural score are diagnostics. Inspect native crops before transferring features, and restrict serial-section transfer to regions. [H&E review and limitations](BATCH_HISTOLOGY.md)

Use a new output directory when the scientific settings or inputs change. Do not move or rename an active queue. Batch plans and sheets may contain identifying paths. QC reports include slide IDs, marker names and, for HTML, tissue thumbnails. Inspect these before sharing.

[Validation results and repeatable checks](validation/v19/README.md)
