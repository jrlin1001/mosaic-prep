# Recovering known transformations of Orion CRC33_01

Both registration modes recovered all six imposed transformations of the public, previously registered H&E image. Mean residuals across a grid of 16 points ranged from **0.044 to 0.225 thumbnail pixels** in rigid mode and **0.059 to 0.305** in affine mode.

| Rotation | Zoom | Rigid mean error (px) | Affine mode mean error (px) |
| ---: | ---: | ---: | ---: |
| 0° | 1.00 | 0.072 | 0.136 |
| 15° | 1.06 | 0.058 | 0.059 |
| 44° | 0.93 | 0.068 | 0.212 |
| 90° | 1.00 | 0.044 | 0.144 |
| −12° | 0.73 | 0.225 | 0.305 |
| 180° | 1.00 | 0.073 | 0.133 |

## Reproduce the check

From the repository root, use the Mosaic Prep Python environment and run either command below. The first uses HTTP byte ranges to read only the required blocks of the two public OME-TIFFs. The second accepts previously extracted subimages.

```sh
python -m validation.v16.check --fetch --out replay.json
python -m validation.v16.check --folder ../work --out replay.json
```

The source images are large. The links below identify the original files, and the script avoids a full download.

- [Orion multiplex fluorescence, DNA channel](https://lin-2023-orion-crc.s3.amazonaws.com/data/CRC33_01/P37_S76_01_A24_C59qX_E15_20220302_235136_561323-zlib.ome.tiff) supplies the fixed image.
- [Registered RGB H&E](https://lin-2023-orion-crc.s3.amazonaws.com/data/CRC33_01/19510_C33_US_SCAN_OR_001__160715-2-registered.ome.tif) supplies the moving image.

For local replay, extract `tif.pages[0].pages[4].asarray()` from each file using tifffile. Save the 1,137 × 1,649 pixel arrays as `DNA.tif` (uint16) and `HE.tif` (uint8 RGB). Both paths verify the decoded pixels against the same SHA-256 digests. No image data are included here.

## What the check measures

The script resizes both images to 662 × 960, rotates and scales H&E around the image center, then shifts it 32 pixels right and 23 pixels up. It supplies the inverse zoom as the expected pixel-size ratio. Rigid fitting uses that ratio. Affine mode can select a similarity fit, as it did for 15° and −12°. [The recorded results](paired-results.json) include the selected model, inlier count, texture correlation, mean error and maximum error for each run.

For each point on a 4 × 4 grid, the script applies the imposed transform and then the fitted inverse. It measures the Euclidean distance back to the starting position in thumbnail pixels, including positions moved outside the cropped image. The script exits with an error if any run has mean error ≥1 pixel or texture correlation ≤0.32. These thresholds serve as regression checks for this example.

All 12 trials use the same pre-aligned image pair. The grid measures transform recovery. It provides no independent evidence of cell-level anatomical correspondence, accuracy on serial sections or IHC, or recovery of natural tissue deformation. The errors also do not establish the quality of the original registration.
