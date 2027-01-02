Mosaic Prep 2.2.0-dev | Windows x64 with optional NVIDIA acceleration

Development build. See app/V22.md for General QC, automatic seam correction and multiscale export. CPU mode works offline. See app/ROTATION_EXPORTS.md for cycle rotation, full-resolution OME-TIFF and mask compression. The earlier Windows CUDA validation used a GeForce RTX 3060 with the 2.0.0 RC1 package. See https://jrlin1001.github.io/mosaic-prep/benchmark-v2.html#windows for test scope.

1. Extract the entire ZIP to a short local path, for example C:\Mosaic.
2. Double-click Start Mosaic Prep.exe. Keep its console open while using the local browser interface. Close it with Ctrl+C.
3. Choose Try synthetic demo, check an input path or browse to a slide. See app/WORKSPACE.md for the slide controls. See app/README.md for the complete reference and https://jrlin1001.github.io/mosaic-prep/ for the tutorial.

4. Use Assemble > Background and Review > Image QC to review calibrated intensities. See app/QUALITY.md. Select Measure > Pin crop and Cell analysis to compare segmentation settings. See app/SEGMENTATION.md. The included Cellpose and watershed options can run offline. Mesmer and UnMICST require separate installations.

5. To add new acquisitions, open app/ADAPTIVE.md. See app/LOCAL.md for landmark corrections, app/LOSS.md for interpretation and app/BATCH.md for saved queues. The paired Orion template is in app/validation/v09/orion-pair.json. Copy it beside the images before editing the paths.

6. Choose Batch > JSON manifest for a synthetic cohort. Download Batch24 or Quick50 from https://jrlin1001.github.io/mosaic-prep/#batch and extract it separately. Open Batch24/Inputs/pilot4.json for four fields, Batch24/Inputs/batch.json for 24 fields or Mosaic_Quick50/batch.json for 50 small images. Keep the slide settings from JSON, choose an empty output folder outside the dataset and select Check inputs > Start batch.

7. See app/BATCH_MANAGER.md for Excel import, templates, checkpoint recovery and cohort QC. Inspect automatic H&E fits before transfer. Use Revise to repeat selected slides or stages in a new folder. Look in Run monitor for resource use and estimated time and storage. See app/FOLLOWUP.md for reimaging, partial acquisitions and histology pairing.

This portable research build is unsigned. Verify the SHA-256 against the release. No separate Python, Java, Cellpose or Mosaic Data installation is required. Both model files are included. CPU works offline. Use a current 64-bit Windows PC with a modern browser. Use trusted local projects only and protect the local session URL.

The Python runtime, packages, model files and bundled viewer retain their respective notices and terms. See runtime/LICENSE.txt, the package metadata and licenses in runtime/Lib/site-packages, app/mosaic_data/NOTICE.md, and app/README.md. Sources include github.com/MouseLand/cellpose, github.com/labsyspharm/ashlar, github.com/peng-lab/BaSiCPy, github.com/jrlin1001/mosaic-data and github.com/jrlin1001/mosaic-viewer.

For a runtime check from Command Prompt run "Start Mosaic Prep.exe" --check
To download all ten Exemplar-002 cycles into a new directory, run runtime\python.exe -I app\get_example.py exemplar-002
For the smaller six-field Exemplar-001 sample run runtime\python.exe -I app\get_example.py --sample 001 exemplar-001
See app/QC.md and app/ORION.md for registration and prestitched workflows. Choose GPU setup in the toolbar to check NVIDIA support. The optional download requires about 12 GB of free space during setup. Restart the application after verification. To diagnose the installation run "Start Mosaic Prep.exe" --gpu-status. Use --device cpu to bypass the add-on. See app/GPU.md.
Allow several GB of disk space. Choose the downloaded folder from New assembly.
