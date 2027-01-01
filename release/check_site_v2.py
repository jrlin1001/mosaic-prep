"""Exercise the rendered stable tutorial and compare both tables to source data."""
import csv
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
    browser = play.chromium.launch(channel="chrome")
    for width in (375, 1280):
        page = browser.new_page(viewport={"width":width,"height":900})
        page.set_default_timeout(8000)
        check(page, "index.html")
        links = page.locator("[data-windows]").all()
        assert len(links) == 2
        assert all(a.get_attribute("href").endswith("/v2.0.0/Mosaic-Prep-2.0.0-Windows-x64.zip") for a in links)
        assert page.locator("aside ol li:not(.aside-demo)").count() == 10
        page.locator("#repeat-cuda summary").click()
        assert "windows_gpu.py" in page.locator("#repeat-cuda pre").inner_text()
        assert page.locator("#repeat-cuda pre").is_visible()
        check(page, "benchmark-v2.html")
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
