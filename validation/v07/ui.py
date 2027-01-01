"""Chromium smoke test on a virtual Exemplar-001 project, using temporary revisions.

Install Playwright and its Chromium in the Python environment that runs this test.
Use --python to select a separate Mosaic Prep environment when necessary.
"""

import argparse
import csv
import json
import math
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def exercise(page, screenshot):
    page.set_default_timeout(60_000)
    page.set_viewport_size({"width": 1440, "height": 900})
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on(
        "response", lambda r: problems.append(r.status) if r.status >= 400 else None
    )

    def q(name):
        return page.locator("#" + name)

    def ready():
        q("qLoading").wait_for(state="hidden")
        assert not q("qError").is_visible(), q("qError").text_content()

    def scan():
        q("qcOpen").click()
        expect(q("qRef")).to_have_value("0")
        expect(q("qMov")).to_have_value("36")
        ready()
        q("qScan").click()
        q("qList").wait_for()
        ready()
        with Path(q("qCSV").text_content()).open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 6
        print(q("qSummary").text_content(), q("qHint").text_content(), flush=True)
        return sum(r["flag"] == "True" for r in rows), statistics.median(
            float(r["shift"]) for r in rows
        )

    def save():
        q("qSave").click()
        q("details").wait_for()
        folder = Path(q("location").text_content())
        q("close").click()
        return json.loads((folder / "project.json").read_text(encoding="utf8"))[
            "registration_edits"
        ][-1]

    flags, baseline = scan()
    assert flags == 0 and baseline < 0.5
    if screenshot:
        page.mouse.move(1, 1)
        page.screenshot(path=screenshot)
    q("qMode").select_option(value="split")
    q("qMap").click()
    ready()
    assert "Native" in q("qZoom").text_content()
    q("qMode").select_option(value="blink")
    expect(q("qMix")).to_be_disabled()
    q("qMode").select_option(value="overlay")
    q("qList").locator("button").first.click()
    ready()
    q("qScope").select_option(value="tile")
    q("qDX").fill("2")
    expect(q("qSave")).to_be_enabled(timeout=60_000)
    q("qUndo").click()
    q("qScope").select_option(value="cycle")
    ready()
    q("qDX").fill("4")
    q("qDY").fill("-3")
    applied = save()
    assert applied["field"] is None and applied["dx"] == 4 and applied["dy"] == -3
    flags, shifted = scan()
    assert flags == 6 and abs(shifted - 5) < 0.5
    q("qAuto").click()
    correction = save()
    error = math.hypot(4 + correction["dx"], -3 + correction["dy"])
    assert error < 0.5
    flags, recovered = scan()
    assert flags == 0 and recovered < 0.5
    assert not problems, problems
    print(f"Recovered within {error:.3f} px of original positions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--chromium")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    script = Path(__file__).resolve().parents[2] / "app.py"
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        copy = Path(tmp) / "base"
        copy.mkdir()
        for path in [args.project / "project.json", *args.project.glob("flat_*.tif")]:
            shutil.copy2(path, copy / path.name)
        browser = pw.chromium.launch(executable_path=args.chromium)
        command = [
            args.python,
            "-u",
            str(script),
            "--project",
            str(copy),
            "--no-browser",
            "--device",
            "cpu",
        ]
        app = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
        try:
            page = browser.new_page()
            page.goto(app.stdout.readline().strip())
            exercise(page, args.screenshot)
        finally:
            browser.close()
            app.terminate()
            app.wait()


if __name__ == "__main__":
    main()
