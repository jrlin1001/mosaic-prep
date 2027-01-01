# UnMICST Solo and S3segmenter

The optional [unmicst_adapter.py](unmicst_adapter.py) connects one DNA channel to local UnMICST Solo 1.5 and S3segmenter installations on CPU. No upstream models, libraries or weights are bundled. The adapter has passed protocol and executable fixture tests. Its accuracy and runtime with real weights remain unverified.

## Configure the adapter

1. Obtain a trusted [UnMICST Solo checkout](https://github.com/HMS-IDAC/UnMicst/tree/3dff35498105fbafffa255c92bbe75c33865149c) with its toolbox and complete `models/nucleiDAPI1-5` directory. The upstream [Dockerfile](https://github.com/HMS-IDAC/UnMicst/blob/3dff35498105fbafffa255c92bbe75c33865149c/Dockerfile) identifies the checkpoint data file that completes the model. Use an isolated Python environment with the upstream dependencies, NumPy, tifffile and scikit-image.
2. Obtain the [S3segmenter checkout](https://github.com/HMS-IDAC/S3segmenter/tree/21c2931b64ac96a43b8aecb59ea2366876315506) and its own compatible Python environment. Keep its helper modules alongside the script.
3. Set the five absolute paths below in the session used to launch Prep. The examples use PowerShell. Keep scripts and models outside the project. Verify them independently before running, as the upstream loaders execute local code and deserialize model files.

```powershell
$env:MOSAIC_PREP_UNMICST = 'C:\Mosaic Prep\app\unmicst_adapter.py'
$env:MOSAIC_PREP_UNMICST_PYTHON = 'C:\SoloEnv\Scripts\python.exe'
$env:MOSAIC_PREP_SOLO_SCRIPT = 'C:\Models\UnMicst\UnMicst1-5.py'
$env:MOSAIC_PREP_S3_SCRIPT = 'C:\Models\S3segmenter\S3segmenter.py'
$env:MOSAIC_PREP_S3_PYTHON = 'C:\S3Env\Scripts\python.exe'
& 'C:\Mosaic Prep\Start Mosaic Prep.exe'
```

Select **CPU** and **UnMICST**. Confirm the calibrated pixel size, choose a DNA marker and preview a crop containing several nuclei. Inspect tissue borders and adjacent nuclei before running the full slide. Sparse crops can trigger errors in upstream filtering. A failed process stops the analysis.

## Processing and provenance

The adapter calls [Solo's UNet2D inference API](https://github.com/HMS-IDAC/UnMicst/blob/3dff35498105fbafffa255c92bbe75c33865149c/UnMicst1-5.py#L656-L711) once per probability class, retaining one CPU-only session across windows. It resamples to 0.65 µm/px, limits the resampled side to 4,096 pixels and restores the contour and nuclear maps to the native grid. Constant windows return zero labels.

Each remaining window runs the [S3segmenter CLI](https://github.com/HMS-IDAC/S3segmenter/blob/21c2931b64ac96a43b8aecb59ea2366876315506/S3segmenter.py#L369-L400) with one worker and plate mode to bypass tissue masking. It reads the full-resolution nuclear labels. S3 uses its default nuclear size filters and ignores the diameter hint. Prep applies the minimum size after stitching labels. Each S3 subprocess has 480 seconds within Prep's 600-second per-window timeout.

The [protocol](OPTIONAL_MODELS.md) version string records the SHA-256 of each tool's main Python script. The weights digest covers the concatenated bytes of `hp.data`, `datasetMean.data`, `datasetStDev.data`, `model.ckpt.index` and `model.ckpt.data-00000-of-00001`, in that order. Save both upstream revisions and environment specifications separately.

Run `python -m unittest -v test_unmicst_adapter` in the Prep source environment to repeat the fixture tests.
