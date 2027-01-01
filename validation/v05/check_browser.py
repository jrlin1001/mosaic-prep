"""Optional browser test for the new review path. Install Playwright + Chromium separately."""

import json, os, sys, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright

app = subprocess.Popen(
    [
        sys.executable,
        "-u",
        str(Path(__file__).resolve().parents[2] / "app.py"),
        "--project",
        "Extended",
        "--no-browser",
    ],
    stdout=subprocess.PIPE,
)
try:
    url = app.stdout.readline().decode().strip()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        c = browser.new_context(viewport={"width": 1440, "height": 930})
        p = c.new_page()
        p.goto(url)
        p.locator("#data").click()
        p.locator("#resume").click()
        with c.expect_page() as opened:
            p.locator("#goData").click()
        d = opened.value
        d.wait_for_load_state("domcontentloaded")
        link = d.url
        for _ in range(120):
            d.wait_for_timeout(1000)
            state = c.request.get(link + "state").json()
            if state.get("ready") or state.get("error"):
                break
        assert state["ready"] and state["dataset"]["rows"] == 43175
        assert state["dataset"]["maskSize"] == [6192, 6225]
        assert "CD8A" in state["dataset"]["columns"]
        assert not state["dataset"]["unmatchedChannels"]
        cfg = c.request.get(link + "config").json()
        assert "nuclei" in cfg["inputs"] and cfg["writableCsv"]
        ans = c.request.post(
            link + "command", data={"ids": [1, 43175], "colorBy": "CD8A"}
        ).json()
        for _ in range(50):
            d.wait_for_timeout(350)
            state = c.request.get(link + "state").json()
            if state["applied"] == ans["revision"]:
                break
        assert (
            state["ids"] == [1, 43175]
            and state["colorBy"] == "CD8A"
            and state["applied"] == ans["revision"]
        )
        out = {k: state[k] for k in ["version", "ready", "ids", "colorBy", "applied"]}
        out["dataset"] = {
            k: state["dataset"][k]
            for k in [
                "width",
                "height",
                "rows",
                "maskSize",
                "bounds",
                "scale",
                "idColumn",
                "columns",
                "unmatchedChannels",
            ]
        }
        path = (
            "browser_native.json"
            if "tif" in cfg["inputs"]["story"]["name"]
            else "browser.json"
        )
        Path(path).write_text(json.dumps(out, indent=2))
        browser.close()
finally:
    app.terminate()
    app.wait(timeout=15)
