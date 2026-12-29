# SPDX-License-Identifier: MIT
"""Run after building web/. Check the static Pages app without a backend or network."""
import hashlib
import json
import os
import sys
import tempfile
import threading
from contextlib import contextmanager
from functools import cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DIST = ROOT / "web" / "dist"
REPORT = DIST / "data" / "comparison.json"


class StaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serve():
    if not (DIST / "index.html").is_file():
        raise RuntimeError("Build the Pages site first with npm run build in web/")
    with tempfile.TemporaryDirectory(prefix="geo-atlas-") as tmp:
        (Path(tmp) / "geo-synapse").symlink_to(DIST, target_is_directory=True)
        handler = partial(StaticHandler, directory=tmp)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}/geo-synapse/"
            finally:
                server.shutdown()
                thread.join()


def check_width(page):
    page.evaluate("document.fonts.ready")
    width = page.evaluate("document.documentElement.scrollWidth")
    viewport = page.viewport_size["width"]
    assert width <= viewport, (page.url, width, viewport)


def check_map(page, atlas):
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    expect(page.locator(".choices button")).to_have_count(3)
    for index, scenario in enumerate(atlas["scenarios"]):
        option = page.locator(".choices button").nth(index)
        option.click()
        expect(option).to_have_attribute("aria-pressed", "true")
        count = str(len(scenario["samples"])).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        expect(page.locator(".metrics .pair strong").first).to_have_text(count)
    switches = page.get_by_role("switch")
    expect(switches).to_have_count(4)
    for switch in switches.all():
        for state in ("false", "true"):
            switch.click()
            expect(switch).to_have_attribute("aria-checked", state)
    for label in ("2D", "3D"):
        button = page.get_by_role("button", name=label, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
    page.locator(".station-tag").click()
    gates = page.locator(".gate-list > button")
    expect(gates).to_have_count(len(atlas["gates"]))
    gates.first.click()
    expect(page.locator(".pick-card a")).to_have_attribute(
        "href", "https://www.openstreetmap.org/node/" + atlas["gates"][0]["id"])
    page.keyboard.press("Escape")
    expect(page.locator(".pick-card")).to_have_count(0)
    page.locator(".map-overlay").press("Enter")
    points = page.locator(".point-list select")
    samples = atlas["scenarios"][-1]["samples"]
    expect(points.locator("option")).to_have_count(len(samples)+1)
    points.select_option(samples[-1]["id"])
    expect(page.locator(".pick-card bdi")).to_have_text(samples[-1]["id"])
    page.keyboard.press("Escape")


def check_controls(page):
    def button(text):
        return page.get_by_role("button", name=text, exact=True)

    button("بازنشانی نقشه").click()
    coordinates = page.locator(".coord")
    initial = coordinates.inner_text()
    page.locator(".map-overlay").press("ArrowRight")
    expect(coordinates).not_to_have_text(initial)
    page.locator(".map-overlay").press("Home")
    expect(coordinates).to_have_text(initial)
    scale = page.locator(".scale")
    style = scale.get_attribute("style")
    button("بزرگ‌نمایی").click()
    expect(scale).not_to_have_attribute("style", style)
    button("کوچک‌نمایی").click()
    compass = page.locator(".compass svg")
    orientation = compass.get_attribute("style")
    button("چرخش نقشه").click()
    expect(compass).not_to_have_attribute("style", orientation)
    button("تمام‌صفحه").click()
    expect(page.locator(".map-area.full")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".map-area.full")).to_have_count(0)


def check_download(page, atlas):
    page.locator(".download-wrap button").click()
    with page.expect_download() as downloaded:
        page.locator('.menu a[download][href$=".zip"]').click()
    assert downloaded.value.suggested_filename == "GeoSynapse-GIS.zip"
    with ZipFile(downloaded.value.path()) as archive:
        assert archive.testzip() is None
        assert len(json.loads(archive.read("entrances.geojson"))["features"]) == len(atlas["gates"])
        assert len(json.loads(archive.read("targets.geojson"))["features"]) == len(atlas["scenarios"][-1]["samples"])
        assert archive.read("fieldwork.csv") == (DIST / "data" / "fieldwork.csv").read_bytes()
        for scenario in atlas["scenarios"]:
            assert json.loads(archive.read(f"walk-{scenario['radius_m']}m.geojson"))["features"]


