"""Retrieve the exact upstream MCQuant sources for an optional comparison."""

import base64
import hashlib
import json
import urllib.request
from pathlib import Path

FILES = {
    "cli.py": "8ebe4d25c0c2b6f5730c4ea0896e1c452078341c",
    "__init__.py": "7dd10698a6e6a17360f7cb5ad907bc5cfddc0ee6",
    "ParseInput.py": "1b98f5c809d81c73fc11105014f0594d533ae178",
    "SingleCellDataExtraction.py": "2f97351c4fce6806d0c928c7692133c84df7a6aa",
}
if __name__ == "__main__":
    path = Path("reference/mcquant")
    path.mkdir(exist_ok=True, parents=True)
    for name, oid in FILES.items():
        url = "https://api.github.com/repos/labsyspharm/quantification/git/blobs/" + oid
        with urllib.request.urlopen(url, timeout=60) as response:
            content = base64.b64decode(json.load(response)["content"])
        if (
            hashlib.sha1(
                b"blob " + str(len(content)).encode() + b"\0" + content
            ).hexdigest()
            != oid
        ):
            raise ValueError("Unexpected upstream contents")
        (path / name).write_bytes(content)
        print(name, oid)
