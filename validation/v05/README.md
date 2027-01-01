# Exemplar-002 | Stitched-reference validation

The public MCMICRO sample has ten cycles, each with 30 fields and four channels. We created a controlled input TIFF by rendering the first eight cycles using previous ASHLAR positions and supplied profiles. This is a Prep-rendered test TIFF. Scanner-native TIFF variants and distortion across independently acquired images need further testing.

We removed the downloaded original series and fixture project before opening the TIFF. The new image path used the 32-channel reference, two new multi-field OME files, their four profile files and marker names. The registration code could not read the prior raw images. Saved ASHLAR coordinates for cycles 9 and 10 were consulted only in the comparison. The v0.4 Cellpose nuclear mask and first-eight-cycle table were imported as separate, optional analysis inputs. No inference was repeated.

## Findings

* All 60 fields matched directly. Displacement from v0.4 all-raw ASHLAR positions had median 0.251 px, 95th percentile 0.507 px and maximum 0.633 px. See registration.csv. The smallest direct high-pass correlation was 0.723.
* All 43,175 nuclear IDs, label pixels and 42 original columns were preserved. Eight new channels had Pearson correlations of 0.99889–0.99990 against the previous raw-tile workflow using the identical mask. See measurements.csv for absolute differences including outliers.
* All original channel pixels in the combined OME-TIFF matched the input. Reducing each exported plane against the label TIFF reproduced 1,727,000 of 1,727,000 means. GUI and CLI tables had the same SHA-256. The registration/setup and new-marker measurement timers recorded 11.491 s and 15.458 s respectively during one CPU run. These exclude input preparation, label copying, review generation and TIFF export.
* Mosaic Data 1.8.1 loaded 43,175 rows, IDs, the native nuclear labels and all markers from both the 4× story and full-resolution TIFF in Chromium. Live commands selected IDs 1 and 43175 and colored by CD8A. See browser.json and browser_native.json. Disk checksums for the generated images describe this run. OME UUIDs may differ across runs.
* This is agreement with a prior pipeline on one specimen. Neither field coordinates nor nuclei are manually established ground truth. The two separate 15-field groups warrant independent review of their relative placement.

## Repeat in a fresh work directory

Use the application environment, run from the application root and set APP and PYTHONPATH as below. Extract the companion Exemplar-002 demo archive. Point DEMO at its extracted Exemplar-002 folder. Allow at least 14 GB of free scratch space. The distributed v0.4 tables and positions are in the demo. Its labels.tif has the same label values as the original mask. Use a pristine demo copy.

```sh
export APP="$PWD" PYTHONPATH="$PWD"
export DEMO="/path/to/Exemplar-002"
export V="$APP/validation/v05"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir check05 && cd check05
cp -R "$DEMO/validation/Exemplar-002_v0.4.0" .
cp "$DEMO/labels.tif" Exemplar-002_v0.4.0/
python "$APP/get_example.py" exemplar-002
python "$V/fixture.py"
mkdir ../held-out-05 && mv exemplar-002 fixture-project ../held-out-05/
python "$APP/stitched.py" import base.ome.tif Import --mask Exemplar-002_v0.4.0/labels.tif --table Exemplar-002_v0.4.0/cycles_01-08.csv
python "$APP/workflow.py" append Import --new-cycles last2 --destination Extended
python "$APP/stitched.py" export Extended Combined.ome.tif
python "$V/compare.py"
python "$V/demo.py"
```

The validation run used the archived v0.4 renderer for fixture.py. The same raw rendering path is retained here. To reproduce that exact setup, temporarily point PYTHONPATH to the extracted v0.4 application folder just for fixture.py. compare.py writes validation.json and two CSVs. It checks source paths and compares exact pixel and mean values if Combined.ome.tif exists. The optional Playwright check requires the Python playwright package and installed Chromium. Run `python "$V/check_browser.py"` after demo.py. To test native output, create a native review from Extended in the app, then run the browser check again. The browser check opens the latest review of the active analysis.

## Separate Windows standalone check

[Windows build and test](https://github.com/jrlin1001/mosaic-prep/actions/runs/53080802396) · [Results](windows-results.json) · [Reproduction steps](../../BUILD.md)

The extracted Start Mosaic Prep.exe passed the two-cycle control on Windows Server 2025 x64. After removal of the cycle 9 acquisition, all 30 cycle 10 fields registered to its exported TIFF. The four existing planes were unchanged. All 70,256 means (8,782 connected regions × 8 channels) matched an independent reduction on the combined TIFF. Cellpose predicted 461 nuclei on a separate 512 × 512 crop. The application also prepared a Mosaic Data 1.8.1 review with an editable CSV copy. This test exercised the packaged application through its local HTTP interface. Interactive browser testing used Chromium on Linux.
