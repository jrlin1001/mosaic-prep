"""Audit a Colab summary and field-batching controls against internal invariants."""

import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


def audit(directory):
    summary = json.loads((directory / "summary.json").read_text())
    controls = json.loads((directory / "controls.json").read_text())
    check(summary["hardware"]["gpu"], "Missing accelerator")
    for device in ("cpu", "cuda"):
        reg = summary["registration_" + device]
        seg = summary["segment_" + device]
        quant = summary["quant_" + device]
        check(reg["fields"] == 270 and 0 <= reg["matched"] <= 270, "Registration")
        check(seg["model_device"].split(":")[0] == device, "Model device")
        check(quant["device"] == device, "Quantification device")
        check(seg["count"] == quant["objects"] > 0, "Mask and table counts")
        check(quant["channels"] == 40, "Incomplete marker panel")
        if device == "cuda":
            check(
                reg["max_batch"] > 1 and reg["batches"] > 0, "No batched registration"
            )
            check(seg["cuda_forward_batches"] > 0, "No observed CUDA inference")
            check(quant["max_batch_channels"] > 1, "No grouped quantification")
        total = sum(
            summary[f"{k}_{device}"]["seconds"]
            for k in ("registration", "segment", "quant")
        )
        check(math.isclose(summary["totals"][device], total), "Stage sum")
    for k in ("normalization", "weights_sha256"):
        check(summary["segment_cpu"][k] == summary["segment_cuda"][k], k)
    for k in ("registration", "segment", "quant", "totals"):
        if k == "totals":
            a, b, reported = (summary[k][item] for item in ("cpu", "cuda", "speedup"))
        else:
            a, b = (summary[f"{k}_{d}"]["seconds"] for d in ("cpu", "cuda"))
            reported = summary[k + "_speedup"]
        check(a > 0 and b > 0 and math.isclose(a / b, reported), "Speed ratio")
        print(f"{k:16s} {a:.4f} s / {b:.4f} s = {a / b:.3f}x")
    n, m = (summary["segment_" + d]["count"] for d in ("cpu", "cuda"))
    masks = summary["mask_comparison"]
    matched = masks["matched_iou_gt_half"]
    check(0 <= matched <= min(n, m), "Matched nuclei")
    check(math.isclose(masks["instance_f1"], 2 * matched / (n + m)), "Instance F1")
    check(0 <= masks["foreground_dice"] <= 1, "Foreground Dice")
    table = summary["shared_mask"]
    check(table["means"] == n * 40 and 0 <= table["exact"] <= n * 40, "Shared mask")
    check(0 <= table["mean_abs"] <= table["max_abs"], "Intensity differences")
    shared = summary["quant_cuda_cpu_mask"]
    check(shared["device"] == "cuda" and shared["objects"] == n, "Shared-mask device")
    configs = [(1, 1), (1, 2), (4, 1), (4, 2)]
    order = [(i, *configs[(i + j) % 4]) for i in range(1, 5) for j in range(4)]
    check([tuple(s[:3]) for s in controls] == order, "Counterbalanced controls")
    check(
        all(0 < t < math.inf and 0 <= diff < math.inf for _, _, _, t, diff in controls),
        "Control values",
    )
    for batch, readers in configs:
        ms = median(t for _, b, r, t, _ in controls if (b, r) == (batch, readers))
        print(f"{batch} field(s), {readers} reader(s) = {ms:.5f} s")
    for name, count in (("markers", 40), ("fields", 270)):
        path = directory / (name + ".csv")
        if not path.is_file():
            continue
        with path.open(newline="") as f:
            rows = list(csv.DictReader(f))
        check(len(rows) == count, name + " rows")
        if name == "markers":
            check(
                sum(int(r["identical"]) for r in rows) == table["exact"],
                "Identical means",
            )
            check(
                math.isclose(max(float(r["max_abs"]) for r in rows), table["max_abs"]),
                "Largest difference",
            )
            check(
                math.isclose(
                    sum(float(r["mean_abs"]) for r in rows) / 40, table["mean_abs"]
                ),
                "Mean difference",
            )
        else:
            for key, col in (
                ("max_axis_px", "max_axis_px"),
                ("max_ncc_delta", "delta_ncc"),
            ):
                check(
                    math.isclose(
                        max(float(r[col]) for r in rows), summary["positions"][key]
                    ),
                    key,
                )
        print(f"Checked {count} {name} against summary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", nargs="?", type=Path, default=Path(__file__).parent
    )
    audit(parser.parse_args().directory)
