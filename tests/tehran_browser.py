# SPDX-License-Identifier: MIT
"""Check the production Tehran map at the Pages subpath without accessing Overpass."""
import json
import os
import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright


INDEX = Path(__file__).resolve().parents[1] / "web" / "dist" / "tehran" / "index.json"
ENDPOINT = "https://overpass.private.coffee/api/interpreter"
ALTERNATIVE = "https://overpass-api.de/api/interpreter"
LAT, LON = 35.701255, 51.405269
WAY = 9_000_000_000_001


def check_width(page):
    page.evaluate("document.fonts.ready")
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= page.viewport_size["width"], (page.url, width, page.viewport_size)


def download(page, index):
    with page.expect_download() as saved:
        page.locator(".th-export").click()
    data = json.loads(saved.value.path().read_bytes())
    assert data["type"] == "FeatureCollection"
    assert data["snapshot_sha256"] == index["sha256"]
    assert data["snapshot_utc"] == index["timestamp"]
    assert data["attribution"] == index["attribution"]
    assert data["license"] == "ODbL-1.0"
    assert all(f["properties"]["verified"] is False for f in data["features"])
    return data


def check_snapshot(data, targets):
    assert "refresh" not in data
    expected = {t["id"]: [t["lon"], t["lat"]] for t in targets}
    assert len(data["features"]) == len(expected)
    for row in data["features"]:
        assert row["geometry"] == {"type": "Point", "coordinates": expected.pop(row["id"])}
        assert row["properties"]["source"] == "OSM Geofabrik"
        assert row["properties"]["as_of"] == data["snapshot_utc"]
    assert not expected


def check_photo(page, mobile, local):
    image = Image.new("RGB", (256, 256), "#a0a0a0")
    ImageDraw.Draw(image).line((105, 0, 105, 255), fill="#282828", width=2)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    panel = page.locator(".surface-check")
    panel.locator("summary").click()
    panel.locator('input[type=file]').first.set_input_files({
        "name": "synthetic.png", "mimeType": "image/png", "buffer": buffer.getvalue()})
    panel.get_by_role("button", name="بررسی محدوده").click()
    expect(panel.locator(".surface-status")).to_contain_text("ناحیه")
    overlay = panel.get_by_role("button", name="نشانه‌های نارنجی")
    expect(overlay).to_have_attribute("aria-pressed", "true")
    overlay.click()
    expect(overlay).to_have_attribute("aria-pressed", "false")
    learned = panel.get_by_role("button", name="مدل آموزش‌دیده")
    learned.click()
    expect(learned).to_have_attribute("aria-pressed", "true")
    expect(panel.locator(".surface-status")).to_have_text("")
    panel.get_by_role("button", name="بررسی محدوده").click()
    expect(panel.locator(".surface-status")).to_contain_text("ناحیه")
    expect(overlay).to_have_attribute("aria-pressed", "true")
    expect(panel.locator('input[type=file]').first).to_have_value("")
    assert not any(name.endswith(('.wasm', '.onnx')) for name in local)
    photo = INDEX.parents[1]/'evidence/203148109.webp'
    panel.locator('input[type=file]').first.set_input_files(photo)
    panel.get_by_test_id('local-onnx').click()
    cpu = panel.get_by_role('checkbox')
    if mobile:
        cpu.check()
    scan = panel.get_by_role("button", name="بررسی محدوده")
    scan.click()
    mask = panel.get_by_role('button', name='نمایش ماسک')
    expect(mask).to_be_visible(timeout=90000)
    expect(panel.locator('.surface-status')).to_contain_text(
        re.compile('WebAssembly' if mobile else 'WebAssembly|WebGPU'))
    assert {'tehran-sidewalk.onnx', 'fracture.onnx'} <= set(local)
    assert any(name.endswith('.wasm') for name in local)
    print('Browser inference', panel.locator('.surface-status').inner_text())
    mask.click()
    expect(mask).to_have_attribute('aria-pressed', 'false')
    panel.get_by_role('button', name='برش دستی کف').click()
    cpu.check()
    panel.get_by_role('button', name='کل عکس').click()
    scan.click()
    expect(mask).to_be_visible(timeout=30000)
    expect(panel.locator('.surface-status')).to_contain_text('WebAssembly')
    if not mobile:
        # A valid HTTP response with invalid model bytes must never yield an overlay.
        page.route('**/models/fracture.onnx', lambda route: route.fulfill(body=b'corrupt'))
        panel.get_by_role('button', name='تغییر محدوده').click()
        scan.click()
        expect(panel.locator('.surface-status')).to_contain_text('ممکن نشد', timeout=30000)
        expect(mask).to_have_count(0)
        page.unroute('**/models/fracture.onnx')
    check_width(page)
    panel.locator("summary").click()
    expect(panel.locator("canvas")).to_have_count(0)


