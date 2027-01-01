"""End-to-end CPU regression for appending raw tiles to a stitched slide."""

import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent / "validation/append_demo"


def command(name, *args):
    return [sys.executable, "-I", "-B", "-X", "utf8", TOOLS / name, *args]


class AppendDemo(unittest.TestCase):
    def test_stitched_then_two_tile_cycles(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source, output = root / "AppendDemo", root / "New results"
            report = Path(os.environ.get("APPEND_DEMO_REPORT", root / "report.json"))
            subprocess.run(command("generate.py", source), check=True)
            subprocess.run(command("run.py", source, output, "--report", report), check=True)
            result = json.loads(report.read_text(encoding="utf8"))
            self.assertTrue(result["passed"])
            self.assertEqual(result["measured_means"], 33360)
            self.assertEqual(result["direct_matches"], 40)
            self.assertEqual(result["skipped_on_repeat"], 5)

            # Negative control in temporary output only. Even if a writer
            # rehashes a corrupted table, the original values must survive.
            project = output / "Demo/append-002/project"
            cells = project / json.loads((project / "analysis.json").read_text(encoding="utf8"))["run"]
            table = cells / "cells.csv"
            with table.open(encoding="utf-8-sig", newline="") as f:
                records = list(csv.reader(f))
            col = records[0].index("PanCK")
            records[1][col] = str(float(records[1][col]) + 1)
            with table.open("w", encoding="utf8", newline="") as f:
                csv.writer(f).writerows(records)
            meta = cells / "measurements.json"
            measured = json.loads(meta.read_text(encoding="utf8"))
            measured["table_sha256"] = hashlib.sha256(table.read_bytes()).hexdigest()
            meta.write_text(json.dumps(measured), encoding="utf8")
            check = subprocess.run(command("check_run.py", output, "--example", source),
                                   capture_output=True, encoding="utf8")
            self.assertEqual(check.returncode, 1)
            self.assertIn("Cell 1 changed in PanCK", check.stderr)
            print("Negative control passed. A rehashed change to cell 1 PanCK was rejected.")


if __name__ == "__main__":
    unittest.main()
