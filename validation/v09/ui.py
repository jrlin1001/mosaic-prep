"""Run the browser checks against a temporary copy of the Exemplar-002 append-002 project."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright


def exercise(page, base, screenshot):
    page.set_default_timeout(100_000)
    page.set_viewport_size({"width": 1440, "height": 960})
    problems = []
    page.on("pageerror", lambda err: problems.append(str(err)))
    page.on(
        "response", lambda r: problems.append(r.status) if r.status >= 400 else None
    )

    def q(name):
        return page.locator("#" + name)

    def ready():
        q("qLoading").wait_for(state="hidden")
        assert not q("qError").is_visible(), q("qError").text_content()

    with page.context.expect_page() as popup:
        q("cycleReport").click()
    report = popup.value
    report.wait_for_load_state()
    assert "DNA_10" in report.locator("body").text_content()
    report.close()
    q("qcOpen").click()
    expect(q("qMov")).to_have_value("36")
    ready()
    q("qScan").click()
    q("qList").wait_for()
    ready()
    expect(q("qLoss")).to_be_enabled()
    q("qLoss").check()
    print(q("qSummary").text_content(), q("qCells").text_content(), flush=True)
    assert "233" in q("qCells").text_content()
    if screenshot:
        page.screenshot(path=screenshot)
    q("qScope").select_option("local")
    ready()
    q("qAuto").click()
    q("qPoints").locator("option").nth(26).wait_for(state="attached")
    ready()
    assert q("qPoints").locator("option").count() == 27
    expect(q("qLoss")).to_be_disabled()
    expect(q("qSave")).to_be_enabled()
    q("qUndo").click()
    ready()
    q("qPlace").click()
    q("qMap").click()
    ready()
    q("qDX").fill("0.5")
    expect(q("qSave")).to_be_enabled(timeout=30000)
    q("qRemove").click()
    ready()
    expect(q("qSave")).to_be_disabled()
    q("qClose").click()
    q("batchOpen").click()
    q("bOutput").fill(str(base.parent / "batch"))
    page.locator(".bSlide .path").fill(str(base))
    page.locator(".bSlide .story").uncheck()
    q("bAdd").click()
    page.locator(".bSlide .path").last.fill(str(base))
    page.locator(".bSlide .story").last.uncheck()
    q("bStart").click()
    q("bPause").click()
    expect(q("bProgress")).to_contain_text("paused", timeout=90000)
    q("bClose").click()
    q("batchOpen").click()
    q("bInspect").click()
    q("bResume").click()
    expect(q("bProgress")).to_contain_text("complete", timeout=90000)
    print(q("bResults").text_content(), flush=True)
    assert page.locator(".bResult button").count() == 2
    assert not problems, problems


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--chromium")
    p.add_argument("--screenshot", type=Path)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        base = Path(tmp) / "project"
        shutil.copytree(a.project, base)
        browser = pw.chromium.launch(executable_path=a.chromium)
        command = [
            a.python,
            "-u",
            str(Path(__file__).resolve().parents[2] / "app.py"),
            "--project",
            str(base),
            "--no-browser",
            "--device",
            "cpu",
        ]
        app = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
        try:
            page = browser.new_page()
            page.goto(app.stdout.readline().strip())
            exercise(page, base, a.screenshot)
        finally:
            browser.close()
            app.terminate()
            app.wait()


if __name__ == "__main__":
    main()
