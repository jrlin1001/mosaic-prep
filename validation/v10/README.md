# Mosaic Prep 1.0.0 on MCMICRO Exemplar-002

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/main/notebooks/Mosaic_Prep_v1_Exemplar_002.ipynb) · [Notebook](../../notebooks/Mosaic_Prep_v1_Exemplar_002.ipynb) · [Measurements](summary.json) · [Per-channel comparison](markers.csv) · [Tutorial](https://jrlin1001.github.io/mosaic-prep/#gpu-v1)

On one Google Colab machine, registration, Cellpose and quantification together took **1,100.13 s on the CPU and 103.84 s on the T4** (10.59×). The comparison covers the complete 6,192 × 6,225 pixel slide, all ten acquisition cycles and 40 channels. Mask agreement measures reproducibility between devices. We did not compare either mask with manual annotations. All **40 Colab tests passed** without skips, including 15 hardware-dependent CUDA tests. The [Windows CPU build](https://github.com/jrlin1001/mosaic-prep/actions/runs/53098575108) and the [Linux synthetic append regression](https://github.com/jrlin1001/mosaic-prep/actions/runs/53098575113) also passed.

## Full-slide time on January 1, 2027

| Stage | CPU (s) | Tesla T4 (s) | CPU time / T4 time |
| --- | ---: | ---: | ---: |
| Register 270 fields | 40.8130 | 13.3774 | 3.05× |
| Segment nuclei | 984.7162 | 52.8907 | 18.62× |
| Measure 40 channels | 74.6020 | 37.5752 | 1.99× |
| Total | 1100.1312 | 103.8433 | 10.59× |

Each stage ran once per device on the same Colab VM with two visible Intel Xeon vCPUs at 2.00 GHz, a Tesla T4, Python 3.12.3, PyTorch 2.7.1+cu126 and Cellpose 3.1.1.3. Wall clocks include file I/O within each operation. The worker synchronized CUDA on both sides of each GPU timer. The total sums the three stages. These times exclude installation, downloads, creation of the shared cycle 1 reference, extra comparison runs, QC, story generation and final OME-TIFF export. Colab hardware, storage and cache state can affect the measurements. The timings describe this run and do not establish a general speedup.

## What changed between devices?

1. **Registration.** [Preparation](prepare.py) verified 31 public files against the [input checksums](../../exemplar-002-sha256.json). The four-channel reference used [cycle 1 geometry](../v02/geometry.json) and the supplied illumination profiles. The [benchmark](benchmark.py) appended nine raw cycles of 30 fields to that same OME-TIFF, first with OpenCV on CPU, then with batched normalized cross-correlation on CUDA. Both used three readers. The GPU ran 72 batches of up to 4 fields. Both devices registered all 270 fields directly. The largest coordinate difference was 0.00000455 pixel per axis. The maximum absolute correlation-score difference was 0.00000119. This test covers appending to a stitched reference. It excludes initial ASHLAR stitching and BaSiCPy fitting.
2. **Segmentation.** Segmentation ran on the T4 first, followed by the CPU. Each used the same nuclei model weights, DNA_1 channel, normalization limits, 17-pixel diameter, flow threshold 0.4, probability threshold 0 and minimum area 15 pixels. The 25 windows used 1,280-pixel cores and 64-pixel halos. The model logged 50 CUDA forward passes with up to 32 patches per pass and no memory retries. Cellpose identified 43,175 nuclei on CPU and 43,083 on the T4. Foreground Dice was 0.9937 and instance F1 was 0.9935. We counted 42,848 one-to-one pairs with intersection over union (IoU) strictly above 0.5. The median IoU within these pairs was 1.0000. Because label IDs are local to each mask, an ID alone cannot identify a matching cell across independent runs.
3. **Quantification.** The timed runs each used their own mask and virtual image. Timings include two readers, native-pixel rendering, nuclear area, centroid and mean intensity calculations, and CSV output. Detailed shape descriptors were off. CPU used NumPy. CUDA used groups of up to 4 markers and 64-bit integer sums. No full 40-channel TIFF was written.

## Did intensity measurements agree?

We repeated CUDA quantification using the CPU mask (34.912 s). Mask hashes, IDs, areas and centroids matched, so the comparison isolates differences introduced by registration, rendering or intensity calculation. Of 1,727,000 nuclear means, 1,649,409 (95.51%) matched exactly. Across all means the absolute difference averaged 0.000438 intensity units. The largest absolute difference was 0.115385 for DNA_6. The lowest channel-wise Pearson correlation was 0.9999999998 (A647_background).

To isolate the reduction step, the [independent control](check_reduction.py) reread the CUDA-rendered image in 1,024-row strips and recomputed each mean using NumPy weighted counts. With identical CUDA-rendered pixels and masks, NumPy reproduced all 1,727,000 GPU means exactly. See [reduction.json](reduction.json). The extra checks are excluded from the total.

## Reader and batch controls

The [control experiment](controls.py) tested four CUDA configurations on the same 60 fields from cycles 9 and 10. Each configuration warmed up once, then ran four times in rotating order. Each timed interval includes reads, template matching and position estimation. Prep cleared the virtual tile and correction caches between configurations. The operating system file cache was left intact.

| Fields per CUDA batch | Readers | Median (s) |
| ---: | ---: | ---: |
| 1 | 1 | 2.90168 |
| 1 | 2 | 2.12077 |
| 4 | 1 | 2.87326 |
| 4 | 2 | 2.33112 |

With four fields per batch, a second reader reduced median time by 18.9%. With two readers, increasing the batch from one field to four increased median time by 9.9%. All control runs matched all 60 fields directly. Maximum coordinate difference from the CPU was 0.00000250 pixel per axis. Rows in [controls.json](controls.json) give round, fields per batch, readers, seconds and maximum coordinate difference in pixels. These controlled timings use a subset and exclude project creation.

## Reproduce and audit

Open the notebook on a fresh Colab GPU runtime, select **Runtime → Run all**, and save the ZIP before releasing the runtime. No Drive mount is required. Use about 3.6 GiB for the inputs plus space for software and outputs. The isolated environment uses two Torch threads, one OpenCV thread and one thread per BLAS library. The notebook runs the GPU and CPU regression suites after the stage timers. To reproduce the timed quantification settings in the GUI, set **Measurement I/O workers** to 2 and clear **Include full MCQuant morphology**. The notebook ZIP includes per-field and per-channel CSVs.

The full comparison and reader controls used [61d9f2e](https://github.com/jrlin1001/mosaic-prep/tree/61d9f2e7bc0ad1006f371e0c07572cfb6a636f5f). The notebook now pins [15fd765](https://github.com/jrlin1001/mosaic-prep/tree/15fd76554b12e364af9ff5e507e2557db5d7b435), which adds the independent reduction and audit scripts with the same application and timing code.

The [summary](summary.json), [control timings](controls.json), [reduction results](reduction.json) and [channel table](markers.csv) were copied from the Colab output. All four files match the [SHA-256 hashes](SHA256SUMS) computed on the VM. The original ZIP download timed out, so per-field rows and execution logs are available by rerunning the notebook.

To check the recorded stage totals, speed ratios, mask overlap arithmetic and control order from the repository root, run

```sh
python -m validation.v10.check_results
python -m unittest -v validation.v10.test_benchmark
```

Pass the unzipped results directory to the first command to include checks of your own marker and field CSVs.