def check_trials(page, configs):
    bench = page.locator('.tehran-bench')
    cases = json.loads((ROOT / 'docs/open-data/tehran-cases.json').read_bytes())
    bench.locator('.tb-expand').click()
    expect(bench.locator('.tb-trials')).to_be_visible()
    for task in ('crack', 'pavement'):
        bench.locator(f'[data-key="{task}"]').click()
        samples = [r for r in cases[task] if r['split']=='test']
        image = bench.locator('.tb-photo img')
        if task == 'crack':
            bench.locator('.tb-photo button').click()
        for i, case in enumerate(samples):
            if i:
                bench.locator('[aria-label="نمونهٔ بعدی"]').click()
            key = case['id']
            if task == 'crack':
                expect(image).to_have_attribute('src', './trials/'+key+'.png')
                canvas = bench.locator('.tb-photo canvas')
                assert canvas.evaluate("""c => c.getContext('2d').getImageData(0,0,160,160).data
                    .filter((v,i)=>i%4===3 && v>0).length""") == case['annotated']
            else:
                expect(image).to_have_attribute('src', './evidence/'+case['image'])
            image.evaluate('e=>e.decode()')
            expected = [m[task]['predictions'][key]['positive']==bool(case['label']) for m in configs]
            actual = bench.locator('[data-match]').evaluate_all("els=>els.map(x=>x.dataset.match==='true')")
            assert actual == expected
        check_width(page)
        bench.locator('.tb-trials input').check()
        chosen = configs[-1][task]['splits']['test']['head']
        if chosen['fp']+chosen['fn']:
            expect(bench.locator('[data-match]').last).to_have_attribute('data-match', 'false')
        else:
            expect(bench.locator('.tb-example')).to_have_count(0)
        bench.locator('.tb-trials input').uncheck()
    bench.locator('.tb-expand').click()
    expect(bench.locator('.tb-trials')).to_have_count(0)


