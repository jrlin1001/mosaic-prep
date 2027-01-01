# AppendDemo 1.0

[Download the example ZIP](https://github.com/jrlin1001/mosaic-prep/releases/download/v0.9.0/Mosaic_Prep_Append_Demo.zip) · [SHA-256](Mosaic_Prep_Append_Demo.zip.sha256) · [Interactive tutorial](https://jrlin1001.github.io/mosaic-prep/#append-demo) · [Regression runs](https://github.com/jrlin1001/mosaic-prep/actions/workflows/append-demo.yml)

Start with a stitched OME-TIFF whose original fields are unavailable. Add two acquisitions of the same simulated tissue. The example runs locally on CPU with an imported mask and needs no model download.

## Run the example

1. Extract the entire ZIP. Open `AppendDemo/Mosaic_Prep_Quickstart.html` for an offline preview.
2. In Mosaic Prep 0.9.0 or later, open **Batch** and choose a new output folder outside `AppendDemo`. Select **JSON manifest**, open `AppendDemo/batch.json` and click **Start batch**. Keep the inputs in place for the virtual project.
3. Open `Demo/append-002/project` in the output. Compare DNA_1 and DNA_3 in **Registration QC**. Select **Scan pair**, then **Tissue**. Look for the dark square near the center and check the flags in **Cycle report**.
4. Open `Demo/story/story.html` for the portable story. The combined 12-channel image is `Demo/ome/slide.ome.tif`.

For a quick check, open a terminal in the extracted `AppendDemo` folder. Substitute your batch output path. This check needs only Python 3.10 or later. On Windows you can use the bundled interpreter in `runtime`.

```sh
python check_run.py "PATH_TO_RESULTS"
```

See [the manual workflow](README.txt) for adding the two acquisitions separately.

## What was simulated

| Cycle | Inputs | Markers | Known shift in X, Y |
| --- | --- | --- | --- |
| 1 | Stitched slide, 2,780 nuclei and cell table | DNA_1, PanCK, CD45, CD31 | Reference |
| 2 | 20 unstitched fields, intact signal | DNA_2, CD3, CD8, Ki67 | +12, −8 px |
| 3 | 20 unstitched fields, local signal loss | DNA_3, CD20, CD68, SMA | −9, +11 px |

The slide measures 1,536 × 1,248 pixels at 0.5 µm per pixel. The new acquisitions each contain a 4 × 5 grid of 384-pixel fields with 25% overlap. The simulator blanks all four cycle 3 channels in a 224 × 224 pixel square. The [design](truth/design.json), [true tile positions](truth/positions.csv) and [native means](truth/means.csv) are independent of Prep's registration and resampling.

In the [0.9.0 CPU run](validated.txt), Prep flagged 84 of the 103 fully blank nuclei as loss candidates. The remaining 19 were uncertain. No other nuclei were called candidates. The review table blanks 336 marker values while the measured table retains them. This tests a known signal dropout. Real tissue loss requires inspection. The example does not evaluate Cellpose accuracy or establish sensitivity on real Orion or CyCIF acquisitions.

## Run the regression from source

From the repository root in a clean Python 3.12 environment, install the small CPU dependency set once. The test itself runs offline and cleans up its temporary directory.

```sh
python -m pip install -r validation/append_demo/requirements.txt
python -m unittest -v test_append_demo
```

To keep the full output and JSON report, use the extracted release data with the current checkout. Both destination paths must be new.

```sh
python -I validation/append_demo/run.py AppendDemo Results --report append-demo.json
```

| Check | Required result on this synthetic slide |
| --- | --- |
| Resume | Pause after import and cycle 2, reuse both stages, then skip all five stages on repeat. File hashes and modification times must stay unchanged. |
| Registration | 40 direct matches, each with correlation ≥ 0.20 and position error < 0.25 px. |
| Preservation | Original pixels, label mask, cell IDs and 11,120 original marker means remain unchanged. |
| Measurements | All 33,360 means agree exactly with independent calculations from the exported OME-TIFF. For each new channel the mean absolute error relative to mean native signal must stay below 0.5% and the largest absolute error below 256 intensity units. |
| Signal loss | No candidate in cycle 2. At least 95% of the 71 core nuclei and 75% of all 103 fully blank nuclei flagged in cycle 3, with zero false candidates. Review blanks must match the affected channels. |
| Export | Check ordered channels, pixel size, TIFF dimensions and story metadata. |
| Negative control | The unit test changes one original PanCK value and recomputes its table checksum. The independent checker must still reject it. |

## Maintenance

The [Linux test](../../.github/workflows/append-demo.yml) regenerates the numeric inputs for pull requests and pushes to main. It checks the fixed design and positions, allowing at most one intensity unit of CPU rounding variation per simulated mean. The [Windows build](../../.github/workflows/windows.yml) runs the pinned release ZIP with the extracted application's own Python. The [publication workflow](../../.github/workflows/publish.yml) checks its report alongside Exemplar-002. Keep the original ZIP and checksum fixed for future app releases.

To build a new example locally, run `python -I validation/append_demo/package.py DemoBuild` with a new output directory. This generates the data and preview, builds the archive and tests a fresh extraction. Publish changed datasets under a new fixture version with reviewed ground truth and a new checksum.
