# Mosaic Prep 2.0 validation

[Stable downloads and Windows reports](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.0.0) · [T4 results on the beta engine](colab-t4/) · [Repeat the full comparison in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.0.0/notebooks/Mosaic_Prep_v2_Benchmark.ipynb)

The Windows CPU checks cover the extracted executable, demo workflows and CPU fallback. The Linux GPU tests below cover registration, segmentation and quantification. The [Windows RC1 check on a GeForce RTX 3060](windows-rtx3060/) exercised the bundled launcher, CUDA Cellpose inference, measurement and both complete queues.

## Earlier beta runs

The [Windows build](https://github.com/jrlin1001/mosaic-prep/actions/runs/53162447860), [two add-on checks](https://github.com/jrlin1001/mosaic-prep/actions/runs/53161968176) and [Linux queue runs](https://github.com/jrlin1001/mosaic-prep/actions/runs/53162447839) check different parts of the system. The Windows runners have no physical GPU. Both official Windows wheels were downloaded, verified and imported separately on CPU hosts. The launcher selected CPU when CUDA could not initialize.

## Run on an NVIDIA Windows workstation

1. Extract Windows 2.0.0. Open **GPU setup**, choose the optional download and restart after verification.
2. Extract [the matching 2.0.0 source](https://github.com/jrlin1001/mosaic-prep/archive/refs/tags/v2.0.0.zip) to a separate folder. The checkout contains the validation scripts and both synthetic cohorts.
3. In Command Prompt, from the extracted folder containing **Start Mosaic Prep.exe**, replace the first path below with the path to the checkout. Use a fresh result folder.

~~~bat
runtime\python.exe -I -u "C:\prep-source\validation\v20\windows_gpu.py" D:\prep-gpu-test
~~~

This check first calls the actual Windows launcher's **--gpu-status** diagnostic. It then uses the packaged Python, Java, Cellpose models, application modules and verified GPU runtime. It refuses CPU substitution. The test fetches two public Exemplar-002 cycles unless a cache is provided. Close competing GPU jobs before starting.

## CPU baselines and selective reruns

[Machine-readable results](cpu-checks.json) include full Linux CPU processing, independent intensity calculations, selective reruns and a reduced CPU exercise of the hardware-check script. The latter cannot certify GPU execution.

| Input | Full CPU run | Revision check |
| --- | --- | --- |
| Exemplar-002 | Ten cycles, 40 channels, 25,874 watershed objects. All 1,034,960 means matched SciPy on the same virtual image and mask. | Reused assembly, changed diameter from 17 to 19 pixels and requested segmentation only. |
| Batch24 | 9,992 labels, 79,936 matching means, all six deliberate defects detected. | Changed the QC grid for S02-B, recomputed two stages and reused 142. |
| Quick50 | All 100 planes and the five clipping controls matched. | Repeated QC and story generation for 11 slides with warnings, including all five clipping controls. Reused 128 stages. |

The three parent manifests remained unchanged. All three revisions reopened and reused every completed stage. The example data validate processing consistency. The Exemplar-002 result includes two separate tile groups and three channel flags requiring inspection. The Batch24 masks were supplied and all 24 synthetic H&E fits remained pending review.

From a source checkout with dependencies installed, use new input and output directories. The raw sample requires about 3.6 GiB. Do not point these commands at an existing study.

~~~sh
python get_example.py samples/ex002
python -I examples/batch/prepare.py samples/fixtures
python -I validation/v19/exemplar_batch.py samples/ex002 results/ex --report results/ex.json
python -I validation/v19/check_exemplar.py results/ex --report results/ex-check.json
python -I validation/batch_datasets/run.py samples/fixtures results/batches --report results/both.json
python -I validation/v20/check_revisions.py results/ex results/batches results/revision.json
~~~

## Optional CUDA validation on Linux or Colab

[Open the pinned test notebook in Colab](https://colab.research.google.com/github/jrlin1001/mosaic-prep/blob/v2.0.0/notebooks/Mosaic_Prep_v2_GPU.ipynb). Select a T4 runtime, run all cells and save the report. Disconnect the runtime afterwards.

Use a fresh GPU runtime with Python 3.12 in the source checkout. The Windows
runtime installer has separate tests. In Colab, run these shell commands in a
`%%bash` cell from the repository root. Allow several GiB for packages and data.

```sh
set -eu
python3.12 -m venv /content/prep-check
source /content/prep-check/bin/activate
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements.txt
python -I -u validation/v20/check_cuda.py /content/prep-check-results
```

Use a new output directory each time. Choose `cu126` in place of `cu128` for
a T4 with a CUDA 12.6 driver. Prep tests CUDA before downloading inputs. The
first run retrieves two SHA-256-verified raw Exemplar-002 files and the Cellpose
nuclei model and reconstructs the two synthetic cohorts from the checkout.
Supply `--cache /path/to/exemplar-002` to reuse raw files and
`--inputs /path/to/fixtures` to reuse the extracted Batch24 and Mosaic_Quick50 folders.

- Exemplar-002 compares four DNA field pairs from cycles 9 and 10 to ASHLAR.
  It records Cellpose forward passes on a native 512 × 512 crop of cycle 9 and
  checks all four channel means per nucleus against SciPy.
- Batch24 checks CUDA registration and both rounds of quantification on 24
  fields. The standard fixture checks also exercise H&E, QC and story output.
- Quick50 checks all 100 planes and five clipping controls. Its usual QC and
  story tasks need no GPU, so the test adds a separate CUDA reduction on four
  fixed regions per slide and checks all 400 means against SciPy.
- Both queues reopen to verify checkpoint reuse. Fixture manifests stay unchanged.

Look for `passed` and `cuda_validated` both true in `report.json`. The recorded
times include setup, reference checks and repeated runs and are unsuitable for
benchmarking. The optional `--cpu-smoke` flag uses the Batch24 four-field pilot,
all of Quick50 and the same Exemplar fields, explicitly recording
`cuda_validated` as false. None of these checks measures biological accuracy.

## Archived beta Windows test results

[Windows build record and checksum](windows-checks.json).

The packaged Windows app reviewed 10 Exemplar-002 cycles with 40 channels and flagged 11 of the 270 follow-up fields for inspection. The full synthetic queues processed 24 and 50 slides and reused all 294 stages on resume. All 79,936 Batch24 means matched the reference and all five Quick50 clipping controls were detected. A separate four-field test verified paired story export after H&E review. These are CPU results.