def check_compare(page):
    page.locator('nav a[href="#comparison"]').click()
    board = page.locator('.tehran-bench')
    expect(board).to_be_visible()
    configs = json.loads((ROOT / 'docs/open-data/tehran-models.json').read_bytes())['models']
    buttons = board.locator('button.tb-row')
    expect(buttons).to_have_count(5)
    for task in ('pavement', 'crack'):
        board.locator(f'[data-key="{task}"]').click()
        for part in ('train', 'tune', 'test'):
            board.locator(f'[data-key="{part}"]').click()
            scores = [m[task]['splits'][part]['head']['f1'] for m in configs]
            rendered = page.evaluate("""xs => xs.map(x => x == null ? '—' :
                x.toLocaleString('fa-IR', {maximumFractionDigits:3}))""", scores)
            expect(buttons.locator('strong')).to_have_text(rendered)
            buttons.last.click()
            expect(board.locator('.tb-focus h3')).to_have_text(configs[-1]['name'])
            expect(board.locator('.tb-focus a')).to_have_attribute(
                'href', 'https://github.com/Parsa-Emami/geo-synapse/blob/main/docs/open-data/tehran-vlm/20b-' + task + '.json')
            check_width(page)
    networks = board.get_by_test_id('local-networks')
    records = json.loads((ROOT / 'docs/open-data/p6-model.json').read_bytes())
    for split in ('train', 'tune', 'test'):
        networks.locator(f'[data-split="{split}"]').click()
        cards = networks.locator('article')
        expect(cards).to_have_count(5 if split == 'test' else 3)
        expect(cards.first).to_have_attribute('data-f1', str(records['tehran'][split]['f1']))
        check_width(page)
    check_trials(page, configs)
    for group, count in [('rain', 3), ('stations', 4)]:
        board.locator(f'[data-key="{group}"]').click()
        expect(board.locator('.tb-points > div')).to_have_count(count)
    rows = page.locator(".indicator")
    expect(rows).to_have_count(11)
    check_width(page)
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    controls = page.locator(".config select")
    expect(controls).to_have_count(4)
    expect(page.locator(".photo-row")).to_have_count(2)
    expect(page.locator(".photo-row a")).to_have_count(2)
    raw = json.loads((DIST / "data/public-views.json").read_bytes())
    values = [select.input_value() for select in controls.all()]
    for col, side in enumerate(("A", "B")):
        cells = raw[values[2 * col]]
        for i in (1, 2):
            entry = next(e for e in cells if e["view"] == i and e["level"] == values[2 * col + 1])
            value = (entry["scores"] or {}).get("effective_sidewalk_width")
            text = str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) if value else "—"
            expect(page.locator(".photo-row ." + side + " b").nth(i - 1)).to_have_text(text)
    scores_a = rows.locator("b.A").all_text_contents()
    scores_b = rows.locator("b.B").all_text_contents()
    page.locator(".swap").click()
    assert [select.input_value() for select in controls.all()] == values[2:] + values[:2]
    expect(rows.locator("b.A")).to_have_text(scores_b)
    expect(rows.locator("b.B")).to_have_text(scores_a)
    for index in (0, 2):
        controls.nth(index).select_option(report["models"][0])
        controls.nth(index + 1).select_option("BASE")
    expect(page.get_by_role("status")).to_be_visible()
    expect(rows).to_have_count(0)
    controls.nth(3).select_option("EXPERT")
    expect(rows).to_have_count(11)
    rows.last.click()
    expect(rows.last).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".detail h2")).to_have_text(rows.last.locator("span").first.inner_text())
    expect(page.locator(".panels .panel")).to_have_count(0)
    upload = page.locator("input[type=file]")
    upload.set_input_files(REPORT)
    expect(page.locator(".tehran-bench")).to_have_count(0)
    expect(page.locator(".clear-report")).to_be_visible()
    check_width(page)
    upload.set_input_files({"name": "invalid.json", "mimeType": "application/json", "buffer": b'{"schema":"bad"}'})
    expect(page.get_by_role("alert")).to_be_visible()
    expect(rows).to_have_count(11)
    page.locator(".clear-report").click()
    expect(page.get_by_role("alert")).to_have_count(0)
    expect(page.locator(".clear-report")).to_have_count(0)


@cache
def synthetic_report():
    # Importing the shared fixture also imports the dashboard app. Isolate its default store.
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DATA_DIR=tmp):
        from test_model_comparison import FIRST, SECOND, fixture
        from app.services.model_comparison import compare

    third = "test/browser:v1"
    batch = fixture(n=7, models=(FIRST, SECOND, third))
    batch["scores"][FIRST]["view0"]["BASE"]["overall_quality"] = None
    del batch["scores"][third]["view1"]["BASE"]
    batch["scores"][third]["view2"]["BASE"]["overall_quality"] = 3
    # Five shared reference clusters for experts, four for citizens.
    citizen = batch["groups"]["CITIZEN"]["overall_quality"]
    del citizen["human_median_scores"]["view2"]
    citizen["reference_images"] = 6
    batch["panel_status"]["groups"]["CITIZEN"]["reference_images"]["overall_quality"] = 6
    return json.dumps(compare("validation", [batch]), allow_nan=False).encode()


