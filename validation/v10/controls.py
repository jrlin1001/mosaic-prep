"""Compare CUDA field batching and concurrent reads on cycles 9 and 10."""
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from register_base import register
from virtual import VirtualImage

root = Path(sys.argv[1])
cv2.setNumThreads(1)
torch.set_num_threads(2)
ref = VirtualImage(root / "reference", device="cuda")
cpu = VirtualImage(root / "cpu", device="cpu")
groups = cpu.groups[-2:]
expected = np.vstack([a["positions_yx"] for a in cpu.meta["alignment"][-2:]])
config = [(1, 1), (1, 2), (4, 1), (4, 2)]
rows = []
for i in range(5):
    for k in range(4):
        batch, readers = config[(i + k) % 4]
        ref.cache.cache_clear()
        ref.fields.cache_clear()
        torch.cuda.synchronize()
        start = time.perf_counter()
        run = [
            register(ref, g, 0, 10, lambda *_: None, "cuda",
                     batch_size=batch, io_workers=readers) for g in groups
        ]
        torch.cuda.synchronize()
        seconds = round(time.perf_counter() - start, 5)
        positions = np.vstack([a["positions_yx"] for a in run])
        assert all(not a["estimated"] and a["io_workers"] == readers
                   and max(a["batch_sizes"]) == batch for a in run)
        assert positions.shape == (60, 2)
        delta = float(np.abs(positions - expected).max())
        if i:
            rows.append([i, batch, readers, seconds, delta])
    print("Finished", i, flush=True)
(root / "report" / "controls.json").write_text(json.dumps(rows))
print("CONTROLS", json.dumps(rows))
