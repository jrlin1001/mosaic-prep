"""Exercise the rendered stable tutorial and compare both tables to source data."""
import csv
import os
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
docs = ROOT / "docs"
records = ROOT / "validation/v20"
results = json.loads((records / "windows-rtx3060/report.json").read_bytes())["results"]
with (records / "colab-t4/timings.csv").open(encoding="utf-8-sig") as source:
    timings = list(csv.reader(source))[1:]

def check(page, name):
    page.goto((docs / name).as_uri())
    missing = page.evaluate("""() => [...document.querySelectorAll('a[href^="#"]')]
        .filter(a => !document.getElementById(a.hash.slice(1))).map(a => a.hash)""")
    assert not missing, (name, missing)
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    print(name, page.viewport_size, "horizontal overflow", overflow)
    if name == "benchmark-v2.html":
        assert overflow <= 1
    for href in page.locator('a[href*="/releases/download/"]').evaluate_all("links=>links.map(a=>a.href)"):
        assert "v2.0.0-rc.1/" not in href, href

with sync_playwright() as play:
    chrome = os.getenv("PREP_CHROME")
    browser = play.chromium.launch(executable_path=chrome) if chrome else play.chromium.launch(channel="chrome")
    for width in (375, 1280):
        page = browser.new_page(viewport={"width":width,"height":900})
        page.set_default_timeout(8000)
        check(page, "index.html")
        for anchor in ("demo", "general-qc", "seams", "multiscale"):
            assert page.locator(f'aside a[href="#{anchor}"]').count() == 1
        assert page.locator(".tour-links button").count() == 8
        assert page.locator("#tour-transcript p").count() == 20
        if page.evaluate('document.querySelector("video").canPlayType(\'video/mp4; codecs="avc1.640028"\')'):
            page.wait_for_function('document.querySelector("video").duration === 120')
            page.locator('.tour-links button[data-at="42"]').click()
            page.wait_for_function("""() => {
                const v=document.querySelector("video");
                return !v.paused && v.currentTime > 42 && v.currentTime < 48 && v.videoWidth===1600;
            }""")
            page.locator('video').evaluate('v=>v.pause()')
        links = page.locator("[data-windows]").all()
        assert len(links) == 2
        assert all(a.get_attribute("href").endswith("/v2.2.0/Mosaic-Prep-2.2.0-Windows-x64.zip") for a in links)
        assert page.locator("aside ol li:not(.aside-demo)").count() == 10
        assert "2.2.0" in page.title()
        assert page.locator("#example-cycle option").count() == 9
        with (ROOT / "validation/v21/rotation.csv").open() as src:
            for r in list(csv.DictReader(src))[1:]:
                page.locator("#example-cycle").select_option(r["cycle"])
                msg = page.locator("#example-result").inner_text()
                assert f"{float(r['angle_deg']):+.5f}°" in msg
                assert f"{float(r['corner_px']):.3f} px" in msg
                assert ("applied" in msg) == (r["status"] == "corrected")
        page.locator("#batch-storage summary").click()
        assert "--mask-compression compact" in page.locator("#batch-storage pre").inner_text()
        assert page.locator("#batch-storage pre").is_visible()
        assert page.locator('#colab a[href$="Mosaic_Prep_2.2.0_Exemplar002.ipynb"]').count() == 1
        page.locator("#repeat-cuda summary").click()
        assert "windows_gpu.py" in page.locator("#repeat-cuda pre").inner_text()
        assert page.locator("#repeat-cuda pre").is_visible()
        check(page, "benchmark-22.html")
        assert page.locator("a[download]").count() == 6
        assert page.locator("img").count() == 80
        check(page, "benchmark-v2.html")
        rows22 = page.locator("#v22 tbody tr")
        with (ROOT / "validation/v22/comparison.csv").open() as src:
            times = list(csv.DictReader(src))
        assert rows22.count() == len(times) == 7
        for i, row in enumerate(times):
            cells = rows22.nth(i).locator("td").all_inner_texts()
            a, b = float(row["v21"]), float(row["v22"])
            assert list(map(float, cells[:2])) == [a, b]
            assert cells[2] == f"{(b/a-1)*100:+.1f}%"

        page.locator('.jump a[href="#v21"]').click()
        assert page.url.endswith("#v21")
        rows21 = page.locator("#v21 tbody tr")
        with (ROOT / "validation/v21/timing_comparison.csv").open() as src:
            values21 = list(csv.DictReader(src))
        assert rows21.count() == len(values21) == 4
        for i, row in enumerate(values21):
            cells = rows21.nth(i).locator("td").all_inner_texts()
            assert [float(v) for v in cells[:2]] == [float(row["v20_wall_s"]),float(row["wall_s"])]
        assert "340.085" in page.locator("#v21 tfoot").inner_text()
        assert page.locator('#v21 a[href$="Mosaic_Prep_2.1.0_GPU_Results.zip"]').count() == 1
        win = page.locator("#windows tbody tr")
        assert win.count() == 4
        for i, key in enumerate(("exemplar002", "batch24", "quick50")):
            values = win.nth(i).locator("td").all_inner_texts()
            assert int(values[1].replace(",", "")) == results[key]["means_checked"]
            assert float(values[2]) == results[key]["check_seconds"]
        page.locator('.jump a[href="#colab"]').click()
        assert page.url.endswith("#colab")
        rows = page.locator("#colab tbody tr")
        assert rows.count() == len(timings) == 6
        for i, row in enumerate(timings):
            values = rows.nth(i).locator("td").all_inner_texts()
            for value, expected in zip(values[:3], row[2:5], strict=True):
                assert abs(float(value.rstrip("×").replace(",", ""))-float(expected)) <= .005
        page.locator("details summary").click()
        assert page.locator("details p").is_visible()
        check(page, "batch24.html")
        assert page.locator("select option").count() == 24
        page.locator("#only").click()
        assert page.locator("select option").count() == 6
        page.close()
    browser.close()
print("Stable Windows links, tutorial navigation, validation tables and Batch24 controls passed.")
