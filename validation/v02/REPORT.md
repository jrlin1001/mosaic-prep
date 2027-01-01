# Exemplar-002 validation

The full MCMICRO Exemplar-002 sample was processed on a Linux CPU host with Python 3.12, ASHLAR 1.20.0, BaSiCPy 2.0.0 and PyTorch 2.7.1 CPU. Each of ten cycles contained 30 fields of 1,280 × 1,080 pixels and four uint16 channels per field. The 300 fields contributed 1,200 planes to a 6,192 × 6,225 pixel virtual assembly with 40 channels. Pixel spacing was approximately 0.65 µm. See results.json for settings, output dimensions and contrast limits, and geometry.json for the field positions.

## Registration requires review

The maximum shift materially affected this example. With 15 µm, ASHLAR retained 1 of 49 candidate edges and returned 29 groups. At 30 µm, the selected setting, ASHLAR retained 41 edges and returned **two groups of 15 reference fields**. No accepted edge connects the groups. Their relative placement depends on the positional model. Inspect both groups and the gap before interpreting distances across the slide. Later cycles reported zero predicted positions among 270 fields. This does not establish anatomical accuracy.

| Check | Observed result |
|---|---|
| Upstream ASHLAR versus Prep with the same input reader, reference index, filter and maximum shift | Maximum absolute position difference of 0 px over all 300 placements |
| Supplied flat and dark profiles | All 40 channels loaded. First corrected DNA tile matched the direct correction and bilinear interpolation calculation |
| Fresh BaSiCPy on 16 sampled fields per channel | 40 of 40 flat-field fits reported convergence. First corrected DNA tile matched the direct calculation |
| Split regions and 4× box means | 12 of 12 checks per correction mode matched exactly, across three channels and four locations |
| Export from supplied profiles | 40 channels, 1,548 × 1,557 px, three pyramid levels, 840 PNG tiles and 13 panels |
| Full story round trip | All 96,409,440 highest-resolution display pixels matched the virtual reader after the same display transformation |
| Additional ten-channel story | All 24,102,360 highest-resolution display pixels matched |
| Browser | Chromium rendered the offline HTML and reached panel 13 with networking disabled |
| Local GUI | Imported Exemplar-002, built a project, inspected tile outlines and a native crop, toggled correction, exported four markers and reopened the project |
| Synthetic control | Recovered the known second-cycle offset of +5 rows and −7 columns. All 2,768,896 four-channel display pixels matched |

## Single-run timings

The supplied-profile project took 42.34 s, the fresh-fit project took 74.44 s, and the 40-channel HTML export took 100.63 s. These are separate wall-clock observations on one shared CPU host with four configured workers. Initial downloads and setup are excluded. The HTML is 86,407,745 bytes. No fully stitched OME-TIFF was created.

These checks establish software consistency on this acquisition. The position comparison shares a metadata adapter. The virtual renderer uses its own feathering and interpolation. No comparison to a ground-truth stitched image, validation of biological intensity accuracy, GPU benchmark or Windows execution was performed.
