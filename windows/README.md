Mosaic Prep 1.9.0-dev | Windows x64 CPU edition

1. Extract the entire ZIP to a short local path, for example C:\Mosaic.
2. Double-click Start Mosaic Prep.exe. Keep its console open while using the local browser interface. Close it with Ctrl+C.
3. Choose Try synthetic demo, check an input path or browse to a slide. See app/WORKSPACE.md for the new controls. See app/README.md for the complete reference and https://jrlin1001.github.io/mosaic-prep/ for the tutorial.

4. Use Assemble > Background and Review > Image QC to review calibrated intensities. See app/QUALITY.md. Select Measure > Pin crop and Cell analysis to compare segmentation settings. See app/SEGMENTATION.md. The included Cellpose and watershed options can run offline. Mesmer and UnMICST require separate installations.

5. To add new acquisitions, open app/ADAPTIVE.md. See app/LOCAL.md for landmark corrections, app/LOSS.md for interpretation and app/BATCH.md for saved queues. The paired Orion template is in app/validation/v09/orion-pair.json. Copy it beside the images before editing the paths.

6. See app/BATCH_MANAGER.md for the slide queue, Excel import, templates and cohort QC. Use Batch with OrionDemo/batch.json from the separate synthetic Orion ZIP. See app/FOLLOWUP.md for reimaging, partial acquisitions and pairing IF with H&E or IHC.

This portable research build is unsigned. Verify the SHA-256 against the release. No separate Python, Java, Cellpose or Mosaic Data installation is required. Both model files are included. Choose CPU. Use a current 64-bit Windows PC with a modern browser. Use trusted local projects only and protect the local session URL.

The Python runtime, packages, model files and bundled viewer retain their respective notices and terms. See runtime/LICENSE.txt, the package metadata and licenses in runtime/Lib/site-packages, app/mosaic_data/NOTICE.md, and app/README.md. Sources include github.com/MouseLand/cellpose, github.com/labsyspharm/ashlar, github.com/peng-lab/BaSiCPy, github.com/jrlin1001/mosaic-data and github.com/jrlin1001/mosaic-viewer.

For a runtime check from Command Prompt run "Start Mosaic Prep.exe" --check
To download all ten Exemplar-002 cycles into a new directory, run runtime\python.exe -I app\get_example.py exemplar-002
For the smaller six-field Exemplar-001 sample run runtime\python.exe -I app\get_example.py --sample 001 exemplar-001
See app/QC.md and app/ORION.md for registration and prestitched workflows. The optional GPU setup is for a separate source installation. See app/GPU.md.
Allow several GB of disk space. Choose the downloaded folder from New assembly.
