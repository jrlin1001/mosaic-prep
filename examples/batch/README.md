# Batch Manager example datasets

Both datasets are entirely synthetic. [Try the tutorial](https://jrlin1001.github.io/mosaic-prep/#batch) or [preview the paired images](https://jrlin1001.github.io/mosaic-prep/batch24.html).

| Download | Purpose | First plan |
| --- | --- | --- |
| [Batch24 · 46.5 MB](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_v1.9_Batch24.zip) | Two fields from each of 12 simulated specimens, with two IF acquisitions, a mask and paired H&E per field | `Batch24/Inputs/pilot4.json` for four fields or `Batch24/Inputs/batch.json` for all 24 |
| [Quick50 · 4.4 MB](https://github.com/jrlin1001/mosaic-prep/releases/download/v2.0.0-rc.1/Mosaic_Prep_v1.9_Quick50.zip) | Fifty small DAPI and CD45 images with alternating marker order and five clipping controls | `Mosaic_Quick50/batch.json` |

Extract the ZIP. In **Batch → JSON manifest**, open the plan, keep **Use slide settings from JSON** and choose a new output folder outside the example. Click **Check inputs → Start batch**. Inspect all H&E fits before accepting them.

## Offline use from a source checkout

Run the following from the repository root with Python 3.11 or later. Choose a directory that does not exist yet.

~~~sh
python examples/batch/prepare.py demo-inputs
~~~

The repository stores the original Quick50 archive and twelve ordered parts of Batch24 under `archives/`. The script joins the parts, checks the [Batch24](Mosaic_Prep_v1.9_Batch24.zip.sha256) and [Quick50](Mosaic_Prep_v1.9_Quick50.zip.sha256) SHA-256 digests, and extracts the identical release archives. No network access or extra packages are needed.

The archives are fixed test inputs. Reference QC snapshots in Batch24 identify the original development build. See [regression tests](../../validation/batch_datasets/) for how each current build is checked.
