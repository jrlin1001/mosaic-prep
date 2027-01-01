# Batch Manager inputs and cohort exports

## Start with a folder

In **Batch Manager**, select **Folder**, choose the parent directory and click **Discover**. Review the proposed slide IDs, acquisition order, nuclear markers, H&E sections and warnings before starting the queue. Discovery reads headers and leaves the input files in place.

| Layout | Files for one specimen | Expected input |
| --- | --- | --- |
| A folder per slide | `Orion-01/cycle1.ome.tif`, `Orion-01/cycle2.ome.tif`, `Orion-01/HE.ome.tif`, `Orion-01/labels.tif` | Two IF acquisitions, companion histology and a nuclear mask |
| Shared directory | `Case_A_cycle1.ome.tif`, `Case_A_cycle2.ome.tif`, `Case_A_H&E.tif` | One slide named `Case_A` |
| A folder per cycle | `cycle1/A.ome.tif`, `cycle2/A.ome.tif`, `HE/A.tif` | One slide named `A` |
| MCMICRO sample | `SampleA/raw/`, `SampleA/markers.csv`, `SampleA/illumination/` | One raw sample with all cycles and supplied profiles when complete |
| Tile grid | `SampleA/cycle1/r01_c01.ome.tif`, `SampleA/cycle1/r01_c02.ome.tif` | One tiled assembly |
| Saved project | `SampleA/project.json` | One existing project, with its saved reference |
| Registered grayscale channels | `SampleA/markers.csv`, `SampleA/ch1.tif`, `SampleA/ch2.tif` | One stitched slide in natural filename order |

Use a distinct ID per specimen. For stitched cycles, use a numerical suffix such as `cycle02`, `round2` or `cyc2`. Prep sorts them numerically. Avoid ambiguous short names such as `C1` for individual channels. Group those channels in a folder with a marker list or identify the folder as a stitched input in a sample sheet. Discovery skips nested saved queues. Use **Resume** on the original output directory to continue one.

For a slide with an existing mask, include `labels.tif` for nuclei or `cells.tif` for whole-cell labels, with optional `cells.csv` for matching measurements. In a shared directory prefix each with the specimen ID, such as `Case_A_labels.tif`. A generic companion filename matches only when the directory contains a single candidate. Resolve duplicate names and ambiguous matches in a sample sheet.

**Check H&E section identity.** Discovery proposes same-section affine registration to the first acquisition's nuclear marker. Choose serial sections for adjacent tissue cuts. Verify every fit before transfer. Use **Existing masks + QC + story** to quantify the imported labels and retain their identities through adaptive cycling.

## Use a CSV or Excel sample sheet

Choose **CSV** or **Excel** under **Sample sheet** to download the current inputs or an empty header. Use one row per acquisition. Here is a minimal two-cycle example with a changed DNA channel and a second single-cycle specimen.

```csv
id,kind,path,cycle,anchor,he,mask
Orion-01,stitched,Orion-01/cycle1.ome.tif,1,0,Orion-01/HE.ome.tif,Orion-01/labels.tif
Orion-01,stitched,Orion-01/cycle2.ome.tif,2,1,,
Orion-02,stitched,Orion-02/cycle1.ome.tif,1,0,Orion-02/HE.ome.tif,Orion-02/labels.tif
```

Save the sheet in the parent directory of the two sample folders. Choose the sheet in Batch Manager, click **Import**, choose a template and click **Check inputs**. Use a fresh output directory outside all inputs.

| Column | Meaning |
| --- | --- |
| `id` | Required. Use 1–64 ASCII letters, digits, periods, hyphens or underscores. Start with a letter or digit. Preserve leading zeros by formatting identifiers as text. |
| `kind` | Required. Choose `raw`, `stitched` or `project`. A project can only be the first row for a slide. |
| `path` | Required. Use an existing local input path, absolute or relative to the sheet. |
| `cycle` | Use distinct integers whenever a slide ID repeats. The lowest number is the reference acquisition. |
| `anchor` | Zero-based DNA index within this acquisition. Defaults to 0. A project keeps its saved anchor. |
| `he`, `he_channel` | Companion image path and zero-based IF channel for histology. Defaults to the first acquisition's anchor or 0 for a project. |
| `section`, `mode` | Choose `same` or `serial`, and `rigid`, `similarity`, `affine` or `deformable`. Defaults are `same` and `affine`. |
| `mask`, `mask_kind`, `table` | For stitched inputs, supply a label TIFF, either `nuclei` (default) or `cells`, and optionally its compatible measurement CSV. |
| `pixel` | Pixel size in µm for raw or stitched input, if needed. |
| `correction` | For raw data choose `fit`, `supplied` or `none`. Use `supplied` only with paired flat- and dark-field profiles. |

Put slide-wide settings from `he` onward on the first acquisition. Export renumbers acquisitions starting at 1. Use one worksheet with literal values in an unencrypted `.xlsx` workbook, or comma-delimited UTF-8 `.csv`. The limit is 10,000 input rows and 16 MiB uncompressed. Sheets preserve the input list and include local paths. Save a [JSON plan](BATCH.md) to keep processing settings and custom per-slide overrides.

## Export cohort QC

The HTML snapshot embeds available IF and registered H&E previews for offline viewing. The CSV contains one summary row per specimen, including flags, missing measurements, timing and H&E fit metrics. Blank CSV cells and dashes in HTML indicate unavailable values. The maximum candidate loss fraction is the highest among appended cycles. Landmark RMS is measured at fitted points in thumbnail pixels. It does not estimate accuracy on independent tissue landmarks.

Processing can be complete while automatic H&E fits still require review. Inspect the images and the detailed local warnings in Prep. The exports omit local paths and raw error messages but retain slide IDs and, in HTML, tissue imagery. Check identifiers and permissions before sharing.
