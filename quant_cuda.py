"""Bounded channel batching for integer reductions over a shared label image."""

from contextlib import closing
from functools import partial
from itertools import islice

import numpy as np

from prep_io import ordered_map

# Cap the resident result matrix independently of slide dimensions. Large panels
# make several passes. An exceptionally large label vocabulary uses local IDs.
_RESULT_BYTES = 128 * 1024**2
_SIDE = 2048
_BATCH = 4


def _read_channel(ch, *, v, x, y, shape, active, gpu):
    if gpu is None:
        pixels = v.read(ch, x, y, shape[1], shape[0])
    else:
        import torch

        # The current device is thread-local. Virtual reads may render tiles
        # on CUDA. They return fully materialized host arrays before gathering.
        with torch.cuda.device(gpu):
            pixels = v.read(ch, x, y, shape[1], shape[0])
    if pixels.shape != shape or pixels.dtype.kind != "u" or pixels.itemsize > 2:
        raise ValueError("Expected a native uint8 or uint16 image block.")
    # int32 also supports uint16 on CUDA builds with limited unsigned ops.
    return pixels.ravel()[active].astype(np.int32)


def channel_sums(v, labels, maximum, channels, workers, device, stats, log):
    """Yield (channel, int64 totals) in input order, with 0 reserved for background.

    A nonempty spatial block uploads its positive IDs once per resident group.
    Concurrent readers gather only labeled values, including zeros, in the same
    raster order. Grouped scatter_add reduces up to four channels at once.
    Torch CPU is available here for direct kernel parity tests.
    """
    import torch

    gpu = torch.cuda.current_device() if device == "cuda" else None
    per_pass = _RESULT_BYTES // (8 * (maximum + 1))
    compact = per_pass == 0
    per_pass = max(1, min(16, per_pass))
    # On raw tile inputs, process a cycle-sized panel at a time so adjacent
    # blocks share decoded tiles instead of evicting every previous channel.
    if any(g.get("kind") != "stitched" for g in getattr(v, "groups", ())):
        per_pass = min(per_pass, _BATCH)
    workers = min(workers, per_pass, len(channels))
    stats.update(
        backend="torch.int64.scatter_add",
        device=device,
        io_workers=workers,
        max_batch_channels=0,
        label_uploads=0,
        batches=0,
        local_ids=compact,
    )
    for start in range(0, len(channels), per_pass):
        group = channels[start : start + per_pass]
        if compact:
            # One global channel on the host, one block of local sums on device.
            host = np.zeros(maximum + 1, dtype=np.int64)
        else:
            totals = torch.zeros(
                (len(group), maximum + 1), dtype=torch.int64, device=device
            )
        log("quant", f"{device} · reducing {len(group)} markers, {workers} reader(s)")
        for y in range(0, v.h, _SIDE):
            for x in range(0, v.w, _SIDE):
                block = labels[y : y + _SIDE, x : x + _SIDE]
                flat = block.ravel()
                active = np.flatnonzero(flat)
                if not active.size:
                    continue
                ids = flat[active]
                if compact:
                    original, ids = np.unique(ids, return_inverse=True)
                    totals = torch.zeros(
                        (1, len(original)), dtype=torch.int64, device=device
                    )
                index = torch.from_numpy(ids.astype(np.int64, copy=False)).to(device)
                stats["label_uploads"] += 1

                read = partial(
                    _read_channel,
                    v=v,
                    x=x,
                    y=y,
                    shape=block.shape,
                    active=active,
                    gpu=gpu,
                )
                with closing(
                    ordered_map(read, group, workers=workers, depth=workers + 1)
                ) as reads:
                    for row in range(0, len(group), _BATCH):
                        planes = list(islice(reads, _BATCH))
                        n = len(planes)
                        samples = torch.from_numpy(np.stack(planes)).to(device).long()
                        totals[row : row + n].scatter_add_(
                            1, index.expand(n, -1), samples
                        )
                        stats["batches"] += 1
                        stats["max_batch_channels"] = max(
                            stats["max_batch_channels"], n
                        )
                        del planes, samples
                if compact:
                    host[original] += totals[0].cpu().numpy()
                del index
        if compact:
            yield group[0], host
        else:
            for ch, row in zip(group, totals.cpu().numpy(), strict=True):
                yield ch, row
        del totals
