# SPDX-License-Identifier: MIT
"""Check the actual dated map comparison and a simulated same-epoch Overpass response."""
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from tehran_browser import ENDPOINT, LAT, LON, WAY, check_width


def check_map_changes(browser, base):
    archive = json.loads((Path(__file__).resolve().parents[1] / "docs/open-data/tehran-baseline.json").read_bytes())
    page = browser.new_page(viewport={"width": 360, "height": 800}, service_workers="block")
    page.set_default_timeout(12_000)
    errors = []
    fixture = {"elements": [{"type": "way", "id": WAY, "nodes": [101, 102],
        "tags": {"highway": "footway", "footway": "sidewalk", "smoothness": "bad"},
        "geometry": [{"lat": LAT, "lon": LON}, {"lat": LAT + 0.0001, "lon": LON}]}]}

    def intercept(route):
        if route.request.url.startswith(base) and route.request.method == "GET":
            return route.continue_()
        if route.request.url == ENDPOINT and route.request.method == "POST" and "osm3s" in fixture:
            return route.fulfill(headers={"Access-Control-Allow-Origin": "*"}, json=fixture)
        errors.append("Unexpected request " + route.request.url)
        route.abort()

    page.route("**/*", intercept)
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        with page.expect_response("**/tehran/index.json") as response:
            page.goto(base + "#tehran")
        city = response.value.json()
        panel = page.get_by_test_id("map-changes")
        summary = panel.locator("summary")
        summary.click()
        export = page.get_by_test_id("map-diff-export")
        if archive["timestamp"] < city["timestamp"] and archive["sha256"] != city["sha256"]:
            with page.expect_download() as pending:
                export.click()
            data = json.loads(pending.value.path().read_bytes())
            assert data["from_sha256"] == archive["sha256"] and data["to_sha256"] == city["sha256"]
            assert data["scope"] == "Tehran" and data["to"] == city["timestamp"]
            assert data["from"] == archive["timestamp"]
            old = {r["id"] for r in archive["candidates"]}
            new = {r["id"] for r in city["candidates"]}
            rows = data["features"]
            assert all(r["properties"]["verified"] is False for r in rows)
            assert {r["id"] for r in rows if r["properties"]["change"] == "added"} == new - old
            assert {r["id"] for r in rows if r["properties"]["change"] == "removed"} == old - new
            if rows:
                panel.locator(".th-diff-pin").first.click()
                expect(page.locator(".th-card")).to_be_visible()
        else:
            expect(export).to_have_count(0)
        check_width(page)
        fixture["osm3s"] = {"timestamp_osm_base": city["timestamp"]}
        search = page.locator(".th-search input")
        search.fill(f"{LAT},{LON}")
        search.press("Enter")
        expect(page.locator(".th-card")).to_contain_text(str(LAT))
        page.locator(".th-online").click()
        expect(page.locator(".th-live")).to_be_visible()
        summary.click()
        expect(panel.locator("[role=status]")).to_contain_text("زمان متفاوت")
        expect(export).to_have_count(0)
        assert not errors, errors
    finally:
        page.close()


if __name__ == "__main__":
    from atlas_browser import serve

    with serve() as url, sync_playwright() as playwright:
        engine = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), headless=True)
        try:
            check_map_changes(engine, url)
        finally:
            engine.close()
    print("Dated map comparison passed")