def check_human_panels(page):
    page.locator("input[type=file]").set_input_files({
        "name": "synthetic.json", "mimeType": "application/json", "buffer": synthetic_report()})
    expect(page.locator(".photo-row")).to_have_count(0)
    expect(page.locator(".panel h3")).to_have_text(["کارشناسان", "شهروندان"])
    model = page.get_by_label("مدل B", exact=True)
    expect(model.locator("option")).to_have_count(3)
    model.select_option("model-3")
    page.locator(".indicator").last.click()
    expect(page.locator(".detail .kicker")).to_have_text("۵ عکس مشترک از ۵ خوشهٔ مکانی")
    expect(page.locator(".panel > span:first-of-type")).to_have_text([
        "۵ عکس مشترک از ۵ خوشه", "۴ عکس مشترک از ۴ خوشه"])
    check_width(page)
    # Locale-specific minus signs and direction marks come from the browser's ICU.
    neg2, neg18, neg14 = page.evaluate("[-2, -1.8, -1.4].map(n => n.toLocaleString('fa-IR'))")
    a = ["۶ نمره", "۱ غیرقابل قضاوت", "۰ بدون پاسخ معتبر"]
    b = ["۶ نمره", "۰ غیرقابل قضاوت", "۱ بدون پاسخ معتبر"]
    for reverse in (False, True):
        if reverse:
            page.locator(".swap").click()
        delta, citizen = (neg18, "۲") if reverse else ("۱٫۸", neg2)
        low, high = (neg2, neg14) if reverse else ("۱٫۴", "۲")
        expect(page.locator(".detail strong")).to_have_text([delta, "۱٫۸"])
        expect(page.locator(".coverage span")).to_have_text(b + a if reverse else a + b)
        expect(page.locator(".panel > div")).to_have_text([
            ("A ۱٫۸ · B ۰" if reverse else "A ۰ · B ۱٫۸") + " · B − A = " + delta,
            ("A ۱ · B ۳" if reverse else "A ۳ · B ۱") + " · B − A = " + citizen])
        expect(page.locator(".panel > span:last-child")).to_have_text([
            f"بازهٔ ۹۵٪ از {low} تا {high}", "کمتر از پنج خوشه برای بازهٔ اطمینان"])
    page.locator(".clear-report").click()
    expect(page.locator(".panel")).to_have_count(0)


