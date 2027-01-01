# Segmentation checks in 1.2

The [CPU script](check.py) first ran three settings on matching DNA_1 windows at native resolution, diameter 17 px. Counts are per crop. Dice compares binary foreground for Cellpose nuclei and watershed before expansion. Each crop uses local normalization.

| Slide | Window origin (x, y) | Cellpose | Watershed | Watershed + 4 px | Foreground Dice |
| --- | --- | ---: | ---: | ---: | ---: |
| [Exemplar-002](exemplar_002.json) | 1,254, 4,364 | 826 | 505 | 505 | 0.856 |
| Exemplar-002 | 2,594, 2,594 | 3 | 171 | 171 | 0.004 |
| [Synthetic](synthetic.json) | 244, 244 | 562 | 561 | 561 | 0.916 |
| Synthetic | 744, 460 | 564 | 563 | 563 | 0.909 |

The full virtual Exemplar-002 slide yielded 25,874 watershed nuclei and 1,034,960 marker means after expansion across 40 channels. All 4,334,794 original nuclear pixels retained their labels. The expanded areas totaled 8,625,360 pixels. There is no manual reference here. Inspect low signal and background even if another region looks acceptable.

The synthetic slide yielded 2,775 nuclei versus 2,780 supplied labels. Foreground Dice against the supplied mask was 0.886. A separate, full-array distance transform agreed with the tiled expansion at all 1,916,928 pixels. All 2,775 labels persisted through quantification, producing 33,300 means across 12 channels. The number of detections alone does not establish instance accuracy.

Use the same Exemplar-002 project as in the [QC checks](../v11/) and the last project of the [synthetic demo](../append_demo/) after appending both acquisitions. Run from the repository root. The first CPU Cellpose use requires access to its weights.

```sh
python -m validation.v12.check --project path/to/exemplar-project --synthetic results/Demo/append-002/project --out measurements
python -m unittest -v test_classical test_comparison test_optional_models test_unmicst_adapter
```

The [optional model guide](../../OPTIONAL_MODELS.md) describes the separate custom Cellpose smoke test. External Mesmer and UnMICST + S3 interfaces used stand-in processes. No biological validation is claimed for those model integrations.
