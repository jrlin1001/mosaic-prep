# Mosaic Prep 2.0 RC1 • Batch Manager

Use **Batch** on the import page or **Assemble → Batch processing** with a slide open. A queue runs on the local computer. Keep the source images available and leave the application running.

## Revise a batch

In **Run monitor** check system CPU and RAM, output drive space and available NVIDIA counters. Remaining time and storage are rough estimates based on completed slides and observed parallelism. Unknown values stay blank until there is enough information.

After a run, select a slide and scroll down in the details. Choose **This slide**, **Filtered slides**, **Failed slides** or **QC warnings**, then **Revise…**. Select the earliest step to repeat. Change the processing template if needed. Choose a fresh folder. To retain other completed slides in the new cohort, enable **Include copies** and allow enough space for independent copies. Earlier affected stages rerun automatically. Scientific decisions stay with the original run. [Details](BATCH_SCHEDULING.md)

In **Cohort QC**, inspect the original images before recording a slide decision or approving a companion fit. [Review and export](BATCH_HISTOLOGY.md)

## Run a downloadable example

The [batch tutorial](https://jrlin1001.github.io/mosaic-prep/#batch) covers both ZIPs. Check the SHA-256, extract the entire archive and keep its folder structure intact. From **Batch → JSON manifest**, browse to the file and click **Load plan**. Keep **Use slide settings from JSON**. Choose an empty output folder outside the example, then **Check inputs → Start batch**.

| Synthetic example | First run | What to check |
| --- | --- | --- |
| [Batch24 · 46.5 MB](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_v1.9_Batch24.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_v1.9_Batch24.zip.sha256) | `Batch24/Inputs/pilot4.json` | Four fields with paired H&E, including one control and three deliberate imaging defects |
| [Quick50 · 4.4 MB](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_v1.9_Quick50.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_v1.9_Quick50.zip.sha256) | `Mosaic_Quick50/batch.json` | 50 small images with alternating DNA channel positions and five clipped CD45 fields |

### Batch24 · Registration, measurement and cohort review

Open `Batch24/START_HERE.html` for an offline preview. The pilot includes S01-A as a control, S02-B with PanCK clipping, S06-B with missing CD20 signal and S10-B with Ki67 banding. For a single-field trial, choose **Test one slide**. Use **Start batch** to run the whole pilot.

Load `Batch24/Inputs/batch.json` with a new output folder to process 12 specimens with two fields each. Each field is a separate job with two IF cycles, eight channels, a supplied nuclear mask and a paired H&E image. Expect 144 completed stages, 9,992 labels and 79,936 marker means. In **Cohort QC**, compare the **QC table** with `Batch24/Expected/qc_targets.csv`. The six deliberate defects can appear alongside additional channel warnings. All 24 H&E fits require visual review.

To test an alternative input method, discover the `Inputs` folder or import its `samples.xlsx` or `samples.csv`. Choose **Existing masks + QC + story**. The 48 acquisition rows should resolve to 24 fields.

### Quick50 · Scheduling and recovery

Select **Pause after stage**, wait for the queue to pause and choose **Resume**. After closing and reopening Prep, use **Open saved run** on the same output folder. Expect 150 stages across 50 images. Compare the exported table with `Mosaic_Quick50/expected_qc.csv`. Look for CD45 clipping on Case-010, Case-020, Case-030, Case-040 and Case-050.

For folder discovery, select `Mosaic_Quick50/inputs`. For Excel or CSV, open the sheet next to the manifest. Choose **Image QC + story**, two windows per axis, a width of 64 pixels and a 2× downsampled story.

The [regression checks](validation/batch_datasets/) cover known simulated transforms, measurements, QC and checkpoint recovery. Supplied masks do not test segmentation accuracy. These small fields cannot predict whole-slide throughput.

## Generate a separate four-slide Orion example from source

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
- **Resources** sets an automatic or explicit concurrency limit. The planner considers logical CPU availability, estimated RAM per slide and CUDA demand. Default GUI estimates reserve 3 GiB per slide with 1 GiB headroom. Increase this for large fields, dense masks or heavy models. Estimates control admission and do not enforce a memory limit. CPU slides can overlap. One CUDA slide runs at a time. The Windows release candidate uses CPU or the optional NVIDIA add-on. [Scheduling and recovery](BATCH_SCHEDULING.md)

## Interpret the results

Completed means the processing stages finished. It does not certify registration or segmentation accuracy. Check image QC coverage and inspect the sampled windows. The IF preview uses the reference marker and a center crop on images larger than 8,192 pixels per axis. Each thumbnail has independent contrast. Empty measurements are displayed as a dash. The H&E overlap and structural score are diagnostics. Inspect native crops before transferring features, and restrict serial-section transfer to regions. [H&E review and limitations](BATCH_HISTOLOGY.md)

Use a new output directory when the scientific settings or inputs change. Do not move or rename an active queue. Batch plans and sheets may contain identifying paths. QC reports include slide IDs, marker names and, for HTML, tissue thumbnails. Inspect these before sharing.

[Validation results and repeatable checks](validation/v19/README.md)
