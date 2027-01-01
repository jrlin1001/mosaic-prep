# Optional local segmentation in Mosaic Prep v1.2

Start with a test crop containing tissue. Inspect the labels over the image, especially at cell borders and tile seams. Record the model and weights used for each analysis. A configured model is available for selection, but only a successful run confirms that its dependencies and requested device work.

| Selection | Primary input | Secondary input | Output |
| --- | --- | --- | --- |
| Custom Cellpose 3 | First marker used in training | Optional second marker used in training | Cells or nuclei |
| Mesmer | Nuclear stain | Required membrane or cytoplasmic stain | Whole cells |
| UnMICST + S3Segmenter | Nuclear stain | None | Nuclei |

All three support the usual preview and whole-slide workflow. Expansion is reserved for the built-in nuclear Cellpose and watershed options. The external models need a calibrated pixel size in µm. Prep supplies each adapter corrected native intensities in channel order. Cellpose flow and cell probability thresholds apply to custom Cellpose only.

## Configure trusted local files

Set the variables in the environment that starts Prep, then restart it. Use absolute paths outside your image project. Paths and commands cannot be supplied by project files or batch jobs. An adapter runs as your local user with access to image windows and the local environment. Review it before enabling it. Prep never launches a shell. Use the model provider's terms and a source you trust for weights.

### Custom Cellpose 3

Set `MOSAIC_PREP_CUSTOM` to a Cellpose 3 model file, `MOSAIC_PREP_CUSTOM_SHA256` to its 64-character SHA-256 digest and `MOSAIC_PREP_CUSTOM_KIND` to `nuclei` or `cells` (default). Compare the digest with the provider's independently trusted value before loading weights. On Windows, use `Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\Models\my_model'` for the local file.

The built-in Cellpose path handles normalization, inference, tiling and merging. Prep checks that Cellpose loaded the configured file and verifies the weights before and after inference. No custom Python class is loaded from a project.

### Mesmer with DeepCell

The supplied `optional_models.py` doubles as a standalone [DeepCell Mesmer](https://deepcell.readthedocs.io/en/latest/app-gallery/mesmer.html) adapter. Install compatible DeepCell and TensorFlow dependencies in a separate environment and obtain an authorized, locally saved Mesmer Keras SavedModel. Point to the directory containing `saved_model.pb`. The adapter loads the model locally and passes the physical image resolution to Mesmer. It uses the whole-cell output. A weak membrane signal can cause labels to resemble nuclei. Verify the outputs on your own data.

For example, in Windows PowerShell, adjust the paths and start the app from the same session.

```powershell
$env:MOSAIC_PREP_MESMER = 'C:\Mosaic Prep\app\optional_models.py'
$env:MOSAIC_PREP_MESMER_PYTHON = 'C:\DeepCell\Scripts\python.exe'
$env:MOSAIC_PREP_MESMER_MODEL = 'C:\Models\Mesmer'
& 'C:\Mosaic Prep\Start Mosaic Prep.exe'
```

A separate trusted adapter following the protocol below may replace this script. No DeepCell runtime or weights are included in Prep.

### UnMICST + S3Segmenter

Set `MOSAIC_PREP_UNMICST` to a trusted adapter that invokes your installed UnMICST and S3Segmenter pipeline. Set `MOSAIC_PREP_UNMICST_PYTHON` for a Python adapter in a separate environment. The adapter must turn predicted probability maps into a single nuclear instance label plane. Raw model commands and probability maps cannot be passed directly. The included [Solo 1.5 adapter](UNMICST.md) uses an external CPU installation. Provide the upstream software and model weights locally.

## External adapter protocol 1

Prep starts one process per preview or full analysis, with a private temporary working directory. Native executables receive no arguments. Python scripts run with `-I -u` using the configured interpreter or the Prep interpreter. Use standard error for logs. Read requests until end of standard input, then exit successfully.

1. Read one line of JSON from standard input. Each line describes a single overlapping window. Window indices start at one. A typical request is shown below.
2. Read `input.npy` in the working directory using `numpy.load("input.npy", allow_pickle=False)`. The array is H × W × C, with one or two unsigned integer channels including the halo. Preserve the original grid and dimensions. The model may use internal scaling. Diameter and minimum area are provided as hints in pixels and pixels squared, respectively.
3. Write `labels.npy` as a single H × W nonnegative integer array, using zero for background and a distinct positive label per instance. Flush and close it before replying. Prep compacts sparse IDs and handles reconciliation across windows.
4. Print one flushed JSON line with the actual device, a version identifying the toolchain and a lowercase SHA-256 digest for the model weights. For multiple models, document your combined digest. The Mesmer example hashes the ordered concatenation of the loaded tensor bytes. Confirm the requested device or fail with a nonzero exit. Replies must arrive within 600 seconds and fit in 4,096 bytes.
5. Reuse the loaded model for the next window. Prep checks that the reported model identity stays constant. It applies the minimum size filter after merging all windows.

Example request

```json
{"protocol":1,"model":"mesmer","device":"cpu","pixel_size_um":0.5,"diameter_px":17,"min_size":15,"index":1,"shape_yxc":[512,512,2]}
```

Example reply with a placeholder digest

```json
{"version":"example-1","device":"cpu","weights_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
```

The result in `segmentation.json` includes the adapter and executable fingerprints, the reported model identity and device, input markers, window geometry, merge counts and the final mask digest. External device and weight metadata come from the adapter. Prep verifies the adapter files and output structure independently.

## Validation scope

Run `python -m unittest -v test_optional_models` from the source folder. The offline tests launch a stand-in process for both adapter protocols, check a label that crosses a window boundary, and reject invalid outputs and configuration. They do not establish segmentation accuracy for either external engine. In a separate CPU check, loading the same Cellpose nuclear weights through the custom and built-in paths produced byte-identical masks on 512 × 512 DNA crops of Exemplar-002 and the synthetic adaptive example. Those crops included 4 and 562 detected nuclei, respectively. Test any independently trained model before use.
