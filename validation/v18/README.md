# Slide workspace validation

The browser tests launch a local Prep server and use copies of saved projects. The inputs stay at their existing locations. These checks cover the UI and preservation of the processing outputs. Counts describe the fixtures and do not establish biological ground truth.

## CPU and Chromium checks

| Project | Exercise | Observation |
| --- | --- | --- |
| Synthetic Orion, two IF cycles with H&E | Reopen a fit, switch original/aligned, move the divider, pan and zoom, reload a saved marker group, preview watershed and open a Mosaic Data review | 8 channels, 4 image QC windows per marker and 679 objects transferred. The aligned image was identical after switching back. |
| Exemplar-002 adaptive project, cycles 8–10 | Load saved QC for the two adjacent pairs, inspect a possible loss region and save notes | 60 field comparisons, 0 registration flags. One accept and one revisit decision persisted. |
| Exemplar-002 complete project, cycles 1–10 | Scan nine repeated DNA pairs relative to cycle 1 and inspect the flag queue | 40 channels, 270 field comparisons and 11 flags for visual review. These are field comparisons, not 270 distinct locations. |
| Synthetic positive control | Apply a known 6 px displacement to the second Orion acquisition | The registration queue flagged the field and reported a 6.000 px residual. Reviewer decisions did not erase the flag. |

The complete project and adaptive project use different reference cycles and compare different pairs. A registration flag is a prompt for visual review. A residual can reflect missing signal, poor correlation or local misregistration. A tissue warning can occur even with successful registration.

The browser driver checks project metadata, the analysis pointer, label TIFFs, measured CSVs and the adaptive review CSV when present. All fingerprints were unchanged. The review journal, channel groups, scan records and exported review are separate files. The suite also checks that the 390, 1024, 1280 and 1366 pixel layouts have no horizontal page overflow.

## Repeat the tests

Use the Prep Python environment. The browser regression also needs Playwright and a Chromium installation. Neither is an application dependency.

```sh
python -m unittest -v test_importdesk test_pairview test_desk
python -m pip install playwright
python -m playwright install chromium
```

Prepare these projects once.

1. Download and extract the [synthetic Orion example](https://github.com/jrlin1001/mosaic-prep/releases/download/v1.6.0/Mosaic_Prep_Orion_Demo.zip). Run its batch manifest. Open the appended project and fit the same-section H&E against DNA_1. Use this project for `--orion`.
2. For the optional three-cycle project, follow [the adaptive check](../v15/README.md) and use the resulting `10` project for `--exemplar`.
3. For the optional ten-cycle check, prepare the [full sample](../../README.md) and run `python project.py /data/exemplar-002 /data/full supplied --workers 2`. Use this project for `--full`.

```sh
python validation/v18/check_ui.py --orion /data/output/OrionDemo/append-001/project --exemplar /data/validation-15/10 --full /data/full
```

Use `--python` for a separate Prep interpreter and `--chrome` for an existing Chromium executable. The optional `--snaps` directory will contain screenshots of the selected datasets. The positive control is a separate manual check. Use an independent synthetic two-cycle copy, apply a 6 px translation to the moving acquisition in Registration QC, save a new revision and rescan it from Review.

The Linux CPU suite ran with `MOSAIC_EXEMPLAR002` set to the complete project. Of 185 discovered tests, 166 passed, including a v1.6 checkpoint resume test. Fifteen CUDA checks and four optional external-fixture checks were skipped. No CUDA performance or native Windows runtime results are inferred from the browser checks.

## Packaged Windows check

The [Windows workflow](../../.github/workflows/windows.yml) verifies the original 31 Exemplar-002 files, tests the append of cycle 10 to a stitched cycle 9 image, and runs the two-cycle Orion and H&E ZIP through the extracted executable. A separate browser check starts the same executable and builds all ten cycles from the raw sample in the interface. It saves the queue, reopens it, and verifies that the measurements remain intact. The automated H&E and cell-mapping checks use synthetic data.

From the extracted folder, after generating the [Orion fixture](../../BUILD.md) and installing Playwright and Chromium in a separate test interpreter, run the command below. Use the original sample folder containing raw, illumination and markers.csv.

```powershell
python -X utf8 app\validation\v18\check_ui.py --standalone --orion D:\OrionResult\second --sample D:\exemplar-002 --report workspace.json
```

The [Windows workspace results](https://github.com/jrlin1001/mosaic-prep/releases/download/v1.8.0/workspace.json) are separate from the Linux observations above.
