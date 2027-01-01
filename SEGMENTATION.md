# Choose segmentation settings before measuring a slide

## Compare several regions

1. Open a project, click tissue and select **Pin crop**. Choose **Fit slide** to return to the overview. Pin up to six locations spanning crowded tissue, faint signal, background and seams.
2. Open **Cell analysis → Compare settings across tissue regions**. For a first comparison choose **Nuclei** and a DNA channel, leave expansion at zero and click **Add settings**. Repeat with **Watershed** and the same marker and diameter. Add another configuration with 4 px expansion to see how the measurement area changes.
3. Choose **Compare crops**. Each row uses matching native windows up to 512 × 512 px. Yellow lines show the predicted boundaries. Review split nuclei, mergers and signal outside tissue. Each card reports the number of labels, area fraction and elapsed time, including model initialization. A failed method shows an error and no overlap score.
4. Select **Use these settings**, then **Run analysis**. Preview results are temporary. Analysis writes a new label TIFF, settings and measurement table. If analysis changed a mask with an earlier adaptive review, choose **Refresh cycle QC** before opening Mosaic Data.

Foreground Dice equals twice the shared foreground area divided by the sum of the foreground areas. Two empty masks have no defined score. Similar areas can hide incorrect instance boundaries. Nuclear masks and expanded masks answer different questions. Local crop normalization differs from the calibration of a complete slide.

## Choose a measurement compartment

| Method | Inputs | Practical considerations |
| --- | --- | --- |
| Cellpose nuclei | DNA | Uses the bundled nuclear model on Windows. The source edition can use a compatible GPU. |
| Cellpose Cyto3 | Cytoplasm or membrane, optional DNA | Inspect whole-cell boundaries against independent markers. |
| Watershed | DNA | CPU only. Estimates a global threshold and uses local peaks in a distance transform. Check weakly stained regions for oversegmentation. |
| Nuclear expansion | Built-in nuclei or watershed masks | Grows each label 1–100 native pixels by nearest nuclear pixel. IDs remain fixed and labels cannot overlap. Expanded regions estimate cell extent geometrically. A membrane stain may give a different boundary. |
| Optional local integrations | [Custom Cellpose weights, Mesmer or UnMICST with S3](OPTIONAL_MODELS.md) | Configure trusted local dependencies before launch. [UnMICST Solo setup](UNMICST.md) uses CPU. |

The expanded output replaces the new analysis mask before quantification. Save a separate zero-expansion run if you need both compartments. Expansion requires temporary space for another uint32 label plane, four bytes per image pixel. For stitched TIFF input you can also import existing integer labels. Built-in expansion applies to newly generated nuclear predictions.

## Run from source

```sh
python workflow.py both path/to/project --model watershed --channel 0 --diameter 17 --expansion 4 --device cpu --basic
```

In a batch slide use `"analysis": {"mode": "both", "segmentation": {"model": "watershed", "channel": 0, "diameter": 17, "expansion": 4, "device": "cpu"}}`. The equivalent Python entry point is `comparison.compare(v, points, candidates)` for previews and `workflow.analyze(v, options)` for the full run. Channel indices start at zero. The [validation script](validation/v12/check.py) demonstrates both crops and full masks.
