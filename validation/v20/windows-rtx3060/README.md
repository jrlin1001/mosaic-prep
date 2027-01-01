# Windows standalone GPU validation • GeForce RTX 3060

[Original report](report.json) · [Tested Windows release](https://github.com/jrlin1001/mosaic-prep/releases/tag/v2.0.0-rc.1) · [Validation code](https://github.com/jrlin1001/mosaic-prep/blob/v2.0.0-rc.1/validation/v20/check_cuda.py) · [Colab T4 comparison](../colab-t4/)

On January 1, 2027 the Windows standalone **2.0.0-rc.1** launcher activated its bundled environment with the optional PyTorch 2.7.1+cu126 runtime. The operator observed **GPU ready** on an NVIDIA GeForce RTX 3060 with 12 GB VRAM and compute capability 8.6. The report confirms CUDA kernel execution during Cellpose inference and intensity reduction.

| Check | Scope | Result | Seconds including checks |
| --- | --- | --- | ---: |
| Exemplar-002 | Cycles 9 and 10, fields 0, 10, 17 and 27 | Maximum shift difference 3.81 × 10⁻⁷ px. Cellpose detected 179 nuclei on a 512 × 512 crop. All 716 marker means checked. | 18.398 |
| Batch24 | 24 synthetic inputs, supplied masks, two cycles and H&E | 9,992 objects, 79,936 means with zero maximum absolute error, all six QC targets detected. | 82.751 |
| Quick50 | 50 synthetic inputs and 100 planes | All five clipping controls detected. 400 means checked on fixed regions. | 52.278 |

The three checks took 153.427 seconds in total and verified 81,052 means. Reopening the two queues reused 144 and 150 stages. Batch24 preserved labels and recovered the cycle translations exactly. Across 840 synthetic H&E probes the mean displacement was 0.0138 px and the maximum was 0.0681 px. All 24 fits still required human review.

These times include numerical checks. The Linux T4 study timed a larger Exemplar-002 workload and separate batch runs. A Windows speedup would require a matched CPU baseline. The Windows report covers RC1 on one GPU, with no manual CPU override recorded. Stable archive tests run separately on a Windows CPU runner.

[Repeat the Windows check](../#run-on-an-nvidia-windows-workstation) with a matching package and source tag. The release asset `windows-rtx3060-rc1.json` preserves the original RC1 results.
