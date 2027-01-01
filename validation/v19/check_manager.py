"""Exercise the GUI on the synthetic cohort. Chromium and Playwright are test-only."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def exercise_approval(p, wait):
    """Simulate a reviewer on one synthetic field. Release the approval afterwards."""
    form = p.locator("#bDetail .bm-decision")
    export = form.get_by_role("button", name="Export paired story")
    save = form.get_by_role("button", name="Save review")
    qc = form.get_by_label("Slide QC", exact=True)
    fit = form.get_by_label("H&E fit", exact=True)
    assert export.is_disabled()
    form.get_by_role("button", name="Inspect crop").click()
    wait("document.querySelectorAll('.bm-overlay img').length===2")
    form.get_by_label("H&E opacity").fill("70")
    qc.select_option("approved")
    fit.select_option("approved")
    assert save.is_disabled()
    form.locator("input[type=checkbox]").check()
    form.locator("textarea").fill("Synthetic UI test")
    save.click()
    wait("document.querySelector('#bDetail .bm-action')?.disabled===false")
    p.select_option("#bFilter", "approved")
    assert p.locator(".bm-card").count() == 1
    export.click()
    wait(
        "document.querySelector('.bm-story-path')?.textContent.endsWith('paired.html')",
        90000,
    )
    path = Path(form.locator(".bm-story-path").text_content().removeprefix("Saved "))
    assert path.is_file() and path.stat().st_size > 1000
    p.select_option("#bFilter", "he")
    qc.select_option("pending")
    fit.select_option("pending")
    form.locator("textarea").fill("")
    save.click()
    wait(
        "document.querySelector('#bDetail .bm-decision')?.textContent.includes('revision 2')"
    )
    assert export.is_disabled()


def exercise(p, args):
    base = args.output.resolve()
    base.mkdir(parents=True, exist_ok=True)
    errors = []
    p.on("pageerror", lambda err: errors.append(str(err)))
    p.set_default_timeout(15000)

    def shot(name):
        if args.snaps:
            p.screenshot(path=str(base / (name + ".png")))

    def wait(expr, timeout=40000):
        p.wait_for_function(
            "()=>!document.getElementById('bError').hidden || (" + expr + ")",
            timeout=timeout,
        )
        assert p.is_hidden("#bError"), p.inner_text("#bError")

    def download(sel, name):
        with p.expect_download(timeout=90000) as dl:
            p.click(sel)
        dl.value.save_as(base / name)

    def finish():
        wait(
            "!$('bBack').hidden && $('bProgress').textContent.includes('complete')",
            180000,
        )
        assert p.locator(".bm-task .failed").count() == 0

    def route(path):
        p.fill("#importPath", str(path.resolve()))
        p.click("#detectInput")
        p.click("#importContinue")
        p.wait_for_selector("#batchDialog")

    route(args.cohort / "batch.json")
    wait(
        "$('bTemplate').value==='plan' && document.querySelectorAll('.bm-specimen').length===4"
    )
    p.click("#bClose")
    p.reload()
    p.click("#batchOpen")
    p.wait_for_selector("#bTemplate option", state="attached")
    shot("blank")
    p.fill("#bSource", str(args.cohort.resolve()))
    p.click("#bLoad")
    wait("document.querySelectorAll('.bm-specimen').length===4")
    assert p.locator(".bm-specimen .he").count() == 4
    p.click(".bm-expand")
    shot("edit")
    p.click(".bm-expand")
    download("#bExcel", "samples.xlsx")
    download("#bCsv", "samples.csv")
    p.on("dialog", lambda d: d.accept())
    p.click("#bClose")
    with p.expect_response(lambda r: r.url.endswith("/batchInputs")) as rr:
        route(base / "samples.xlsx")
    assert len(rr.value.json()["slides"]) == 4
    p.wait_for_timeout(260)
    p.select_option("#bTemplate", "mask")
    p.fill("#bRam", "2")
    p.select_option("#bSlots", "2")
    p.click("#bSaveTemplate")
    p.fill("#bPresetName", "Two-cycle Orion")
    p.click("#bSaveName")
    wait("$('bTemplate').value.startsWith('saved')")
    p.select_option("#bTemplate", "standard")
    p.select_option("#bTemplate", label="Two-cycle Orion")
    assert p.input_value("#bAnalysis") == "quant"
    p.fill("#bOutput", str(base / "queue"))
    p.click("#bCheck")
    wait("$('bHint').textContent.startsWith('Checked 4')")
    shot("setup")
    download("#bSavePlan", "plan.json")
    assert len(json.loads((base / "plan.json").read_text())["slides"]) == 4
    p.locator("input[name=bmPilot]").nth(1).check()
    p.click("#bTest")
    finish()
    assert (
        "Orion-02" in p.inner_text("#bResults") and p.locator(".bm-task").count() == 1
    )
    print("One-slide pilot succeeded", flush=True)
    p.click("#bBack")
    p.click(".bm-expand")
    first_path = p.locator('.bm-specimen input[aria-label="Input"]').first
    original = first_path.input_value()
    first_path.fill(str(base / "missing-input.ome.tif"))
    p.click("#bStart")
    p.wait_for_selector("#bError")
    assert p.is_visible("#bSetup") and "not found" in p.inner_text("#bError")
    first_path.fill(original)
    p.click(".bm-expand")
    p.click("#bStart")
    wait("document.querySelectorAll('.bm-task').length===4")
    wait("document.querySelectorAll('.bm-task .running').length>=1")
    shot("running")
    p.click("#bPause")
    wait(
        "!$('bResume').hidden && $('bProgress').textContent.includes('paused')", 120000
    )
    shot("pause")
    print("Queue paused", flush=True)
    p.click("#bClose")
    p.reload()
    route(base / "queue")
    wait("!$('bResume').hidden && $('bProgress').textContent.includes('paused')")
    p.click("#bResume")
    finish()
    p.click("[data-btab=qc]")
    wait("document.querySelectorAll('.bm-card img').length===8", 90000)
    assert p.evaluate("""() => {
      const rows=Array.from(document.querySelectorAll('.bm-card'))
      return rows.every((r,i)=>rows.slice(i+1).every(other=>{
          const a=r.getBoundingClientRect(),b=other.getBoundingClientRect()
          return a.bottom<=b.top || a.right<=b.left || b.right<=a.left
      }))
    }""")
    shot("qc")
    if args.snaps:
        p.set_viewport_size(dict(width=1420, height=980))
        p.locator("#bLive").screenshot(path=str(base / "cohort-view.png"))
        p.set_viewport_size(dict(width=1366, height=768))
    p.select_option("#bFilter", "he")
    assert p.locator(".bm-card").count() == 4
    p.fill("#bSearch", "02")
    assert p.locator(".bm-card").count() == 1
    assert "awaiting review" in p.inner_text("#bDetail").lower()
    exercise_approval(p, wait)
    p.fill("#bSearch", "")
    download("#bDownloadHTML", "report.html")
    download("#bDownloadCSV", "cohort.csv")
    assert (base / "report.html").read_text().count("data:image/jpeg;base64,") == 8
    assert "Orion-03" in (base / "cohort.csv").read_text()
    for w, h in [(1024, 768), (390, 830), (1366, 768)]:
        p.set_viewport_size({"width": w, "height": h})
        for tab in ["queue", "setup", "qc"]:
            p.click("[data-btab=" + tab + "]")
            p.wait_for_timeout(160)
            if w == 390:
                shot(tab + "-mobile")
            assert p.evaluate(
                "()=>['batchDialog','bLive','bSetup','bResults','bDetail'].every(x=>$(x).scrollWidth<=$(x).clientWidth+1)"
            ), (tab, w)
    p.locator("#bDetail .bm-open").click()
    p.wait_for_function("v?.names.length===8 && !$('desk').hidden")
    p.click("#assemble summary")
    p.click("#goBatch")
    if args.exemplar:
        p.click("[data-btab=setup]")
        p.fill("#bOutput", str(args.exemplar.resolve()))
        p.click("#bInspect")
        wait("document.querySelectorAll('.bm-task').length===1")
        p.click("[data-btab=qc]")
        wait("document.querySelectorAll('.bm-card img').length===1", 90000)
        assert "25,874" in p.inner_text("#bResults")
        shot("exemplar")
    assert not errors, errors
    state = json.loads((base / "queue/batch.json").read_text())
    assert state["status"] == "complete"
    result = dict(
        executable="Start Mosaic Prep.exe" if args.standalone else "app.py",
        version=state["version"],
        passed=True,
        slides=len(state["slides"]),
        peak_parallel=state["peak_parallel"],
        stages=sum(len(s["done"]) for s in state["slides"]),
        reused=sum(len(s["skipped"]) for s in state["slides"]),
        pilot="Orion-02",
        thumbnails=8,
        paired_story_after_review=True,
        layouts=[390, 1024, 1366],
        browser=p.context.browser.version,
        exemplar_reopened=bool(args.exemplar),
    )
    print(json.dumps(result, indent=2))
    (base / "browser.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--chrome")
    parser.add_argument("--standalone", action="store_true")
    parser.add_argument("--exemplar", type=Path)
    parser.add_argument("--snaps", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as home, sync_playwright() as pw:
        command = (
            [str(ROOT.parent / "Start Mosaic Prep.exe")]
            if args.standalone
            else [args.python, "-u", str(ROOT / "app.py")]
        )
        proc = subprocess.Popen(
            command + ["--no-browser"],
            env={**os.environ, "HOME": home, "USERPROFILE": home},
            stdout=subprocess.PIPE,
        )
        try:
            url = proc.stdout.readline().decode().strip()
            assert url.startswith("http://127.0.0.1")
            # A small Windows pipe must not block a child that reports progress.
            reader = Thread(target=proc.stdout.read, daemon=True)
            reader.start()
            b = pw.chromium.launch(
                executable_path=args.chrome,
                args=["--disable-gpu", "--disable-dev-shm-usage"],
            )
            p = b.new_page(viewport={"width": 1366, "height": 768})
            p.goto(url)
            try:
                exercise(p, args)
            except Exception:
                if args.snaps:
                    p.screenshot(path=str(args.output / "failure.png"))
                print(
                    "Browser error",
                    p.locator("#bError").text_content(),
                    p.locator("#err").text_content()[:160],
                )
                raise
            finally:
                b.close()
        finally:
            if args.standalone and os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"], check=False
                )
            else:
                proc.terminate()
            proc.wait(timeout=20)
