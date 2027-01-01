"""Read-only system telemetry and coarse projections for the local run monitor."""

import math
import os
import re
import shutil
import subprocess
import time
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import mean

import batch


def _nvidia_smi():
    if os.name == "nt":
        # Never invoke an executable from a sample or output directory.
        for var, relative in (
            ("SystemRoot", r"System32\nvidia-smi.exe"),
            ("ProgramFiles", r"NVIDIA Corporation\NVSMI\nvidia-smi.exe"),
        ):
            path = Path(os.environ.get(var, "")) / relative
            if path.is_absolute() and path.is_file():
                return str(path)
        return None
    return shutil.which("nvidia-smi")


def _gpus():
    """Driver telemetry, independent of whether PyTorch or Prep uses CUDA."""
    executable = _nvidia_smi()
    if not executable:
        return []
    try:
        result = subprocess.run(
            [
                executable,
                "--query-gpu=index,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            timeout=2,
            check=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    devices = []
    for line in result.stdout.splitlines():
        parts = [
            int(x) if x.strip().isascii() and x.strip().isdigit() else None
            for x in line.split(",")
        ]
        if len(parts) != 4 or parts[0] is None:
            continue
        index, percent, used, total = parts
        if percent is not None and percent > 100:
            percent = None
        if not total or used is None or used > total:
            used = total = None
        if percent is not None or total:
            devices.append(
                {
                    "index": index,
                    "percent": percent,
                    "used_mib": used,
                    "total_mib": total,
                }
            )
    return devices


@lru_cache(maxsize=512)
def _size(root, tag, step, seal):
    # One stat per file, once per immutable checkpoint. Do not inspect arbitrary
    # paths from a saved queue. Ignore later review files outside the receipt.
    if not (
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", tag)
        and re.fullmatch(r"[a-z][a-z0-9_-]*", step)
    ):
        return None
    folder = root / tag / step
    receipt = folder / batch.RECEIPT
    if any(map(batch._linked, (folder.parent, folder, receipt))):
        return None
    record = batch._read(receipt)
    if batch._digest(record) != seal:
        return None
    size = receipt.stat().st_size
    for name in record["files"]:
        path = folder
        for part in name.split("/"):
            if part in ("", ".", "..") or "\\" in part or ":" in part:
                return None
            path = path / part
            if batch._linked(path):
                return None
        size += path.stat().st_size
    return size


def _estimate(state, root):
    """Forecast remaining, uncommitted work without modifying the queue."""
    rows = state["slides"]
    remaining = []
    for row in rows:
        if row["status"] in ("complete", "failed"):
            continue
        steps = [
            s
            for s in row["steps"]
            if s not in row.get("seals", {}) and s not in row["done"]
        ]
        if steps:
            remaining.append((row, steps))
    result = {
        "sample": 0,
        "seconds": None,
        "output_bytes": None,
        "remaining": len(remaining),
        "status": state["status"],
    }
    if not remaining:
        return result
    wanted = {s for _, steps in remaining for s in steps}
    # Bound directory metadata queries even on large cohorts. Avoid interpreting
    # near-instant resume checks as representative processing times.
    sample = [
        r
        for r in rows
        if r["status"] == "complete"
        and any(s in wanted and s not in r["skipped"] for s in r["done"])
    ][-8:]
    result["sample"] = len(sample)
    if not sample:
        return result
    timings = defaultdict(list)
    sizes = defaultdict(list)
    for row in sample:
        for step in row["done"]:
            if step not in wanted or step in row["skipped"]:
                continue
            duration = row.get("timings", {}).get(step)
            if duration is not None and math.isfinite(duration) and duration >= 0:
                timings[step].append(duration)
            try:
                size = _size(root, row["id"], step, row["seals"][step])
            except (OSError, KeyError, ValueError, TypeError):
                size = None
            if size is not None:
                sizes[step].append(size)
    if wanted <= sizes.keys():
        typical = {s: mean(v) for s, v in sizes.items()}
        result["output_bytes"] = math.ceil(
            sum(typical[s] for _, steps in remaining for s in steps)
        )
    if state["status"] == "running" and wanted <= timings.keys():
        now = time.time()
        typical = {s: mean(v) for s, v in timings.items()}
        durations = []
        for row, steps in remaining:
            left = sum(typical[s] for s in steps)
            current = row.get("current")
            started = row.get("stage_started_at")
            if current in steps and started:
                left -= min(typical[current], max(0, now - started))
            durations.append(left)
        parallel = max(1, state.get("peak_parallel", 1))
        # Hide a stale zero when a stage is taking longer than its peers.
        if any(durations):
            result["seconds"] = math.ceil(
                max(max(durations), sum(durations) / parallel)
            )
    return result


def snapshot(output):
    """System-wide utilization and free space on the volume holding this run."""
    if not output:
        raise ValueError("Select a saved run.")
    root = Path(output).expanduser().resolve()
    state = batch._load(root)
    metrics = {
        "cpu": None,
        "ram_percent": None,
        "ram_free": None,
        "ram_total": None,
        "disk_free": None,
        "disk_total": None,
        "gpus": _gpus(),
    }
    try:
        import psutil
    except ImportError:
        pass
    else:
        try:
            mem = psutil.virtual_memory()
            metrics.update(
                ram_free=mem.available, ram_total=mem.total, ram_percent=mem.percent
            )
            # api() runs on a fresh thread. An interval avoids misleading 0%
            # readings from a nonblocking first call on every request.
            metrics["cpu"] = psutil.cpu_percent(interval=0.1)
        except (psutil.Error, OSError):
            pass
    try:
        disk = shutil.disk_usage(root)
        metrics.update(disk_free=disk.free, disk_total=disk.total)
    except OSError:
        pass
    metrics["estimate"] = _estimate(state, root)
    return metrics
