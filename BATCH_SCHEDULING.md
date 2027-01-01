# Batch Manager scheduling and recovery

Mosaic Prep can work on several slides at once. Within one slide, stages always run in order. Use [Batch manifests](BATCH.md) for processing options and [Sample sheets](BATCH_INPUTS.md) to bring in a cohort.

## Choose a concurrency limit

Test one representative slide before running a cohort. Include its largest image, all additional cycles, segmentation and planned exports. Check the peak RAM and disk use, then allow headroom for larger slides.

- **1** runs a single slide at a time. This is the default for new Python and command line runs.
- **0** selects automatic scheduling. Prep considers available memory, the number of logical CPUs, the processing settings and the mix of CPU and CUDA work.
- **2–8** sets an upper bound. Prep can choose fewer simultaneous slides.

The default allowance is 3 GiB per slide. Choose a value from 1 to 256 GiB. Prep budgets an additional 1 GiB for other work. If available memory is unknown or below the allowance, Prep runs one slide at a time. A job can use more memory than its allowance. For a slide larger than the available RAM, reduce the processing settings or use a larger machine.

The scheduler estimates at least two logical CPUs per active slide and accounts for higher requested worker counts. A parallel run starts each slide in a separate Python process. It limits nested numerical library threading and checks free memory before admitting another slide. Each queue allows at most one CUDA slide at a time. An eligible CPU slide can proceed alongside it. A GPU request still needs a CUDA-enabled installation and enough free device memory.

## Run a queue

For a two-slide limit and 4 GiB per slide, run this in the Mosaic Prep source environment.

```sh
python batch.py slides.json results --max-parallel 2 --memory-gb 4
```

In the standalone Windows edition, open **Start Mosaic Prep.exe** and select **Batch**. Use the same resource settings in the Batch Manager.

For Python automation, the following calls show the resource estimate and the actual peak number of slides admitted.

```python
import json
import batch

with open("slides.json", encoding="utf-8") as file:
    slides = json.load(file)["slides"]
settings = {"max_parallel": 2, "memory_gb": 4}
print(batch.resources(settings, slides))
result = batch.run("slides.json", "results", schedule=settings)
print(result["status"], result["peak_parallel"], result["elapsed_s"])
```

Read `batch.status("results")` from another process during a run. Each slide includes its current stage, a progress message, completed steps, verified skips, elapsed seconds and the latest completed project path. Start times use Unix seconds. The `timings` map records seconds spent on each newly completed stage, including checks and worker startup on the first stage. A reused checkpoint preserves its original timing when available. The elapsed times measure the current invocation, so individual stage durations can exceed the wall time of a resumed or parallel run.

## Pause and resume

**Pause after stage** stops the queue from starting additional stages. Let active slides finish their current stages before closing Prep. The command line option `--pause-after N` instead requests an exact count of new checkpoints, so this invocation runs one slide at a time.

```sh
python batch.py - results
python batch.py - results --max-parallel 1 --skip-failed
```

The first command retries failed slides and rechecks completed stages. The second keeps previously failed slides unchanged and uses one slot. Resource limits can change on resume. Modifying a source image, processing options or checkpoint files requires restoring the original or starting a new queue. Saved v1.6, v1.8 and v1.9 queues retain their original checkpoint identities.

A forced shutdown can leave the saved status at “running”. Reopen the output folder to resume. If a worker is still finishing a stage, let it exit and retry. Only the coordinator writes `batch.json`. Each worker locks its own slide directory and publishes a checkpoint only after verifying the inputs and outputs.

## Rerun selected slides in a revision

Use a revision to retry failed slides with corrected inputs, change the segmentation of one slide, or rerun image QC for a group of flagged slides. Finish or pause the parent run first. Choose an empty folder outside the original run and the input images. Keep the slide IDs unchanged.

In the run monitor or Cohort QC, select a slide, choose **This slide**, **Filtered slides**, **Failed slides** or **QC warnings** in the slide details and click **Revise…**. Check **Rerun from**, the processing settings and the new output folder, then click **Run revision**. Completed selections that all have image QC default to rerunning image QC and later exports.

- **First changed or unfinished stage** reuses the sequence of verified checkpoints before the first changed option or unfinished stage. If nothing changed, the slide can finish entirely by reuse.
- Choosing a specific stage forces that stage and everything after it to run again. An earlier change moves the restart back to the affected step. Every selected slide must have the chosen stage in its revised plan.
- **Entire slide** starts the selected slides from their first input. Use this when the original file contents changed at the same path.
- **Include copies of other completed slides** includes the other completed slides in the revised cohort. Other unselected slides remain in the parent. Allow space for independent copies of all retained checkpoint files.

Copies include the sealed results only. Added exports, notes and human approvals stay with the parent. Inspect the H&E fits again in the revised cohort. Checks include source hashes, stage parameters, the prior checkpoint chain and the contents of copied files. A mismatch stops reuse. The parent must remain available during copying, and the source images are still needed for virtual reads.

For example, increase QC sampling for S02-B in a completed Batch24 queue while preserving the other 23 fields. This runs the image QC and story stages for S02-B. All completed earlier steps can be reused.

```python
import batch_revision

plan = batch_revision.select("results", ["S02-B"])
plan["slides"][0]["image_qc"]["grid"] = 3
result = batch_revision.run(
    plan, "results-qc3", source="results", keep_complete=True
)
print(result["revision"]["reused"]["S02-B"])
```

For an existing saved queue, `batch_revision.select("results", "failed")` selects errors. Use `"flagged"` for all slides with QC warnings, including incidental warnings. You can request a forced restart with `restart="segment"`, `"quant"`, `"append-001"`, `"histology"`, `"image_qc"`, `"story"`, `"ome"` or `"all"`. Resume a saved revision with `batch.run(None, "results-qc3")`. Its `batch.json` records the parent directory, manifest digest, selected IDs and copied stages.

## H&E in a queue

An optional `histology` object on a slide requests a companion image fit after all later acquisitions and before image QC or export.

```json
{
  "path": "patient01/HE.ome.tif",
  "channel": 0,
  "section": "same",
  "mode": "affine"
}
```

Use an IF channel index starting at zero. Select `serial` for a different tissue section. Open the saved `histology/project` to inspect the registration before transferring regions or exporting paired images. The `histology/index.html` preview is available for quick review. A completed fit does not imply human approval. Only same-section data support cell and mask transfer.
