# Exemplar-002 · Mosaic Prep 0.4.0

The companion Exemplar-002 results archive contains the outputs below. Open the separate Mosaic_Prep_Exemplar-002_Comparison.html file for the visual comparison. Reproduction scripts are in the application archive under validation/v04.

## Files for review

- **labels.tif** is the native 6,192 × 6,225 uint32 nuclear mask. Zero is background. Each positive ID maps to a row in **cells.csv**.
- **cells.csv** contains 43,175 nuclear objects with 40 intensity columns and nine spatial and morphology columns plus CellID. The first 32 means were retained when the last two cycles were added. All values matched a fresh extraction using the same mask.
- **cycles_01-08.csv** contains the original 32 channels. Compare by CellID. **markers.csv** gives acquisition order. Nuclear measurements can miss membrane, extracellular and cytoplasmic labeling.
- **mcquant_ashlar.csv** is upstream MCQuant applied to stock ASHLAR pixels and the same mask. Use this table to compare renderers. The matched-pixel control using the new reducer on this same TIFF had a maximum numeric difference of 0.
- **measurements.json** and **segmentation.json** record the production settings and hashes. **comparison.json**, **crops.json** and **per_marker.csv** contain agreement and runtime measurements. **table_checksums.json** includes the additional independent runs. **upstream_positions_yx.json** lists reference positions for each field and cycle.
- Each **crop*.npz** contains 512 × 512 pixel DNA crops from both renderers, label arrays from matched independent Cellpose runs, and normalization limits. The centers are in crops.json. Coordinates are zero-based level-zero pixels, X to the right, Y down.

## Interpretation

The reference cycle has two groups of 15 fields. Inspect their relative placement before interpreting cross-group distances. The whole-slide mask is a Cellpose prediction. No manual labels were available. This is a comparison of individual ASHLAR and MCQuant stages with one shared mask. The complete Nextflow TMA workflow was not executed.

The public [MCMICRO](https://mcmicro.org/) Exemplar-002 acquisition was downloaded from its S3 bucket. The application includes get_example.py to fetch and verify it. The full ASHLAR reference file and raw acquisition are excluded to keep this package small.
