import csv
import os
import shutil
from pathlib import Path

src = Path("exemplar-002")
for start, end, name in [(1, 8, "first8"), (9, 10, "last2")]:
    root = Path(name)
    for d in ("raw", "illumination"):
        (root / d).mkdir(exist_ok=True, parents=True)
        for i in range(start, end + 1):
            for f in sorted((src / d).glob(f"*-cycle-{i:02}.*")) + sorted(
                (src / d).glob(f"*-cycle-{i:02}-*.tif")
            ):
                if not (root / d / f.name).exists():
                    try:
                        os.link(f, root / d / f.name)
                    except OSError:
                        shutil.copy2(f, root / d / f.name)
    with (src / "markers.csv").open() as f:
        rows = list(csv.reader(f))
    with (root / "markers.csv").open("w") as f:
        csv.writer(f).writerows([rows[0]] + rows[1 + (start - 1) * 4 : 1 + end * 4])
