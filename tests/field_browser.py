# SPDX-License-Identifier: MIT
"""Exercise synthetic blind review files on the production Pages build."""
import json
import os

from playwright.sync_api import expect, sync_playwright


def sample(key=False):
    data = dict(type="FeatureCollection", credit="© OpenStreetMap contributors · ODbL 1.0",
                licence="https://opendatacommons.org/licenses/odbl/1-0/", timestamp="2025-01-01T00:00:00Z",
                snapshot_sha256="a" * 64, features=[])
    for i in (901, 902):
        ref = f"TH-{i}"
        props = dict(review_id=ref, district=5)
        if key:
            props.update(id=f"absent-{i}", kind="absent", ways=[i], verified=False)
        else:
            props.update(visit_date="", street_side="", visibility="", sidewalk="", continuity="",
                         surface="", obstacle="", photo_code="", notes="")
        data["features"].append(dict(type="Feature", id=ref, properties=props,
                                     geometry=dict(type="Point", coordinates=[51.3, 35.7 + (i-900)/100])))
    return data


def upload(page, field, data, name):
    page.get_by_test_id("field-" + field).set_input_files({
        "name": name, "mimeType": "application/geo+json", "buffer": json.dumps(data).encode()})


def receive(page, button):
    with page.expect_download() as pending:
        button.click()
    return json.loads(pending.value.path().read_bytes())


def check_changes(page):
    page.set_viewport_size({"width": 360, "height": 800})
    page.get_by_test_id("field-changes").click()
    upload(page, "round-Key", sample(True), "Key.geojson")
    template = receive(page, page.get_by_test_id("follow-up-A"))
    assert template == sample()
    for i, (when, role) in enumerate(((1, "A"), (1, "B"), (2, "A"), (2, "B"))):
        sheet = dict(sample(), reviewer=role, locked=True, session=f"00000000-0000-4000-8000-00000000000{i}")
        sheet["features"][0]["properties"].update(
            visit_date=f"2025-01-0{when + 1}", street_side="هر دو ضلع", visibility="کامل",
            sidewalk="دارد", continuity="قطع فیزیکی" if when == 2 else "پیوسته",
            surface="سالم", obstacle="ندارد", notes="خصوصی", photo_code="PRIVATE")
        upload(page, f"round-{when}-{role}", sheet, f"Review-{role}-final.geojson")
    attest = page.get_by_test_id("rounds-attest")
    expect(page.get_by_test_id("changes-export")).to_have_count(0)
    attest.check()
    button = page.get_by_test_id("changes-refer")
    expect(button).to_be_disabled()
    row = page.get_by_test_id("change-TH-901")
    row.locator("summary").click()
    expect(row).to_contain_text("نشانهٔ تازه")
    row.locator("input").check()
    expect(page.get_by_test_id("change-TH-902").locator("input")).to_have_count(0)
    result = receive(page, button)
    assert [p["id"] for p in result["features"]] == ["TH-901"]
    assert result["features"][0]["properties"]["after"] == ["gap"]
    assert "PRIVATE" not in str(result) and "خصوصی" not in str(result)
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    full = receive(page, page.get_by_test_id("changes-export"))
    assert full["features"][1]["properties"]["change"] == "unresolved"
    assert "after" not in full["features"][1]["properties"]
    attest.uncheck()
    attest.check()
    expect(button).to_be_disabled()
    upload(page, "round-2-B", dict(sheet, locked=False), "Review-B-draft.geojson")
    expect(page.locator(".field-review [role=alert]")).to_be_visible()
    expect(button).to_have_count(0)
    expect(attest).to_have_count(0)


def check_drawing(page):
    page.get_by_test_id('field-masks').click()
    editor = page.locator('.fr-mask')
    canvas = editor.locator('canvas')
    expect(canvas).to_have_attribute('data-ready', 'ready')
    expect(editor.locator('option')).to_have_count(59)
    image_id = int(editor.locator('select').input_value())
    button = editor.get_by_role('button', name='دریافت ماسک JSON')
    expect(button).to_be_disabled()
    canvas.press('Enter')
    expect(page.get_by_test_id('field-review')).to_be_disabled()
    editor.get_by_role('button', name='واگرد').click()
    expect(button).to_be_disabled()
    canvas.press('Enter')
    editor.get_by_role('button', name='غیرپیاده‌رو', exact=True).click()
    canvas.click(position={'x': 12, 'y': 20})
    editor.get_by_label('شناسهٔ مستعار بازبین').fill('test-only')
    editor.get_by_label('مجوز ماسک').fill('test-only')
    expect(button).to_be_disabled()
    editor.get_by_role('checkbox').check()
    with page.expect_download() as pending:
        button.click()
    file = pending.value.path()
    doc = json.loads(file.read_bytes())
    assert doc['id'] == image_id and doc['humanReviewed']
    assert {row[-1] for row in doc['runs']} == {0, 1}
    # Feed disposable browser fixtures into the same importer used for fieldwork.
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.p6_import import convert
    with TemporaryDirectory() as tmp:
        manifest = convert(Path(tmp)/'checked', [file])
        assert json.loads(manifest.read_bytes())['rows'][0]['imageSha256'] == doc['imageSha256']
    expect(page.get_by_test_id('field-review')).to_be_enabled()
    assert page.evaluate('document.documentElement.scrollWidth') <= 360


