# Cycle rotation and lossless TIFF export

Introduced in [Mosaic Prep 2.1.0](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.1.0). [Full ten-cycle RTX 3060 and T4 results](validation/v21/) · [Interactive walkthrough](https://jrlin1001.github.io/mosaic-prep/#rotation)

## Check rotation before correcting a cycle

1. Choose **Raw tiles** and load multi-cycle raw tiles. Select a repeated, structured marker such as DNA for registration.
2. Under **Cycle rotation**, keep **Check only** for the first pass. Review the estimated correction in degrees, motion in pixels at a tile corner and number of usable fields. Positive correction angles are counterclockwise. The first cycle remains fixed.
3. For a consistent rotation, build a new assembly with **Correct when confident**. Check registration across the center, edges and seams. Rotation interpolates intensities and can leave uncovered pixels near the outer boundary. Use **Off** to skip the check.

The check follows [Yu-An Chen’s ASHLAR rotation workflow](https://github.com/Yu-AnChen/ashlar/blob/1a36f981532cfdc712f0051fc41c9e9610e8829a/ashlar/rc/align_cycles.py). It uses the existing thumbnails to estimate coarse motion and rank fields by Laplacian energy. It tracks sparse features on up to seven detailed overlaps, fits a robust similarity transform and takes the median correction angle. Each overlap is limited to 1,024 pixels on its longest side for tracking. This avoids scoring every full-resolution field and computing a polar FFT for each selected pair.

Auto correction requires at least three agreeing fields, low dispersion and a correction under 5°. A reliable thumbnail estimate must agree within 0.2°. Motion below 0.1 pixel at a tile corner is negligible. Inconclusive estimates leave the normal translation alignment in place. Review the individual estimates in the moving cycle’s `alignment` entry in `project.json`.

For corrected cycles, Prep updates the field centers and refines translations with ASHLAR. It applies illumination correction in camera coordinates and combines rotation and subpixel translation in one interpolation when rendering. Rotation uses CPU OpenCV even with GPU acceleration enabled. The setting applies to raw tile registration and is inherited by compatible raw appends. It does not alter the stitched image or ROI import workflows. Open corrected projects with this branch because older readers do not apply the recorded angles.

## Save full-resolution images and masks

For multiscale TIFF and OME-Zarr, see the [2.2.0 export guide](V22.md#export-the-registered-image).

- **Share → Export image**. Select **OME-TIFF · full resolution**, choose compression and click **All channels · OME-TIFF**. Prep writes a tiled, single-resolution BigTIFF with all channels at native pixel size, independently of the HTML story settings. The same preset applies to a new native TIFF review in Mosaic Data.
- **Measure → Cell analysis**. Choose **Saved mask** for new segmentation runs. New interactive runs default to compact Deflate. In cell results, export another mask copy in any preset without changing the active labels or their checksum.
- **Batch Manager**. Choose rotation, saved mask compression and full-resolution OME-TIFF compression separately. Enable image export to write the TIFF. Existing recipes can keep their previous settings.

All four choices preserve pixel values and integer label IDs exactly. Fast uses Deflate level 1. Compact uses level 6 with horizontal prediction for intensity images only. LZW offers an alternative for other TIFF readers. Uncompressed masks support direct memory mapping. Compressed masks use tiled reads for overlays and temporary uncompressed disk space for whole-mask measurements. Allow space for the original and compressed files while saving.

### Command line

```sh
python project.py raw_dataset new_project fit --rotation check
python project.py raw_dataset corrected_project fit --rotation auto
python stitched.py export corrected_project slide.ome.tiff --compression fast
python workflow.py both corrected_project --model watershed --mask-compression compact
```

The command line defaults to rotation off, fast image compression and uncompressed masks. The available TIFF presets are `fast`, `compact`, `lzw` and `none`. For raw slides in a JSON batch manifest, set `options.rotation`, `ome` to `true`, `ome_compression` and `analysis.segmentation.mask_compression`.

## Exemplar-002 validation

On raw cycles 9 and 10 the estimated corner motion was 0.010 pixel. Check only returned exactly the same tile positions as Off. To test measurable rotations, we applied +0.02°, +0.10°, −0.50°, +1°, +2° and −3° to a 2,560 × 2,560 crop of cycle 9, added a translation and independent noise, then assembled nine overlapping fields per cycle. The largest absolute angle error was 0.00050° or less. At +1° the interior correlation increased from 0.7120 to 0.9989. The zero-rotation control triggered no correction. These are controlled perturbations of real tissue. They do not establish accuracy on naturally rotated acquisitions.

On seven preloaded 960 × 960 field pairs with an imposed +0.5° rotation, the median time across four CPU runs with two workers was 0.26 s for the new estimator and 4.21 s for Yu-An’s `register_angle` with smoothing sigma 1. Median corrections were −0.4999° and −0.4900° respectively. The implementations ran in separate Python environments on the same host. The timing covers angle refinement alone and excludes field selection, image reads, translation registration and export.

| Lossless preset | Full-resolution OME-TIFF, MB | Label TIFF, MB |
| --- | ---: | ---: |
| Uncompressed | 708.86 | 154.18 |
| Fast Deflate | 392.65 | 2.50 |
| Compact Deflate | 384.23 | 1.93 |
| LZW | 482.89 | 5.01 |

Image measurements used all eight channels from cycles 9 and 10 at 6,192 × 6,227 pixels, without illumination correction. The independent mask test used the 6,192 × 6,225 mask with 43,083 nuclei from the previous ten-cycle Colab run. All four presets matched the respective reference arrays after decoding. Sizes use decimal MB and include TIFF headers and padding. Results depend on tissue coverage and noise.

Run `python -m unittest -v test_rotation_storage` to exercise the synthetic rotation, confidence, export, mask, remeasurement and batch tests without downloading Exemplar-002.
