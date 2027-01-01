# Building the Windows package with optional CUDA support

Run from a clean source checkout on a 64-bit Windows machine with Python 3.12. The build uses uv to obtain the portable CPython distribution and pinned package versions in windows/versions.txt. Zig compiles the console launcher. Allow at least 10 GB of free disk for building, extracting and testing.

```powershell
python -m pip install uv ziglang==0.13.0
python windows/build.py
Expand-Archive -LiteralPath dist/Mosaic-Prep-2.0.0-rc.1-Windows-x64.zip -DestinationPath dist/check
Set-Location 'dist/check/Mosaic Prep'
& '.\Start Mosaic Prep.exe' --check
.\runtime\python.exe -I -X utf8 -u app\validation\v05\windows_exemplar.py --cellpose
```

Run `".\Start Mosaic Prep.exe" --gpu-status` in the extracted application folder to record the selected device. The build bundles CPU PyTorch. The optional GPU runtime is installed per user through **GPU setup**. See [the Windows NVIDIA check](validation/v20/README.md).

The build expects an unused staging directory. For repeat builds pass a different directory with `--output`. It verifies the SHA-256 of the model files and Bio-Formats JAR before packaging. The ZIP has a standalone executable, private runtime, application, review interface, models and package notices. Leave its directory structure intact. The build creates a separate checksum file. Dependency downloads and the optional test dataset require an internet connection.

## What the test covers

The test downloads and checks seven files from MCMICRO Exemplar-002. It starts the extracted EXE with the browser suppressed and uses the same local HTTP endpoints as the GUI. It registers cycle 9 with ASHLAR and supplied illumination profiles, exports the stitched TIFF, removes the temporary cycle 9 acquisition, imports the TIFF with a deterministic label control and appends cycle 10. It then compares the first four channels, checks all per-region means against the combined TIFF and verifies the Mosaic Data handoff. The optional Cellpose test predicts nuclei in a separate 512 × 512 tissue crop. Its object count is independent of the threshold-based controls used for quantification.

The test writes exemplar.json. The [full ten-cycle validation](validation/v05/README.md) used a Linux source environment and the existing Cellpose nuclear labels. CPU results from a single specimen do not establish cross-scanner or clinical performance.

## Append regression for future Windows builds

The [Windows job](.github/workflows/windows.yml) verifies the [example ZIP](https://github.com/jrlin1001/mosaic-prep/releases/download/v0.9.0/Mosaic_Prep_Append_Demo.zip) against its [pinned SHA-256](validation/append_demo/Mosaic_Prep_Append_Demo.zip.sha256), then runs the extracted package on it. To repeat this check, download and extract the example to `D:\DemoInput`. From the newly built and extracted Mosaic Prep directory, use fresh output and report paths.

```powershell
.\runtime\python.exe -I -B -X utf8 app\validation\append_demo\run.py D:\DemoInput\AppendDemo D:\DemoResult --report D:\append-demo.json
```

The original v0.9.0 Windows ZIP predates this runner. Its GUI can process the dataset using the included batch manifest. Use the example's `check_run.py` to check an existing result.

Retain `append-demo.json` and `exemplar.json` in the Windows build artifact. The [publisher](.github/workflows/publish.yml) verifies the tested build and checks the [demo metrics](validation/append_demo/verify.jq) against the target version. When updating the application version, keep the demo download pinned to its original release. See [test details and tolerances](validation/append_demo/).

## Two-cycle Orion and H&E check

Run these commands from the extracted package directory. Use a clean output folder. The first check generates a synthetic example with known geometric transforms and measures registration and coordinate transfer. The second checks the example digest, extracts that same ZIP and drives **Start Mosaic Prep.exe** through its local interface. It tests both cycles, the linked H&E story, a native crop, the saved transform and exports. The regression simulates approval of the synthetic fit.

```powershell
.\runtime\python.exe -I -B -X utf8 app\validation\v16\orion_demo.py D:\OrionTest --report D:\orion-demo.json --package D:\Mosaic_Prep_Orion_Demo.zip
.\runtime\python.exe -I -B -X utf8 app\validation\v16\windows_orion.py D:\Mosaic_Prep_Orion_Demo.zip D:\orion-demo.json
```

Retain the resulting **orion-demo.json**, example ZIP and SHA-256 file with the Windows build. A synthetic check establishes behavior under the imposed transforms. Real two-cycle Orion scans with independent landmarks still require evaluation.

## Batch Manager regression

The [v1.9 batch checks](validation/v19/README.md) run the four-slide synthetic Orion cohort through the extracted Windows launcher, including a pilot, pause, resume and cohort QC exports.

The [dataset regression](validation/batch_datasets/) runs the [Batch24 and Quick50 examples](BATCH_MANAGER.md#run-a-downloadable-example) against the extracted application. Verify both ZIPs against their published checksums and extract them to a common directory containing `Batch24` and `Mosaic_Quick50`. Use a separate, fresh directory for results.

Keep `batch-manager.json`, `orion-cohort.json` and `batch-datasets.json` with the Windows archive. Check the recorded results against the known image counts, label measurements, imposed transforms, QC targets and stage reuse. The [release reports](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.0.0-rc.1) document the Windows checks.
