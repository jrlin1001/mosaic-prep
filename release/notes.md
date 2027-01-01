### Get started

Download **Mosaic-Prep-0.5.0-Windows-x64.zip**, extract the whole archive to a short local path, and double-click **Start Mosaic Prep.exe**. Leave the console open while using the browser interface. This unsigned CPU preview includes Python, Java, the Cellpose nuclei and cyto3 models, ASHLAR, BaSiCPy and Mosaic Data 1.8.1.

[Interactive tutorial](https://jrlin1001.github.io/mosaic-prep/) · [Mosaic suite](https://jrlin1001.github.io/mosaic/) · [Validation methods](https://github.com/jrlin1001/mosaic-prep/tree/main/validation/v05)

### What's included

- Stitch and register multiplex images from raw fields. Inspect the virtual assembly and generate an offline Mosaic story.
- Append cycles to an existing stitched OME-TIFF without the original acquisition tiles. Keep the same canvas and optionally retain the existing mask and measurements.
- Segment and quantify cells, review cell tables alongside images in Mosaic Data and export a full-resolution OME-TIFF.

### Verification

The release archive was extracted and its launcher tested on a GitHub-hosted Windows runner using MCMICRO Exemplar-002 cycles 9 and 10. The accompanying JSON distinguishes a Cellpose crop from the deterministic regions used for exact intensity checks. The full 10-cycle comparison used the Python source on Linux. Check alignment and tissue retention before reusing labels. For research use.
