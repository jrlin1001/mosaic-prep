# Mosaic Prep 0.9 validation

The [measured results](results.json) describe the public MCMICRO Exemplar-002 sample with 30 fields per cycle. The experiment holds the reference nuclear mask constant for ten CyCIF cycles. It checks numerical consistency across a restart, the scope of a local edit and the relationship of tissue flags to the derived review table.

## Add cycles after analysis

The baseline used raw cycles 1–8 with the supplied illumination profiles. Prep reused the archived DNA_1 Cellpose nuclear mask from the [earlier experiment](../v07/README.md) after checking its SHA-256. The fixed mask contained 43,175 nuclei. We quantified the eight-cycle baseline, added cycle 9 and paused after the checkpoint. A fresh process verified the two completed stages, measured cycle 10 and created an eightfold-downsampled, three-channel story. A second restart verified and skipped all four stages.

| Operation | Channels reused | Channels measured | Median shift, px | Flagged fields | Possible loss, labels | Uncertain, labels |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Add cycle 9 | 32 | 4 | 0.121 | 28 | 220 | 1,768 |
| Add cycle 10 after restart | 36 | 4 | 0.281 | 15, 23, 28 | 233 | 2,543 |
| Adjust cycle 10 with 27 landmarks | 36 | 4 | 0.086 | 15, 23, 28 | 235 | 2,471 |

Before the adjustment, all **1,727,000 means** agreed exactly with a [single-pass virtual analysis](../v07/README.md) on the same mask, using round-trip float parsing. Cell IDs and morphology matched. Every eligible blank and retained value was checked against the original table and per-cycle cell flags. The derived review contained 1,812 blanks after cycle 10, four markers each for 220 and 233 candidate labels in the respective cycles. Counts from different rounds can include the same cell.

After correction, **1,554,300 earlier means** and all cycle-9 statuses were unchanged. Of 172,700 remeasured intensities, 172,040 changed. Median high-pass correlation rose from 0.8865 to 0.8890. The 1,536-pixel landmark radius was used on both prestitched and tiled examples. The residuals are in-sample measurements because landmark selection used the same windows. The method does not establish biological accuracy. All three flagged fields still warranted inspection. The net change of two candidate labels masks 92 changes of status across all categories.

The measurement stage took 10.49 s for cycle 9, 11.73 s for cycle 10 and 29.69 s for corrected cycle 10. These single CPU observations exclude checkpoint hashing, registration, tissue mapping, segmentation, story generation and export. Background load and cache state were uncontrolled.

A [second CPU run](repeat.json) from the same eight-cycle baseline used a new output directory after updating the incoming DNA channel selector. All recorded results matched except the stage timings, which were 11.47 s, 11.33 s and 25.49 s respectively. A separate browser run opened the nine-cycle parent, selected DNA_10, appended cycle 10, previewed and saved 27 suggested landmarks, and remeasured the moving cycle. The display and saved review agreed with the scripted run on the median residual, cell categories and 1,820 review blanks.

A separate 16-field synthetic test moved the DNA marker from the first to the third channel of a new panel. The selected channel yielded identical tile positions within 0.000001 px. An out-of-bounds selection failed before the revision was written.

## Reproduce the Exemplar-002 run

Use Linux, the source environment and the [v0.7 benchmark procedure](../v07/README.md) for Exemplar-002. Its working directory must contain the downloaded `source/`, a matching `analysis/` with segmentation metadata and labels, and `virtual.csv`. The archived mask has SHA-256 `0d03d8b09818af73c6dbaf43f154747cfe664d728709aa3a58b49bc5dc07458e`. Regenerating a mask can change the totals. Compare both workflows using the same mask. Start at the repository root, with writable space for project copies, raw data and a separate corrected project.

```sh
export APP="$PWD" PYTHONPATH="$PWD"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PREVIOUS="$APP/test-002"
mkdir adaptive-check && cd adaptive-check
python "$APP/validation/v09/prepare.py" "$PREVIOUS/source" "$PREVIOUS/analysis"
cp "$APP/validation/v09/exemplar.json" .
python "$APP/batch.py" exemplar.json queue --pause-after 2 >first.log
python "$APP/batch.py" - queue >resume.log
python "$APP/batch.py" - queue >recheck.log
python "$APP/validation/v09/verify.py" "$PREVIOUS/virtual.csv" --out results.json
```

Keep Python assertions enabled. The preparation step uses hard links when possible. Leave linked raw images untouched. The [verifier](verify.py) checks the stage logs, masks, geometry, per-cell flags and measurement tables. It creates a separate corrected project on first run and checks it on repeat runs. To try the same queue in the GUI, copy the manifest beside the prepared folders and use **Batch → JSON manifest** with an empty output folder.

