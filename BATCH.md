# Resumable batch processing in Mosaic Prep 1.9

Use [Batch Manager](BATCH_MANAGER.md) to process slides on one computer. The CLI defaults to one slide at a time. See [parallel scheduling](BATCH_SCHEDULING.md) for concurrency limits. Start with an empty local output folder outside the input folders. You can queue an existing project, tiled microscopy data or a [prestitched image](ORION.md). Use a JSON manifest for a mix of inputs or to specify different settings and later acquisitions for each slide.

## Try a complete manifest

[Download the synthetic three-cycle example](https://github.com/jrlin1001/mosaic-prep/releases/download/v0.9.0/Mosaic_Prep_Append_Demo.zip) and extract it. Select **JSON manifest** and open `AppendDemo/batch.json` without editing it. Choose an empty folder outside the example and click **Start batch**. Try **Pause after stage**, then resume from the same output folder. The [walkthrough](https://jrlin1001.github.io/mosaic-prep/#append-demo) shows the expected signals. The [regression guide](validation/append_demo/) explains how to check the finished project.

## First run

Save the example as `slides.json` and replace the paths with your own. Relative paths start in the folder containing the manifest. The example assumes that the first channel of each later acquisition is a repeat of the nuclear stain.

```json
{
  "version": 1,
  "slides": [
    {
      "id": "Exemplar-002",
      "kind": "project",
      "path": "projects/Exemplar-002/project.json",
      "story": {"channels": [0, 36], "scale": 8}
    },
    {
      "id": "Slide_B",
      "kind": "stitched",
      "path": "images/B_round1.ome.tiff",
      "analysis": {"mode": "both", "segmentation": {"diameter": 17}},
      "append": [
        {"path": "images/B_round2.ome.tiff", "stitched_input": true, "moving_anchor": 0}
      ],
      "story": {"title": "Slide B", "scale": 16}
    },
    {
      "id": "Slide_C",
      "kind": "raw",
      "path": "images/C",
      "options": {"correction": "fit", "anchor": 0, "overlap": 25},
      "ome": true
    }
  ]
}
```

Start the queue from **Batch** or run the following commands in the Mosaic Prep Python environment. The first command pauses after saving the first slide's two stages. The second continues from the saved queue.

```sh
python batch.py slides.json results --pause-after 2
python batch.py - results
```

Omit `--pause-after` to process all slides. To retry failures, resume in the same directory. To leave previously failed slides untouched, use `--skip-failed`. Any failed slides give a nonzero exit status.

## Plan a slide

Each slide requires an `id`, `kind` and `path`. Use distinct IDs even on case-sensitive disks. IDs can contain 1–64 ASCII letters, digits, underscores, periods or hyphens, beginning with a letter or digit. All channel and series indices start at zero.

| Input kind | First stage | Options |
| --- | --- | --- |
| `project` | `open` copies the current project, fitted profiles, registration CSVs, active analysis and adaptive review into the queue. Source images remain in place. | Optional `device` override for this run |
| `stitched` | `import` opens a multichannel TIFF or a directory of registered single-channel images. | `anchor`, `series`, `pixel` in µm, `names`, `device`, `mask`, `table`, mask `kind` |
| `raw` | `assemble` builds a virtual image from microscopy fields. | `anchor`, `pixel`, `overlap` in percent, `shift`, `workers`, `correction`, `samples`, `names`, `device` |

The remaining stages run in this order. Omit any optional stage you do not need.

1. **Analysis**. `"analysis": {"mode": "both"}` runs Cellpose and quantification, each with its own checkpoint. The default segmentation channel is the project reference channel. Check the suggested nuclear marker and pixel diameter on one representative slide first. Use `"mode": "segment"` for masks only or `"mode": "quant"` for an existing mask. Pass Cellpose settings in `segmentation` and quantification settings such as `workers` or `detail` in `measurement`. Reanalysis creates a separate snapshot. Older adaptive summaries remain on their original snapshots.
2. **Later acquisitions**. Each entry in `append` creates a project revision named `append-001`, `append-002` and so on. Provide a new `path` for each acquisition. For a prestitched acquisition set `stitched_input` to `true`. Use `moving_anchor` to identify the repeated marker in the new image. For later panels with a different DNA channel index, set this index separately on each acquisition. Multiple new raw cycles supplied together in one entry must use one common index. When a current mask and measurements exist, Prep can reuse the original cell IDs and quantify the added markers. Inspect registration, [tissue loss](LOSS.md) and coverage in the resulting project's `adaptive` folder before interpreting changes. A completed batch indicates that processing finished. It does not establish registration quality.
3. Use [histology](BATCH_HISTOLOGY.md) for automated H&E fitting, and image_qc for the [channel survey](QUALITY.md). Both stages are optional. A background correction, when requested, runs before analysis.
4. **Exports**. Set `story` to `true` for all markers at 4× downsampling or specify `channels`, `scale` and `title`. Choose a power of two from 1 to 128 so the downsampled image stays within 18 million pixels. Set `ome` to `true` to write a full-resolution OME-TIFF. Allow space for each analysis snapshot and any full-resolution exports.

## Resume and verify

The output contains `batch.json` with the resolved manifest, slide status, errors and paths to the latest projects and exports. For the second slide above, look for `Slide_B/append-001/project/project.json` and `Slide_B/story/story.html`. Keep the source TIFFs at their original locations. The virtual projects depend on them.

- A pause takes effect **between stages**. An interrupted stage starts again from its beginning. A worker first writes to a hidden temporary directory, then publishes the whole stage with its checkpoint. A forced shutdown can leave a hidden, incomplete directory that the next run ignores.
- One coordinator can write a queue at a time. The operating system releases the lock on exit. Leave the lock file in place. If the status still says `running` after a crash, resume from the output directory.
- Resume rechecks completed stages using the manifest, upstream checkpoints, file sizes, timestamps and SHA-256 digests. Verification reads the source images again and can take time. `skipped` lists verified stages reused on this run. New QC scans, stories and Review folders can coexist with completed stages.
- If a slide fails, other slides continue. Read the slide's `error` and `current` stage, correct missing inputs or resource problems, then resume. If saved inputs or checkpointed files changed, restore the originals or start a new queue. Use a fresh output folder for different settings, reanalysis, a different Prep version or a moved project. Leave checkpoint files and analysis pointers intact.

Python callers can use `batch.run(manifest, output, log=print, stop=None, retry=True)`. Pass a manifest path or a dictionary containing absolute paths. Use `None` to resume. The optional `stop()` callback requests a pause and `log(stage, message)` receives progress. Read `batch.status(output)` for the most recently saved status.

## Reproduce the queue checks

```sh
python -m unittest -v test_batch test_scheduler test_batch_manager
```

The offline tests use small TIFFs and masks. They exercise the actual quantifier, adaptive append and exports. The segmentation restart test substitutes a fixed mask to avoid model downloads. Separate subprocesses exercise lock contention and an abrupt exit.

For an optional two-slide check, set `MOSAIC_BATCH_EXEMPLAR` to the [40-channel Exemplar-002 project](validation/v07/README.md) and `ORION_SAMPLE` to the [19-channel Orion LSP19257 image](ORION.md). Rerun the tests. The queue generates a story from Exemplar-002, pauses, confirms that resume leaves the first story untouched, then imports Orion and checks the second story. This check uses a single Orion acquisition. It does not validate registration of repeated Orion acquisitions.