def check_field(browser, base):
    page = browser.new_page(viewport={"width": 360, "height": 800}, service_workers="block")
    page.set_default_timeout(10_000)
    errors = []

    def local_only(route):
        req = route.request
        if req.method == "GET" and req.url.startswith(base) and not req.url.endswith((".json", ".geojson")):
            return route.continue_()
        errors.append("Unexpected review request " + req.url)
        route.abort()

    page.route("**/*", local_only)
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        page.goto(base + "#field")
        upload(page, "A", sample(True), "Key.geojson")
        expect(page.locator(".field-review [role=alert]")).to_be_visible()
        finals = {}
        for role, surface in (("A", "ترک"), ("B", "شکستگی")):
            upload(page, role, sample(), f"Review-{role}.geojson")
            page.locator("[name=visit_date]").fill("2025-01-02")
            for key, value in dict(street_side="هر دو ضلع", visibility="کامل", sidewalk="دارد",
                                   continuity="پیوسته", surface=surface, obstacle="ندارد").items():
                page.locator(f"[name={key}]").select_option(value)
            page.locator("[name=photo_code]").fill("TEST-9")
            expect(page.get_by_test_id("field-analyst")).to_be_disabled()
            expect(page.get_by_test_id("field-changes")).to_be_disabled()
            draft = receive(page, page.get_by_test_id("field-export"))
            assert not draft["locked"] and draft["reviewer"] == role
            assert draft["features"][0]["properties"]["surface"] == surface
            assert "kind" not in draft["features"][0]["properties"]
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth") <= 360
            page.get_by_role("button", name="بستن برگه").click()
            upload(page, role, draft, f"Review-{role}-draft.geojson")
            expect(page.locator("[name=photo_code]")).to_have_value("TEST-9")
            final = receive(page, page.get_by_test_id("field-lock"))
            assert final["locked"] and final["session"] == draft["session"]
            expect(page.locator("[name=visit_date]")).to_be_disabled()
            finals[role] = final
            page.get_by_role("button", name="بستن برگه").click()
        page.set_viewport_size({"width": 1320, "height": 840})
        page.get_by_test_id("field-analyst").click()
        upload(page, "analysis-A", finals["A"], "A.geojson")
        duplicate = dict(finals["B"], session=finals["A"]["session"])
        upload(page, "analysis-B", duplicate, "B.geojson")
        upload(page, "analysis-Key", sample(True), "Key.geojson")
        alert = page.locator(".field-review [role=alert]")
        expect(alert).to_contain_text("دو جلسه")
        upload(page, "analysis-B", finals["B"], "B.geojson")
        expect(page.locator(".fr-confirm")).to_be_visible()
        wrong = sample(True)
        wrong["features"][1]["geometry"]["coordinates"][0] += 0.0001
        upload(page, "analysis-Key", wrong, "Key.geojson")
        expect(alert).to_contain_text("مختصات")
        upload(page, "analysis-Key", sample(True), "Key.geojson")
        page.locator(".fr-confirm input").check()
        expect(page.locator(".field-review details")).to_have_count(2)
        expect(page.locator(".field-review details").first).to_contain_text("داوری سوم")
        expect(page.locator(".field-review details").last).to_contain_text("ثبت ناتمام")
        queue = receive(page, page.get_by_role("button", name="برگهٔ ناشناس داور سوم"))
        assert queue["features"] == sample()["features"][:1]
        expect(page.locator(".fr-findings")).to_contain_text("نمونهٔ واجد شرایط وجود ندارد")
        c = dict(queue, reviewer="C", locked=True, session="00000000-0000-4000-8000-000000000003")
        c["features"][0]["properties"].update(visit_date="2025-01-03", street_side="هر دو ضلع",
            visibility="کامل", sidewalk="دارد", continuity="پیوسته", surface="ناهمواری", obstacle="ندارد")
        upload(page, "analysis-C", c, "Review-C-final.geojson")
        page.locator(".field-review details summary").first.click()
        expect(page.locator(".fr-opinion")).to_have_count(0)
        page.locator(".fr-third input[type=checkbox]").check()
        expect(page.locator(".fr-opinion")).to_contain_text("ناهمواری")
        expect(page.locator(".field-review details").first).to_contain_text("داوری سوم")
        check_changes(page)
        check_drawing(page)
        assert not page.evaluate("localStorage.length || sessionStorage.length")
        assert not errors, errors
    finally:
        page.close()


if __name__ == "__main__":
    from atlas_browser import serve

    with serve() as url, sync_playwright() as playwright:
        engine = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), headless=True)
        try:
            check_field(engine, url)
        finally:
            engine.close()
    print("Field review smoke passed")
