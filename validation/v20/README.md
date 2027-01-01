# Optional CUDA validation on Linux or Colab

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
