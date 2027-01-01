# Registration review

Use the same repeated structural marker in both cycles, for example DNA 1 and DNA 10. Different antibodies can label different cells even when alignment is perfect.

1. Open an assembly and select a reference channel and a moving channel in **Registration QC**. Choose **Scan pair**.
2. Compare the two layers and inspect the flagged regions at native resolution. Check a second region with intact tissue before interpreting a displacement.
3. Preview a manual translation or choose **Suggest shift** to estimate one from the selected field or the whole moving acquisition. Positive X moves the moving layer right and positive Y moves it down. Offsets are in full-resolution pixels.
4. Select **Save as new project**. Review the alignment again before running segmentation and quantification. Generate new stories, image exports and Mosaic Data reviews from that revision.

The first acquisition defines the fixed canvas. The software can compare two channels in the same acquisition, but they share one geometry and cannot be moved independently. A correction shifts **all channels** of the selected raw field or acquisition. For a prestitched image the global translation moves the entire image. Use [local landmarks](LOCAL.md) to make a spatially varying correction across QC regions. Shifting the image can clip edges at the original canvas boundary.

## Reading the measurements

A scan writes a separate `Registration-*.csv` in the project folder. The CSV identifies the project metadata by SHA-256 and includes marker names, the device and the pixel size in micrometers. The table in the app numbers fields from one. CSV field IDs, channel indices and pixel coordinates start at zero. `x,y,w,h` describe the visible field or region. `sample` gives the central window measured in that rectangle as `[x, y, width, height]`. Raw tiles can overlap. A stitched or single-field acquisition is divided into at most 12 × 12 regions. Sampling is limited to 1,024 × 1,024 pixels per window, so a scan can miss a local defect.

| Column | Interpretation |
| --- | --- |
| `ncc` | Normalized cross-correlation at the current alignment. Values below 0.50 trigger review. |
| `peak` | Best normalized cross-correlation in the translation search. |
| `dx`, `dy`, `shift` | Suggested correction and its magnitude, in pixels. A residual above 2 pixels triggers review. |
| `loss` | Fraction of bright reference texture without nearby moving signal. Values above 0.25 trigger review. |
| `reliable` | Whether the window produced an accepted translation estimate. |
| `flag`, `reason` | Review prompt for an unreliable estimate, a threshold crossing, or an initially predicted field position when the project records its ID. |

**Interpret the loss column as a signal proxy.** The Proxy column in the table summarizes matching signal within each registration window. The separate [Tissue overlay](LOSS.md) uses local image structure and source coverage to assign support classes. The two readouts have different denominators. Differences in staining, contrast, focus, local deformation, missing coverage and tissue loss can all reduce matching signal. The thresholds are screening heuristics. A small residual measures local agreement and cannot establish absolute registration accuracy.

### Computation

Both images are filtered with the difference of two Gaussian blurs (σ = 1 and 5 pixels). CPU and CUDA compare a central moving template against the reference within ±20% of the smaller sample dimension, capped at ±64 pixels. OpenCV computes the CPU correlation map. On CUDA, PyTorch uses FFT correlation and summed-area tables for normalization. Both paths evaluate every integer displacement in the search window, then fit a parabola around the best peak to estimate fractional offsets.

A measurement is withheld for insufficient coverage (a side below 48 pixels), too little texture, an optimum at the search boundary, a weak peak (below 0.35 or worse than the current match), or an ambiguous match. To detect ambiguity, both paths exclude an 11 × 11 pixel square centered on the winning peak and reject the shift if any remaining score is within 0.025 of the maximum. Blank values in the CSV indicate unavailable measurements. The median residual includes reliable windows only. Very large shifts may require a new initial registration.

The loss calculation thresholds positive filtered contrast separately in each channel at 1.5 standard deviations. It counts reference-positive pixels lacking a moving-positive pixel within about 3 pixels in the central overlap. It uses the accepted correction rounded to the nearest pixel when available, otherwise the current alignment. Fewer than 32 reference-positive pixels leave the value blank.

Automatic translation uses the median X and Y correction from reliable windows, then recomputes the median from windows within 2 pixels of that first estimate. More than half the reliable windows must agree. For multiple windows at least two and at least one quarter of all windows must be reliable. A single selected tile needs one reliable measurement. A rotation, scale change or local warp needs a different correction.

### Revision history

A revision stores the edited positions, the parent path and metadata hash, the channels, scope, method and applied translation in `project.json`. It copies fitted illumination profiles and reuses the source image paths. The original project, masks and cell tables remain available. Prior reviews stay with the parent. By default the new revision has no analysis. In the app, use **Keep the fixed mask** only for a mask based on unaffected channels. With a current table, Prep then remeasures the adjusted acquisition and checks its registration and tissue support. Keep the source image files in place.

## Command line

For a project with DNA markers at global channel indices 0 and 36, scan first and then choose one correction. The destination must be a new folder. The command scans the corrected project after saving it.

```sh
python registration_qc.py project 0 36
python registration_qc.py project 0 36 --destination corrected --auto
python registration_qc.py project 0 36 --destination field-correction --field 2 --offset 1.5 -2
```

Pass `--device cpu` or `--device cuda` to override the project setting. Run `python -m unittest test_registration_qc test_accelerate` for file-backed tests and comparisons of full PyTorch score maps against OpenCV, including repeated patterns. These comparisons run on CPU and repeat on CUDA when available. See [GPU setup and checks](GPU.md).

## Browser validation

To repeat the review test, use a virtual Exemplar-001 project with six raw fields, ten cycles and DNA markers at indices 0 and 36. Install Playwright and Chromium in the environment that runs the test. The browser test uses a temporary copy of the assembly metadata, scans the first and last cycles, previews a field adjustment, introduces a known (+4, −3) pixel shift across the moving cycle and saves the suggested correction. It checks the flags before and after each edit and requires recovery within 0.5 pixels of the original positions. That comparison tests recovery from an imposed shift. It does not measure absolute accuracy against independent landmarks.

```sh
python validation/v07/ui.py path/to/virtual --screenshot registration.png
```

Use `--python` for a separate Mosaic Prep interpreter and `--chromium` for a local Chromium executable.