def exercise(browser, base, index, mobile):
    viewport = {"width": 360, "height": 800} if mobile else {"width": 1440, "height": 960}
    page = browser.new_page(viewport=viewport, is_mobile=mobile, has_touch=mobile,
                            service_workers="block")
    page.set_default_timeout(10_000)
    errors, requests, local = [], [], []
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fixture = {"osm3s": {"timestamp_osm_base": timestamp}, "elements": [{
        "type": "way", "id": WAY, "nodes": [101, 102],
        "tags": {"highway": "footway", "footway": "sidewalk", "smoothness": "bad"},
        "geometry": [{"lat": LAT, "lon": LON}, {"lat": LAT + 0.0001, "lon": LON}],
    }]}

    def intercept(route):
        request = route.request
        if request.url.startswith(base) and request.method == "GET":
            local.append(Path(urlsplit(request.url).path).name)
            return route.continue_()
        if request.url in (ENDPOINT, ALTERNATIVE) and request.method == "POST":
            requests.append(parse_qs(request.post_data or ""))
            unavailable = mobile and request.url == ENDPOINT
            return route.fulfill(status=503 if unavailable else 200,
                                 headers={"Access-Control-Allow-Origin": "*"},
                                 json={} if unavailable else fixture)
        errors.append(f"Unexpected request {request.method} {request.url}")
        route.abort()

    page.route("**/*", intercept)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}")
            if r.status >= 400 and r.url != ENDPOINT else None)
    page.add_init_script("""window.policyErrors = [];
        document.addEventListener('securitypolicyviolation', e => window.policyErrors.push(e.violatedDirective));""")
    try:
        page.goto(base + ("#tehran" if mobile else ""))
        canvas = page.locator(".th-canvas canvas")
        expect(canvas).to_be_visible()
        expect(canvas).to_have_attribute("data-detail", "overview")
        page.wait_for_function("""() => {
            const c = document.querySelector('.th-canvas canvas');
            const sample = new OffscreenCanvas(64, 64).getContext('2d');
            sample.drawImage(c, 0, 0, 64, 64);
            const rgba = sample.getImageData(0, 0, 64, 64).data;
            return c.width > 200 && new Set(new Uint32Array(rgba.buffer)).size > 12;
        }""")
        tiles = {key + ".json" for key in index["tiles"]}
        assert {"index.json", "overview.json"} <= set(local)
        assert not tiles.intersection(local), "Detail loaded before selecting a location"
        assert not {"atlas.json", "study.json", "comparison.json", "streets.json"}.intersection(local)
        expect(page.locator(".th-stamp time")).to_have_attribute("datetime", index["timestamp"])
        check_width(page)

        select = page.locator(".th-filter select").first
        regions = select.locator("option").evaluate_all("opts => opts.map(o => o.value)")
        assert set(map(str, range(1, 23))) <= set(regions)
        initial = select.input_value()
        targets = index["candidates"]
        if targets:
            district = targets[0]["district"]
            select.select_option(str(district))
            subset = [t for t in targets if t["district"] == district]
            check_snapshot(download(page, index), subset)
            page.locator(".th-list button").first.click()
            expect(page.locator(".th-card")).to_be_visible()
            links = page.locator('.th-card a[href^="https://www.openstreetmap.org/way/"]')
            assert links.evaluate_all("items => items.map(a => +a.href.split('/').pop())") == subset[0]["ways"]
            expect(page.locator(".th-evidence code")).to_have_text(subset[0]["evidence"])
            expect(canvas).to_have_attribute("data-detail", "ready")
            assert tiles.intersection(local)
            select.select_option(initial)

        search = page.locator(".th-search input")
        search.fill(f"{LAT},{LON}")
        search.press("Enter")
        card = page.locator(".th-card")
        expect(card).to_contain_text(str(LAT))
        expect(canvas).to_have_attribute("data-detail", "ready")
        overlay = page.get_by_role("button", name="مسیرهای پیاده", exact=True)
        before = overlay.get_attribute("aria-pressed")
        for state in ("false" if before == "true" else "true", before):
            overlay.click()
            expect(overlay).to_have_attribute("aria-pressed", state)
        rect = canvas.bounding_box()
        at = {"x": rect["width"] / 2 + 35, "y": rect["height"] / 2 + 40}
        (canvas.tap if mobile else canvas.click)(position=at)
        expect(card).not_to_contain_text(str(LAT))
        canvas.press("Home")
        expect(canvas).to_have_attribute("data-detail", "overview")
        search.fill(f"{LAT},{LON}")
        search.press("Enter")
        expect(card).to_contain_text(str(LAT))
        expect(canvas).to_have_attribute("data-detail", "ready")
        check_photo(page, mobile, local)
        assert not requests, "Map interaction or private image analysis sent a request to Overpass"

        page.locator(".th-online").click()
        if mobile:
            expect(page.locator(".th-error")).to_be_visible()
            expect(page.locator(".th-live")).to_have_count(0)
            if targets:
                check_snapshot(download(page, index), targets)
            else:
                expect(page.locator(".th-export")).to_be_disabled()
        else:
            expect(page.locator(".th-live")).to_be_visible()
            data = download(page, index)
            assert data["refresh"]["timestamp"] == timestamp
            assert data["refresh"]["radius_m"] == 300
            fresh = [r["properties"] for r in data["features"] if r["properties"]["source"] == "OSM Overpass"]
            assert len(fresh) == 1 and fresh[0]["ways"] == [WAY]
            assert fresh[0]["kind"] == "rough" and fresh[0]["as_of"] == timestamp
        assert len(requests) == 1 and set(requests[0]) == {"data"}
        centers = re.findall(r"\(around:360,([\d.]+),([\d.]+)\)", requests[0]["data"][0])
        assert len(centers) == 1
        lat, lon = map(float, centers[0])
        assert abs(lat - LAT) <= 0.000006 and abs(lon - LON) <= 0.000006
        expect(canvas).to_have_attribute("data-detail", "ready")
        expect(card).to_contain_text(str(LAT))
        check_width(page)
        if mobile:
            page.locator(".th-provider select").select_option(label="Overpass-API.de")
            assert len(requests) == 1
            page.locator(".th-online").click()
            expect(page.locator(".th-live")).to_contain_text("Overpass-API.de")
            assert download(page, index)["refresh"]["provider"] == "Overpass-API.de"
            assert len(requests) == 2
        else:
            page.locator(".th-live button").click()
            expect(page.locator(".th-live")).to_have_count(0)
            if targets:
                check_snapshot(download(page, index), targets)
        assert not page.evaluate("window.policyErrors")
        assert not errors, errors
    finally:
        page.close()


def check_tehran(browser, base):
    index = json.loads(INDEX.read_bytes())
    for mobile in (False, True):
        exercise(browser, base, index, mobile)
    print("Tehran map passed (desktop, touch, private photo, GeoJSON, simulated Overpass success/outage)")


if __name__ == "__main__":
    from atlas_browser import serve

    with serve() as url, sync_playwright() as playwright:
        chromium = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), headless=True,
                                              args=["--enable-unsafe-swiftshader"])
        try:
            check_tehran(chromium, url)
        finally:
            chromium.close()
