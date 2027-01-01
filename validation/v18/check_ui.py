"""Exercise the actual loopback app with project copies and Playwright Chromium."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def fingerprints(folder):
    inputs = [
        folder / "project.json",
        folder / "analysis.json",
        folder / "adaptive" / "cells_review.csv",
    ]
    for sub in folder.glob("Cells-*"):
        inputs.extend([sub / "labels.tif", sub / "cells.csv"])
    return {
        f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in inputs
        if f.exists()
    }


def check(browser, url, projects, snaps):
    p = browser.new_page(viewport={"width": 1366, "height": 768})
    p.set_default_timeout(90000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)[:140]))
    p.on(
        "response", lambda r: errors.append(str(r.status)) if r.status >= 400 else None
    )

    def snap(name):
        if snaps:
            p.screenshot(path=str(snaps / (name + ".png")))

    def click(name):
        p.locator("#" + name).click()

    def rail(name):
        p.locator('[data-rail="' + name + '"]').click()

    def value(name):
        return p.locator("#" + name).text_content()

    def ready():
        p.wait_for_function(
            "!$('frame').hidden && $('wait').hidden && $('photo').complete"
        )
        assert p.is_hidden("#err"), value("err")

    def review_ready():
        p.wait_for_function(
            "!$('qcDesk').hasAttribute('aria-busy') && $('qdBusy').hidden",
            timeout=480000,
        )
        assert not value("qdError"), value("qdError")

    def signatures():
        return p.evaluate(
            "[rect.slice(),$('zoomPct').value,$('frame').style.transform]"
        )

    def sma():
        return p.locator("#marker7 i").evaluate(
            "e=>getComputedStyle(e).backgroundColor"
        )

    p.goto(url)
    p.wait_for_selector("#importPath")
    snap("import")
    results = {}
    for name, folder in projects.items():
        before = fingerprints(folder)
        if name != "orion":
            click("goImport")
        p.fill("#importPath", str(folder))
        click("detectInput")
        click("importContinue")
        p.wait_for_function("path=>v?.folder===path", arg=str(folder))
        ready()
        result = {"channels": p.locator("#list .item").count()}
        print(name, result, flush=True)
        snap(name + "-if")
        if name == "orion":
            assert result["channels"] == 8
            assert "679" in value("objectCount")
            color = sma()
            click("marker2")
            ready()
            assert sma() == color == "rgb(255, 79, 136)"
            p.press("#gain7", "ArrowRight")
            p.wait_for_timeout(250)
            ready()
            click("groupSave")
            p.fill("#groupName", "DNA and SMA")
            click("groupCommit")
            p.wait_for_selector("#groupDialog", state="hidden")
            click("reset")
            ready()
            p.reload()
            ready()
            p.select_option("#groupPick", "DNA and SMA")
            ready()
            assert p.input_value("#gain7") == "105"
            assert p.locator("#marker2").get_attribute("aria-pressed") == "false"
            click("reset")
            ready()
            click("heMode")
            ready()
            original = p.evaluate("$('comparisonPhoto').src")
            click("pairViewAlignment")
            ready()
            assert p.evaluate("$('comparisonPhoto').src") != original
            click("pairViewAlignment")
            ready()
            assert p.evaluate("$('comparisonPhoto').src") == original
            snap("orion-he")
            p.press("#divider", "ArrowRight")
            assert p.get_attribute("#divider", "aria-valuenow") == "55"
            click("zoomIn")
            p.wait_for_timeout(210)
            ready()
            b = p.locator("#stage").bounding_box()
            p.mouse.move(b["x"] + b["width"] * 0.3, b["y"] + b["height"] * 0.4)
            initial = signatures()
            p.mouse.down()
            p.mouse.move(
                b["x"] + b["width"] * 0.38, b["y"] + b["height"] * 0.4, steps=5
            )
            p.mouse.up()
            ready()
            position = signatures()
            assert initial != position
            rail("measure")
            click("pinPoint")
            click("analyze")
            p.select_option("#model", "watershed")
            click("preview")
            p.wait_for_selector("#trialImage")
            result["preview"] = value("trialCount")
            click("close")
            assert signatures() == position
            rail("channels")
            click("goImport")
            click("importBack")
            ready()
            assert signatures() == position
            for width, height in [(1024, 768), (1280, 720), (390, 830), (1366, 768)]:
                p.set_viewport_size(dict(width=width, height=height))
                p.wait_for_timeout(240)
                ready()
                assert p.evaluate("document.documentElement.scrollWidth") <= width
                snap("layout-" + str(width))
            click("fit")
            ready()
        rail("review")
        review_ready()
        if name == "full":
            assert result["channels"] == 40
            click("qdScan")
            review_ready()
        p.wait_for_selector("#qdN")
        result["fields"] = int(value("qdN"))
        result["flagged"] = int(value("qdNF"))
        print(name, result, flush=True)
        assert result["fields"] == {"exemplar": 60, "orion": 1, "full": 270}[name]
        if name == "orion":
            click("iqOpen")
            p.fill("#iqGrid", "2")
            click("iqScan")
            p.wait_for_selector("#iqReady")
            click("close")
            click("lastSurveySummary")
            assert "4 windows" in value("surveyStats")
            click("surveyJump")
            ready()
            result["image_qc_windows"] = 4
        click("qdFlag" if result["flagged"] else "qdNext")
        review_ready()
        ready()
        if name == "full":
            assert "Flagged" in value("qdReason")
            here = signatures()
            click("localContrast")
            ready()
            assert p.get_attribute("#localContrast", "aria-pressed") == "true"
            assert signatures() == here
            snap("flagged-local")
            click("localContrast")
            ready()
        p.fill("#qdNote", "Recheck tissue edge")
        click("qdRevisit")
        review_ready()
        snap(name + "-review")
        assert value("qdNR") == "1"
        if name == "exemplar":
            click("qdCandidate")
            review_ready()
            ready()
            assert "Possible loss" in value("qdTitle")
            click("qdAccept")
            review_ready()
        p.reload()
        ready()
        rail("review")
        review_ready()
        assert value("qdNR") == "1" and int(value("qdN")) == result["fields"]
        if name == "orion":
            assert p.is_visible("#lastSurveySummary")
        click("qdReturnField")
        review_ready()
        assert p.input_value("#qdNote") == "Recheck tissue edge"
        click("jumpShare")
        p.wait_for_function("$('decisionCount').textContent.includes('1 to revisit')")
        result["decisions"] = value("decisionCount")
        snap(name + "-share")
        if name == "orion":
            click("data")
            click("write")
            p.wait_for_selector("#goData")
            out = Path(value("reviewPath"))
            table = out / "cells.csv"
            assert (
                table.is_file() and sum(1 for _ in table.open(encoding="utf8")) == 680
            )
            result["data_rows"] = 679
            click("close")
        assert before == fingerprints(folder)
        result["unchanged_files"] = len(before)
        results[name] = result
    assert not errors, errors
    p.close()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orion", type=Path, required=True)
    parser.add_argument("--exemplar", type=Path)
    parser.add_argument("--full", type=Path)
    parser.add_argument("--snaps", type=Path)
    parser.add_argument("--chrome")
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    if args.snaps:
        args.snaps.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        projects = {}
        for name in ("orion", "exemplar", "full"):
            folder = getattr(args, name)
            if folder:
                projects[name] = shutil.copytree(
                    folder,
                    Path(temp) / name,
                    ignore=shutil.ignore_patterns(
                        ".prep-*", "Review-*", ".story-cache"
                    ),
                )
        browser = pw.chromium.launch(
            executable_path=args.chrome,
            args=["--disable-gpu", "--disable-dev-shm-usage"],
        )
        proc = subprocess.Popen(
            [args.python, "-u", str(ROOT / "app.py"), "--no-browser"],
            stdout=subprocess.PIPE,
        )
        try:
            url = proc.stdout.readline().decode().strip()
            assert url.startswith("http://127.0.0.1")
            print(json.dumps(check(browser, url, projects, args.snaps), indent=2))
        finally:
            browser.close()
            proc.terminate()
            proc.wait()