## Controls and browser tests

From the repository root, run `python -m unittest discover -v`. On Linux with all three image fixtures present, 68 tests passed and 9 hardware CUDA tests were skipped. The offline tests cover blank, dimmed, clipped and shifted image regions, fixed-mask reuse, corrupted files, staged writes, isolated slide failures and an interrupted subprocess. For optional image checks, set the variables below to local paths before running the suite.

| Variable | Input |
| --- | --- |
| `MOSAIC_EXEMPLAR002`, `MOSAIC_BATCH_EXEMPLAR` | Ten-cycle virtual Exemplar-002 project |
| `MOSAIC_EXTENDED_PROJECT` | Stitched-reference [v0.5 Extended project](../v05/) |
| `ORION_SAMPLE` | [LSP19257](../../ORION.md), one acquisition |

With Playwright and Chromium installed, run `python validation/v09/ui.py adaptive-check/queue/Exemplar-002/append-002/project` from the repository root. Use `--python` to select the Prep interpreter and `--chromium` for a local browser. The test uses temporary copies. It checks the cycle report, live tissue layer, 27 suggested landmarks, manual changes and the Batch dialog across a pause and resume.

## Simulated Orion repeat

The [full-slide simulation](orion_control.py) uses a single [public LSP19257 scan](../../ORION.md). It builds a second OME-TIFF from the original Hoechst and Pan-CK channels with a known translation (11 px right and 7 px up), sinusoidal horizontal displacement (amplitude 1.8 px, period 5,500 px) and one 350 × 350 px blank square. The batch imports the original 19-channel image, appends the two simulated channels and checks repeated Hoechst signal. We use 25 automatically suggested landmarks from 32 regions and a radius of 1,536 px.

| [Measured control](orion_control.json) | Global alignment | With local correction |
| --- | ---: | ---: |
| Median position error against the imposed displacement | 0.991 px | 0.173 px |
| 95th percentile error | 2.588 px | 0.428 px |
| Flagged regions | 12 / 32 | 6 / 32 |
| Candidates inside the blanked area, central samples | 3,982 / 4,624 | 4,003 / 4,624 |
| Candidates away from the blanked area | 0 / 466,485 | 0 / 466,485 |

Position error compares the known coordinate mapping with the estimated inverse transform at 7,309 supported sites on a 32-pixel grid. Exclude a 256-pixel slide border, the blanked area and a 40-pixel band around its edge for position error. The signal-loss assessment uses the four-pixel sampling grid, excludes background and missing coverage, and ignores a 40-pixel band on both sides of the square boundary. Blank pixels model a complete disappearance of signal. The results cannot establish sensitivity to biological tissue loss or performance on independently scanned sections.

From the source root, after downloading the specified image and setting `ORION_SAMPLE`, run

```sh
PYTHONPATH="$PWD" python validation/v09/orion_control.py "$ORION_SAMPLE" --out simulation.json
```

## Windows x64

The [native Windows test](https://github.com/jrlin1001/mosaic-prep/actions/runs/53088748533) used the executable extracted from the CPU ZIP. It assembled Exemplar-002 cycle 9 into a stitched reference, removed the starting raw files and added cycle 10. The [results](windows-results.json) cover 30 direct matches, 70,256 independently computed means and an audit of the adaptive CSV. The 8,782 measurement controls were synthetic. The separate Cellpose test identified 461 nuclei in a 512 × 512 crop. The ten-cycle Linux comparison above used a different mask and reference.

## Two Orion acquisitions

A true paired acquisition of the same section was unavailable for this release. The [public Orion image](../../ORION.md) exercises import, pixel fidelity and queue recovery. The [local deformation test](../../LOCAL.md) uses one simulated repeat of a crop. Do not substitute adjacent sections or two different specimens for a second scan.

To test a real pair locally, copy [orion-pair.json](orion-pair.json) outside the repository beside both original OME-TIFFs. Set the first and second paths and their zero-based repeated nuclear channel indices. Keep these paths private. Check calibration, orientation and physical overlap before interpreting changes. Use **Batch → JSON manifest** or run the following commands in the source environment.

```sh
python batch.py /data/pair/orion-pair.json /data/pair/check
python batch.py - /data/pair/check
```

The queue creates an import and an adaptive append. Confirm both stages were reused on restart. Open the resulting project in **Registration QC**, inspect native-resolution crops in the center and periphery, identify coverage gaps and record suspected signal loss separately. Evaluate a local revision only if supported by repeated structures. Reserve a separate set of manually reviewed landmarks for independent accuracy estimates. This manifest omits segmentation. If a validated mask and unedited measurements are available, add `mask` and `table` to the reference options to check cell-level reuse.
