"""Export exact native QC preview planes for the Exemplar-001 tutorial."""

import argparse
import base64
from pathlib import Path

from registration_qc import _png
from virtual import VirtualImage

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    v = VirtualImage(args.project, device="cpu")
    assert (
        v.names[0] == "DNA_1" and v.names[36] == "DNA_10" and (v.w, v.h) == (2508, 3137)
    )
    args.output.mkdir(parents=True, exist_ok=True)
    for i in [0, 36]:
        data = _png(v, i, [898, 1254, 512, 320], 1)
        (args.output / ("qc-" + v.names[i] + ".png")).write_bytes(
            base64.b64decode(data)
        )
