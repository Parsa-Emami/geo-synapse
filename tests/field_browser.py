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
