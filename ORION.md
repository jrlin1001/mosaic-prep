# Prestitched Orion images in Mosaic Prep 0.7

A lab can start with a fluorescence image exported from Orion, even when the original microscope fields are unavailable. Mosaic Prep stores paths and transformations in the project. The TIFFs stay in place. Keep them available at their original paths.

## Open an image

1. Choose **Open stitched / Orion**. Use **File** for a multichannel OME-TIFF or **Folder** for a set of registered, single-channel TIFFs.
2. Select **Inspect**. Check the slide dimensions, pixel spacing and reference marker. The importer suggests a nuclear stain when it recognizes one. If the file lacks physical calibration, enter the calibrated pixel size in micrometres.
3. Review **Channel names**. For example, **Use marker names** shortens `03_CD31_ArgoFluor515` to `CD31`. The acquisition names remain in the project metadata. If importing an existing measurements table, use its exact column names.
4. Optionally attach an integer label mask on the same full-resolution canvas. Label 0 is background and positive IDs must run from 1 through N. Attach an existing measurements table only with its original mask.
5. Choose **Create project**. Review individual channels before segmentation, measurement, story generation or exchange with Mosaic Data.

For an OME file with several scenes, the importer selects the largest compatible fluorescence series. If the largest scenes tie, enter the desired **Series index** starting from zero. RGB thumbnails are ignored. Source channels must be single-plane, top-left oriented, unsigned 8- or 16-bit grayscale. The supported layouts are YX and OME CYX, including pyramids. Export a single plane per channel for Z stacks or time series. The current reader requires self-contained TIFFs.

Use a dedicated channel folder with exactly one file per channel. Files are ordered naturally, so `channel_2.tif` precedes `channel_10.tif`. Each must use the same dimensions, bit depth, series index and physical calibration. An optional `markers.csv` in that folder supplies one `marker_name` per row. Including `filename` also checks that row order matches the TIFFs.

```csv
filename,marker_name
channel_2.tif,Hoechst
channel_10.tif,CD31
```

## Add a later acquisition

Choose **Append cycles** and **Append stitched / Orion image**. Select the marker shared with the reference, for example Hoechst in both acquisitions. Match the original pixel spacing, orientation and bit depth. If calibration is missing, the project adopts the reference pixel size and records a warning. Verify the scanner settings before proceeding.

Automatic alignment estimates one translation for the entire incoming acquisition. It uses a matching pyramid level when available, otherwise reads the anchor in blocks. A coarse FFT estimate is refined in up to nine regions of the overlap, sampling tissue with local contrast. The registration record contains coordinates and signed normalized cross-correlations of native-resolution windows. A weak automatic match, including a median correlation below 0.20, stops the append. This threshold is a heuristic. Inspect **Registration QC** at several tissue landmarks before using measurements.

With a known offset, select **Use a known translation**. A positive X shifts the incoming image right. A positive Y shifts it down. Enter zero in both boxes for images that already share their pixel coordinates. Manual placement bypasses automatic acceptance and adds a warning. Integer shifts preserve the sampled intensities. Fractional shifts use bilinear interpolation. The reference canvas stays fixed, clipping outside pixels and filling uncovered areas with zero. Check coverage before comparing cells near the edges.

Each append creates a separate revision. Reusing a mask keeps the original cell IDs and measures the added channels. After the initial translation, review the [tissue map](LOSS.md) and use [local landmarks](LOCAL.md) for limited, smooth residual shifts. Large rotations, changes of scale and severe deformation can require external registration. Missing tissue cannot be reconstructed. Spectral unmixing remains upstream of Prep. [Check two independent acquisitions locally](validation/v09/README.md#two-orion-acquisitions).

## Command line

Run from the source directory with the Mosaic Prep environment active. Channel indices and series indices start at zero. The CLI uses **Y then X** for `--offset-yx`.

```sh
python stitched.py import slide.ome.tiff Project --device cpu
python workflow.py append Project --stitched-input --new-cycles cycle2.ome.tiff --moving-anchor 0 --destination Project2
python workflow.py append Project2 --stitched-input --new-cycles aligned_channels --offset-yx 0 0 --destination Project3
python stitched.py export Project3 combined.ome.tif
```

The Python interface also accepts an explicitly ordered list of single-channel file paths. A CUDA-enabled PyTorch installation and a compatible NVIDIA GPU are required for `--device cuda`. CUDA can accelerate the FFT registration step. TIFF decoding, local filtering and stitched block interpolation run on the CPU.

## Verification with public Orion data

The [Laboratory of Systems Pharmacology data repository](https://github.com/labsyspharm/Christensen-Wala-PI3K-PD1) describes the public RareCyte Orion collection. The test uses [LSP19257](https://lsp-public-data.s3.amazonaws.com/wala-christensen-2026-pik3ca-crc/orion/LSP19257_2024-01-13-12-41_Jerry_p54_Artemis4_LZW_000481.ome.tiff), a 1,061,592,783-byte LZW-compressed OME-TIFF. The image is downloaded separately. The following commands reproduce the check on Linux.

```sh
mkdir -p ../oriontest
export ORION_SAMPLE=../oriontest/LSP19257.ome.tiff
curl --fail --location --output "$ORION_SAMPLE" https://lsp-public-data.s3.amazonaws.com/wala-christensen-2026-pik3ca-crc/orion/LSP19257_2024-01-13-12-41_Jerry_p54_Artemis4_LZW_000481.ome.tiff
echo "cbbbbe653ed04d8b32f54dbc30556544cab1a523eb947b5d31cf01b94acdaf33  $ORION_SAMPLE" | sha256sum --check
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m unittest -v test_orion test_v05
```

All 12 tests passed on Linux with Python 3.12.16, CPU PyTorch 2.7.1, tifffile 2024.9.20, imagecodecs 2024.9.22 and Zarr 2.18.7. Without `ORION_SAMPLE`, the public slide check is skipped.

| Check | Observed result |
| --- | --- |
| Public image metadata | 3,885 × 7,670 pixels, 19 channels, 16-bit, 0.325 µm/pixel, four pyramid levels |
| Full-resolution virtual reads versus full TIFF page decoding with tifffile | 566,161,050 of 566,161,050 intensity values matched exactly |
| Known-shift control from Hoechst and Pan-CK on the same slide | Recovered Y +13, X −21 pixels exactly. Median correlation 1.000 across nine windows |
| Two added channels including zero-filled margins | 59,595,900 of 59,595,900 values matched the shifted reference |
| Separate sparse synthetic subpixel control | Recovered Y +5.50, X −10.20 pixels for a target of Y +5.50, X −10.25 pixels |
| Synthetic sequence of stitched, stitched, raw and stitched acquisitions | Initial mask and measurements preserved. Repeated DNA measurements matched the originals |

The shifted control simulates another cycle by translating two original channels up 13 pixels and right 21 pixels with zero fill. The expected correction reverses that shift. These tests establish sample fidelity and controlled translation recovery on CPU. Validation across independent acquisitions, different tissue distortions, scanner versions and CUDA hardware remains open.
