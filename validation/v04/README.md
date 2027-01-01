# Reproduce the v0.4 experiment

The comparison runs the ASHLAR and MCQuant components used in [MCMICRO](https://github.com/labsyspharm/mcmicro). The upstream [quantification workflow](https://github.com/labsyspharm/mcmicro/blob/master/modules/quantification.nf) calls MCQuant with a registered image, marker list and label mask. We hold the label mask fixed to isolate the image renderer and feature calculations. This is a component benchmark. It excludes the Nextflow container execution, Coreograph TMA dearraying, UnMICST, S3segmenter, downstream filtering and de novo illumination fitting. Exemplar-002's published params.yml specifies TMA processing. The whole-slide experiment here retains a common coordinate system for all cores.

## Inputs and setup

Use an empty working directory, Python 3.12 and the Mosaic Prep environment. Allow at least 12 GB for the inputs, reference TIFF, snapshots and temporary files. The split input folders use hard links where supported. Python, Java, local storage, thread configuration, BLAS and page cache affect timings. A full CPU run can take tens of minutes. Do not run with Python optimization flags that disable assertions.

On Linux, from the application directory after setup, run the following. For Windows use the same file paths and set PYTHONPATH in the shell to the application folder. The comparison also installs h5py for upstream MCQuant. The reference downloader obtains source files from the upstream GitHub repository, validates their blob identities and puts them in reference/mcquant. Review the source before executing.

```sh
. .venv/bin/activate
export APP="$PWD"
export PYTHONPATH="$APP"
export MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=4
python -m pip install h5py==3.16.0
mkdir experiment
cd experiment
V="$APP/validation/v04"
python "$APP/get_example.py" exemplar-002
python "$V/prepare.py"
python "$V/reference.py"
python "$APP/project.py" first8 eight supplied
python "$APP/workflow.py" append eight --new-cycles last2 --destination appended
python "$APP/project.py" exemplar-002 ten supplied
python "$APP/segment.py" eight eight/analysis
python "$V/stock.py" exemplar-002 stock
python "$V/crops.py" run
python "$V/benchmark.py" run
python "$V/benchmark.py" summary
python "$V/crops.py" summary
python "$V/report.py"
```

The HTML report uses report_template.html in this directory. It embeds raw DNA crops and their matched label arrays. Results from the recorded run are supplied alongside this code. Exact detection counts can change across hardware or numerical libraries.

## Interpretation

- Registration uses the same adapter, raw DNA reference, 30 µm displacement bound, filter sigma 1 and supplied correction profiles. stock.py uses upstream EdgeAligner, LayerAligner and Mosaic.assemble_channel to write a nonpyramidal, uncompressed OME-BigTIFF. There is no full stitched TIFF in the normal Prep path.
- The first test appends two cycles to the eight-cycle geometry before measurements. A second test appends after quantification using an unchanged mask and just eight new channels. The fresh full run reuses the mask to isolate measurement consistency. It does not test resegmenting at a later time.
- The matched-pixel control compares upstream MCQuant to the new grouped reducer on the same ASHLAR TIFF and mask with default geometry. The virtual comparison includes different resampling and overlap rendering. Correlation alone cannot establish equivalence. Inspect per-marker error and the images.
- The four crop comparisons apply the same Cellpose settings and normalization independently to matched DNA pixels. The second comparison holds the virtual image fixed and changes the field of view and window context. These are technical agreement checks without manually annotated ground truth.
- The timing harness launches five sequential processes, measures process wall time including imports, and samples RSS every 50 ms. RSS includes memory-mapped pages. The virtual run reads source tiles and performs on-demand resampling. The upstream MCQuant run starts with a full materialized TIFF. Only the paired same-TIFF measurements isolate the extraction stage. Single-run numbers are not guaranteed performance improvements.

## Recorded results

The 6,192 × 6,225 native assembly yielded 43,175 nuclei with 1,727,000 marker measurements. The first eight cycles were segmented once. The incremental table after two additional cycles matched the fresh ten-cycle extraction byte for byte. All former CSV values and the mask were unchanged. Cellpose CPU processing took 795.01 s including a 1.31 s final seam-fragment pass, which removed 26 objects under 15 pixels. This pass was applied after inference and before quantification in the recorded run and is integrated into the distributed segmenter.

| Operation | Elapsed seconds | Peak RSS (MiB) |
|---|---:|---:|
| Initial 32 channels including geometry | 77.61 | 897.0 |
| Append 2 cycles with 8 additional measurements | 31.40 | 1184.2 |
| Prep from virtual pixels, 40 channels | 83.81 | 962.9 |
| Original MCQuant from ASHLAR TIFF | 133.49 | 507.2 |
| New reducer on the identical ASHLAR TIFF | 57.05 | 3354.9 |

Both extractors returned identical numeric results on the same ASHLAR image and mask. The matched-TIFF control uses a memory map and therefore has a high resident set. Virtual extraction also corrects and blends fields as needed. The renderer comparison yielded a median per-marker Pearson correlation of 0.999959 and a median relative mean absolute error of 0.275%. Matched Cellpose runs on four native crops had instance F1 scores of 0.961–0.992 between renderers and 0.938–0.955 for the independent virtual crop versus the full mask. These are technical agreement tests, with no manual labels.

Full upstream ASHLAR registration and TIFF materialization took 480.04 s, including 98.55 s for registration. Prep registered ten cycles in 53.96 s and skipped the 3,083,630,182-byte intermediate. Both produced the same 300 field positions. Relative placement across the two disconnected reference groups remains uncertain. These times overlapped other tasks on the same host and should not be used for a whole-pipeline speedup claim.

Four automated v0.4 unit tests passed. The GUI control processed a two-cycle synthetic slide with 1,355 nuclei. All original cell values survived the append. The separate Cyto3 two-channel preview, mask download, CSV download and story export were also exercised on the synthetic data. To repeat the synthetic nuclei check, run control.py with the application on PYTHONPATH. Windows and GPU runs have not been tested.
