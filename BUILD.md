# Building the Windows CPU package

Run from a clean source checkout on a 64-bit Windows machine with Python 3.12. The build uses uv to obtain the portable CPython distribution and pinned package versions in windows/versions.txt. Zig compiles the console launcher. Allow at least 10 GB of free disk for building, extracting and testing.

```powershell
python -m pip install uv ziglang==0.13.0
python windows/build.py
Expand-Archive -LiteralPath dist/Mosaic-Prep-0.5.0-Windows-x64.zip -DestinationPath dist/check
Set-Location 'dist/check/Mosaic Prep'
& '.\Start Mosaic Prep.exe' --check
.\runtime\python.exe -I -X utf8 -u app\validation\v05\windows_exemplar.py --cellpose
```

The build expects an unused staging directory. For repeat builds pass a different directory with `--output`. It verifies the SHA-256 of the model files and Bio-Formats JAR before packaging. The ZIP has a standalone executable, private runtime, application, review interface, models and package notices. Leave its directory structure intact. The build creates a separate checksum file. Dependency downloads and the optional test dataset require an internet connection.

## What the test covers

The test downloads and checks seven files from MCMICRO Exemplar-002. It starts the extracted EXE with the browser suppressed and uses the same local HTTP endpoints as the GUI. It registers cycle 9 with ASHLAR and supplied illumination profiles, exports the stitched TIFF, removes the temporary cycle 9 acquisition, imports the TIFF with a deterministic label control and appends cycle 10. It then compares the first four channels, checks all per-region means against the combined TIFF and verifies the Mosaic Data handoff. The optional Cellpose test predicts nuclei in a separate 512 × 512 tissue crop. Its object count is independent of the threshold-based controls used for quantification.

The test writes exemplar.json. The [full ten-cycle validation](validation/v05/README.md) used a Linux source environment and the existing Cellpose nuclear labels. CPU results from a single specimen do not establish cross-scanner or clinical performance.