def check_study(page):
    page.locator('nav a[href="#study"]').click()
    tabs = page.locator('.study-switch button')
    expect(tabs).to_have_count(4)
    expect(page.locator('.study-facts strong')).to_have_count(4)
    with page.expect_download() as saved:
        page.locator('.study a[download][href$="study.json"]').click()
    study = json.loads(saved.value.path().read_bytes())
    assert study == json.loads((DIST / 'data/study.json').read_bytes())
    assert study['schema'] == 'geo-synapse-study-v1'
    expect(page.locator('.error-chart button')).to_have_count(6)
    for i in range(6):
        item = page.locator('.error-chart button').nth(i)
        item.click()
        expect(item).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('.study-detail h2')).to_have_text(item.locator('span').first.inner_text())
    select = page.get_by_label('عکس بمبئی', exact=True)
    expect(select.locator('option')).to_have_count(200)
    select.select_option('199')
    last = study['mumbai']['rows'][-1]
    expect(page.locator('.study-bottom a.out').first).to_have_attribute('href', last['source_url'])
    check_width(page)

    tabs.nth(1).click()
    assert page.url.endswith('#study/tehran')
    page.reload()
    expect(page.locator('.tehran-table tbody tr')).to_have_count(11)
    expect(page.locator('.scene-scores tbody tr')).to_have_count(11)
    configs = page.locator('.study-pickers select')
    expect(configs).to_have_count(2)
    t = study['tehran']
    # Check every unordered pair, including comparisons within one model.
    for a in range(6):
        for b in range(a+1, 6):
            configs.first.select_option(str(a))
            configs.last.select_option(str(b))
            expect(configs.first).to_have_value(str(a))
            expect(configs.last).to_have_value(str(b))
            actual = page.locator('.tehran-table tbody tr').evaluate_all(
                "(rows) => rows.map(r => Array.from(r.cells).slice(1,4).map(c => c.textContent))")
            def number(v):
                return str(v).translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))
            def has_score(view, side, key):
                cell = view['models'][t['sizes'][side//3]][t['levels'][side%3]]
                return cell['protocol_valid'] and cell['scores'][key] is not None
            for k, values in zip(t['indicators'], actual, strict=True):
                valid = [{v['id'] for v in t['views'] if has_score(v, j, k)} for j in (a,b)]
                assert values == [number(len(s)) for s in (*valid, valid[0] & valid[1])]
    for i, view in enumerate(t['views']):
        page.get_by_label('عکس تهران', exact=True).select_option(str(i))
        expect(page.locator('.study .research-grid .sheet').last).to_contain_text(view['scene_fa'])
        expect(page.locator('.study .research-grid .sheet').last.locator('a.out')).to_have_attribute('href', view['page'])
    check_width(page)
    tabs.nth(2).click()
    assert page.url.endswith('#study/stops')
    expect(page.locator('.study tbody tr')).to_have_count(10)
    expect(page.locator('.study td.unknown')).to_have_count(8)
    ready = json.loads((ROOT/'docs/open-data/tehran-readiness.json').read_bytes())
    select = page.get_by_test_id('stop-selector')
    expect(select.locator('option')).to_have_count(len(ready['stations']))
    for stop in ready['stations']:
        select.select_option(stop['station'])
        expect(page.get_by_test_id('stop-readiness').locator('[data-origin]')).to_have_count(len(stop['origins']))
    with page.expect_download() as visit:
        page.get_by_test_id('stop-visits').click()
    assert visit.value.path().read_bytes().decode('utf-8-sig').splitlines() == (
        ROOT/'docs/open-data/tehran-visits.csv').read_bytes().decode('utf-8-sig').splitlines()
    before = page.locator('.study tbody').inner_text()
    page.locator('.study-levels button').first.click()
    assert before != page.locator('.study tbody').inner_text()
    check_width(page)
    tabs.nth(3).click()
    assert page.url.endswith('#study/london')
    expect(page.locator('.london-table tbody tr')).to_have_count(4)
    check_width(page)


def check_research(page):
    page.locator('nav a[href="#research"]').click()
    rows = page.locator(".stops tbody tr")
    expect(rows).to_have_count(10)
    check_width(page)
    page.get_by_role("button", name="مترو", exact=True).click()
    expect(rows).to_have_count(5)
    search = page.get_by_role("searchbox")
    search.fill("دكترشريعتي")  # Arabic kaf/yeh and no space.
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("دکتر شریعتی")
    page.get_by_role("button", name="BRT").click()
    expect(rows).to_have_count(0)
    expect(page.get_by_role("status")).to_be_visible()
    search.clear()
    expect(rows).to_have_count(5)


def exercise(browser, base, mobile):
    viewport = {"width": 390, "height": 844} if mobile else {"width": 1440, "height": 960}
    page = browser.new_page(viewport=viewport, is_mobile=mobile, has_touch=mobile, service_workers="block")
    errors = []

    def local_only(route):
        if route.request.url.startswith(base) and route.request.method == "GET":
            return route.continue_()
        errors.append(f"Unexpected request {route.request.method} {route.request.url}")
        route.abort()

    page.route("**/*", local_only)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    if mobile:
        page.add_init_script("""const original = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function(type, ...args) {
                return type.includes('webgl') ? null : original.call(this, type, ...args);
            };""")
    page.add_init_script("""window.policyErrors = [];
        document.addEventListener('securitypolicyviolation', e => window.policyErrors.push(e.violatedDirective));""")
    page.goto(base + "#atlas")
    if mobile:
        terrain = page.locator('canvas[data-engine="canvas"]')
        expect(terrain).to_be_visible()
        assert terrain.evaluate("c => !!c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data[3]")
    else:
        terrain = page.locator('canvas[data-engine="three"] + canvas.terrain')
        expect(terrain).to_be_visible(timeout=15000)
        assert terrain.evaluate("""c => {
            const gl = c.getContext('webgl2');
            return gl && !gl.isContextLost() && gl.drawingBufferWidth > 100 && gl.drawingBufferHeight > 100;
        }""")
    check_width(page)
    atlas = json.loads((DIST / "data" / "atlas.json").read_text(encoding="utf-8"))
    check_map(page, atlas)
    if not mobile:
        check_controls(page)
        check_download(page, atlas)
    check_compare(page)
    check_human_panels(page)
    check_study(page)
    check_research(page)
    assert not page.evaluate("window.policyErrors")
    page.close()
    assert not errors, errors


def check_release():
    expected = {"index.html", "notices.txt", "city.json", "brand.svg",
                "data/atlas.json", "data/names.json", "data/comparison.json", "data/public-views.json",
                "data/fieldwork.csv", "data/GeoSynapse-GIS.zip", "data/study.json"}
    files = {f.relative_to(DIST).as_posix() for f in DIST.rglob("*") if f.is_file()}
    visits, = (DIST/'assets').glob('tehran-visits-*.csv')
    assert visits.read_bytes() == (ROOT/'docs/open-data/tehran-visits.csv').read_bytes()
    expected.add(visits.relative_to(DIST).as_posix())
    expected.add("tehran/metro.json")
    for file, report in [('fracture', 'fracture'), ('tehran-sidewalk', 'p6-model')]:
        name = f'models/{file}.onnx'
        meta = json.loads((ROOT / f'docs/open-data/{report}.json').read_bytes())
        assert hashlib.sha256((DIST/name).read_bytes()).hexdigest() == meta['sha256']
        expected.add(name)
    runtime = ROOT/'web/node_modules/onnxruntime-web/dist'
    wasm = {hashlib.sha256((runtime / f'ort-wasm-simd-threaded{kind}.wasm').read_bytes()).digest()
            for kind in ('', '.asyncify')}
    for file in (DIST/'assets').glob('*.wasm'):
        wasm.remove(hashlib.sha256(file.read_bytes()).digest())
        expected.add(file.relative_to(DIST).as_posix())
    assert not wasm
    expected.update(f'trials/c{i}.png' for i in range(70))
    notice = (DIST/'notices.txt').read_text(encoding='utf-8')
    for manifest in ("metro-photos", "tehran-streets", "metro-extra"):
        rows = json.loads((ROOT / ("docs/open-data/" + manifest + ".json")).read_bytes())["photos"]
        for row in rows:
            assert all(row[k] in notice for k in ['credit', 'title', 'page', 'license_url'])
        expected.update(f"evidence/{int(row['id'])}.webp" for row in rows)
    expected.update({"tehran/index.json", "tehran/overview.json", "tehran/streets.json"})
    tehran = json.loads((DIST / "tehran/index.json").read_bytes())
    assert len(tehran["districts"]) == 22
    assert [d["number"] for d in tehran["districts"]] == list(range(1, 23))
    assert len({d["relation"] for d in tehran["districts"]}) == 22
    assert all(len(d["ring"]) > 6 and d["ring"][:2] == d["ring"][-2:] for d in tehran["districts"])
    assert tehran["networkWays"] > 10000 and len(tehran["tiles"]) > 50
    assert len(set(t["id"] for t in tehran["candidates"])) == len(tehran["candidates"])
    assert "ODbL" in tehran["attribution"]
    for key in tehran["tiles"]:
        x, y = key.split("-")
        assert x.isdecimal() and y.isdecimal()
        name = f"tehran/{key}.json"
        expected.add(name)
        items = json.loads((DIST / name).read_bytes())
        assert items and all(len(coords) >= 4 and len(coords) % 2 == 0 for _, _, coords in items)
    assert expected <= files
    for name in files - expected:
        item = Path(name)
        assert item.parent == Path("assets") and item.suffix in {".js", ".css", ".woff2"}, name
    assert not any(p.is_symlink() for p in DIST.rglob("*"))
    assert json.loads(REPORT.read_bytes())["technical_only"] is True
    notices = (DIST / "notices.txt").read_text(encoding="utf-8")
    for term in ("onnxruntime-web", "CrackNJ156", "SUT-Crack", "GeoSynapse research tools", "OpenStreetMap contributors", "three ", "vazirmatn", "lucide-react"):
        assert term in notices


def main():
    from tehran_browser import check_tehran
    from field_browser import check_field
    from metro_browser import check_metro
    from map_changes_browser import check_map_changes

    check_release()
    with serve() as base, sync_playwright() as playwright:
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser = playwright.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH") or (str(edge) if edge.exists() else None),
            headless=True, args=["--enable-unsafe-swiftshader"])
        try:
            exercise(browser, base, mobile=False)
            exercise(browser, base, mobile=True)
            check_tehran(browser, base)
            check_map_changes(browser, base)
            check_field(browser, base)
            check_metro(browser, base)
        finally:
            browser.close()
    print("Pages smoke passed (WebGL2 desktop, Canvas mobile, local assets only)")


if __name__ == "__main__":
    main()
