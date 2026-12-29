# SPDX-License-Identifier: MIT
"""Check all exported stops, archival previews, station galleries and local masks."""
import csv
import json
from pathlib import Path

from playwright.sync_api import expect

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / 'docs/open-data' / f'{name}.json').read_bytes())


def by_date(photo):
    return photo['captured'] or '', '' if photo['captured'] else photo['published'], -photo['id']


def nearby(photo):
    return photo['category'] == 'street' or photo.get('nearby') is True


def painted_pixels(mask):
    expect(mask).to_be_visible()
    return mask.evaluate("""c => {
        const rgba = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
        let count = 0
        for (let i = 3; i < rgba.length; i += 4) if (rgba[i]) count++
        return count
    }""")


def check_metro(browser, base):
    network = json.loads((ROOT / 'web/dist/tehran/metro.json').read_bytes())
    lines = network['lines']
    stops = read('metro-stop-links')
    entries = read('metro-photos')['photos'] + read('metro-extra')['photos']
    streets = read('tehran-streets')['photos']
    masks = {r['id']: r for r in read('route-results')['photos']}
    slots = {(line['id'], n): [] for line in lines for n in range(1, len(line['stations'])+1)}
    for photo in sorted(entries, key=by_date, reverse=True):
        for line_id, ordinal in (photo.get('stops') or stops[str(photo['id'])]).items():
            slots[line_id, ordinal].append(photo)
    for width in (1350, 360):
        page = browser.new_page(viewport={'width': width, 'height': 850}, has_touch=width < 500)
        errors, urls = [], []

        def local(route):
            url = route.request.url
            if not url.startswith(base) or route.request.method != 'GET':
                errors.append(url)
                return route.abort()
            urls.append(url)
            route.continue_()

        page.route('**/*', local)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('response', lambda r: errors.append(r.url) if r.status >= 400 else None)
        page.goto(base+'#metro')
        panel = page.locator('.rail-gallery')
        expect(panel).to_be_visible(timeout=15000)
        assert not any('route-runs' in url or '/data/' in url for url in urls)
        image = panel.locator('.rail-enlarge img')
        mask = panel.locator('canvas[data-ready=true]')
        verified = set()

        def gallery(rows):
            if not rows:
                expect(panel.locator('figure')).to_have_count(0)
                expect(panel.locator('.rail-empty')).to_contain_text('نامشخص')
                return
            expect(panel.locator('.rail-empty')).to_have_count(0)
            for row in rows:
                expect(panel.locator('figure')).to_have_attribute('data-id', str(row['id']))
                image.evaluate('(el) => el.decode()')
                assert image.evaluate('(el) => el.naturalWidth > 0')
                if row['lines'] and nearby(row):
                    expect(panel.locator('.rail-context')).to_contain_text('اطراف ایستگاه')
                if row['captured']:
                    expect(panel.locator('figcaption > time')).to_have_attribute('datetime', row['captured'])
                else:
                    expect(panel.locator('figcaption > time')).to_have_count(0)
                    expect(panel.locator('.rail-undated')).to_contain_text('تاریخ عکاسی نامشخص')
                if row.get('published'):
                    expect(panel.locator('.rail-credit time')).to_have_attribute('datetime', row['published'])
                expect(panel.locator('.rail-credit')).to_contain_text(row['credit'])
                expect(panel.locator('.rail-credit a').first).to_have_attribute('href', row['page'])
                expect(panel.locator('.rail-credit a').first).to_contain_text(row.get('source') or 'ویکی‌انبار')
                expect(panel.locator('.rail-credit a').last).to_have_attribute('href', row['license_url'])
                if width > 500 and row['id'] in masks and row['id'] not in verified:
                    verified.add(row['id'])
                    count = masks[row['id']]['crackPixels']
                    check = panel.locator('.rail-check')
                    toggle = check.locator('button')
                    if count:
                        toggle.click()
                        assert painted_pixels(mask) == count, row['id']
                        toggle.click()
                        expect(mask).to_have_count(0)
                    else:
                        expect(toggle).to_have_count(0)
                        expect(check).to_contain_text(
                            'شواهد تصویری ناکافی' if count is None else 'نشانه‌ای در محدوده پیدا نشد')
                if len(rows) > 1:
                    panel.get_by_role('button', name='عکس بعدی').click()

        with page.expect_download() as pending:
            page.locator('.rail-save').click()
        coverage = json.loads(pending.value.path().read_bytes())
        assert coverage['attribution'] == network['attribution']
        assert coverage['snapshot_utc'] == network['timestamp']
        assert coverage['unique_photos'] == len(entries)
        assert len(coverage['features']) == len(slots)
        for feature, ((line_id, ordinal), pictures) in zip(coverage['features'], slots.items(), strict=True):
            assert feature['id'] == f'{line_id}/{ordinal}'
            props = feature['properties']
            assert props['photo_count'] == len(pictures)
            assert props['nearby_only'] == (bool(pictures) and all(map(nearby, pictures)))
            assert [p['nearby'] for p in props['photos']] == list(map(nearby, pictures))
            assert props['current_condition'] is None
            assert props['latest_capture'] == max((p['captured'] for p in pictures if p['captured']), default=None)
            assert props['coverage'] == ('archive' if pictures else 'unknown')
            assert [p['id'] for p in props['photos']] == [p['id'] for p in pictures]

        for line in lines:
            line_id = line['id']
            chip = page.locator('.rail-lines a[href="#metro/' + line_id + '"]')
            chip.click()
            expect(chip).to_have_attribute('aria-current', 'page')
            select = page.locator('.th-filter select')
            stations = line['stations']
            expect(select.locator('option')).to_have_count(1 + len(stations))
            total = sum(bool(p) for (key, _), p in slots.items() if key == line_id)
            expect(page.locator('.rail-coverage')).to_have_attribute('data-covered', str(total))
            expect(page.locator('.rail-coverage')).to_have_attribute('data-missing', str(len(stations)-total))
            assert page.evaluate('document.documentElement.scrollWidth') <= width
            expect(panel).to_have_attribute('data-scope', 'line')
            if width > 500:
                gallery(sorted([p for p in entries if line_id in p['lines']],
                               key=by_date, reverse=True))
            # Validate the entire directory at both widths. Exercise the map with
            # endpoints and one example of each gallery state per service.
            options = select.locator('option').all_inner_texts()[1:]
            samples = {1, len(stations)}
            states = set()
            for ordinal, station in enumerate(stations, 1):
                option = options[ordinal-1]
                assert station['name'] in option
                count = len(slots[line_id, ordinal])
                assert ('بدون عکس' in option) == (count == 0)
                if width > 500 and min(count, 2) not in states:
                    states.add(min(count, 2))
                    samples.add(ordinal)
            for ordinal in sorted(samples):
                station = stations[ordinal-1]
                select.select_option(str(ordinal))
                expect(page.locator('.rail-pin h2')).to_have_text(station['name'])
                expect(panel).to_have_attribute('data-scope', 'station')
                expect(panel.locator('h2')).to_contain_text(station['name'])
                assert page.url.endswith(f'#metro/{line_id}/{ordinal}')
                pictures = slots[line_id, ordinal]
                nearby_only = bool(pictures) and all(map(nearby, pictures))
                expect(panel.locator('.rail-nearby')).to_have_count(int(nearby_only))
                gallery(pictures)
            if line_id in ('1P', '5H'):
                expect(page.locator('.rail-pin')).to_contain_text('بیرون')
                expect(page.locator('.rail-pin a')).to_have_count(0)
            page.get_by_role('button', name='کل خط', exact=True).click()
            expect(page.locator('.rail-pin')).to_have_count(0)

        page.locator('.rail-find').click()
        results = page.locator('.rail-results button')
        expect(results).to_have_count(len(slots))
        page.locator('.rail-lookup').get_by_role('button', name='بدون عکس', exact=True).click()
        expect(results).to_have_count(sum(not v for v in slots.values()))
        page.locator('.rail-lookup').get_by_role('button', name='همه', exact=True).click()
        lookup = page.locator('.rail-lookup')
        summary = lookup.get_by_role('status')
        with page.expect_download() as pending:
            lookup.locator('.rail-plan button').click()
        with pending.value.path().open(encoding='utf-8-sig', newline='') as file:
            plan = list(csv.DictReader(file))
        assert len(plan) == len(slots)
        assert {(r['line'], int(r['ordinal'])) for r in plan} == set(slots)
        assert all(not r['camera_lat'] and not r['camera_lon'] and not r['captured_at'] for r in plan)
        assert sum(r['reason'] == 'missing' for r in plan) == sum(not v for v in slots.values())
        picker = lookup.locator('input[type=date]')
        lookup.get_by_role('button', name='از ۲۰۲۶', exact=True).click()
        expect(picker).to_have_value('2026-01-01')
        for day in ['2026-01-01', '2000-06-01']:
            picker.fill(day)
            eligible = {p['id'] for p in entries if p['captured'] and p['captured'] >= day}
            hit = sum(any(p['id'] in eligible for p in rows) for rows in slots.values())
            expect(summary).to_have_attribute('data-covered', str(hit))
            expect(summary).to_have_attribute('data-missing', str(len(slots)-hit))
            expect(summary).to_have_attribute('data-photos', str(len(eligible)))
            expect(results).to_have_count(hit)
            lookup.get_by_role('button', name='بدون عکس', exact=True).click()
            expect(results).to_have_count(len(slots)-hit)
            if hit < len(slots):
                expect(results.first).to_contain_text('بدون عکس در بازه')
            lookup.get_by_role('button', name='عکس‌دار', exact=True).click()
        assert page.evaluate('document.documentElement.scrollWidth') <= width
        with page.expect_download() as pending:
            page.locator('.rail-save').click()
        assert json.loads(pending.value.path().read_bytes()) == coverage
        lookup.get_by_role('button', name='پاک کردن تاریخ', exact=True).click()
        expect(picker).to_have_value('')
        lookup.get_by_role('button', name='همه', exact=True).click()
        lookup.get_by_role('searchbox').fill('تئاتر شهر')
        expect(results).to_have_count(2)
        results.first.click()
        expect(page.locator('.rail-pin h2')).to_have_text('تئاتر شهر')
        expect(panel).to_have_attribute('data-scope', 'station')
        page.reload()
        expect(page.locator('.rail-pin h2')).to_have_text('تئاتر شهر')
        active_line, active_ordinal = page.url.rsplit('/', 2)[1:]
        for photo in slots[active_line, int(active_ordinal)]:
            if photo.get('lat') is not None and photo.get('lon') is not None:
                break
            panel.get_by_role('button', name='عکس بعدی').click()
        panel.locator('.rail-camera').click()
        expect(page.locator('.rail-pin h2')).to_contain_text('محل دوربین')
        page.locator('.rail-pin .rail-camera').click()
        expect(page.locator('.rail-pin h2')).to_have_text('تئاتر شهر')
        panel.get_by_role('button', name='عکس‌های خط').click()
        expect(panel).to_have_attribute('data-scope', 'line')
        panel.get_by_role('button', name='معابر تهران').click()
        gallery(streets)
        if width > 500:
            assert verified == set(masks) & {p['id'] for p in entries + streets}
        expect(panel.locator('.rail-camera')).to_have_count(0)
        expect(panel.locator('.rail-check')).to_contain_text('برای تشخیص ترک مناسب نیست')
        expect(panel.get_by_role('button', name='نمایش نشانه‌های ترک')).to_have_count(0)
        panel.get_by_role('button', name='بررسی خطای مدل').click()
        assert painted_pixels(mask) == masks[streets[0]['id']]['crackPixels']
        panel.get_by_role('button', name='بزرگ‌نمایی عکس').click()
        expect(page.locator('dialog[open] canvas[data-ready=true]')).to_be_visible()
        page.keyboard.press('Escape')
        for _ in range(len(streets)):
            panel.get_by_role('button', name='عکس بعدی').click()
            expect(panel.locator('canvas')).to_have_count(0)
            if panel.get_by_role('button', name='نمایش نشانه‌های ترک').count():
                break
        panel.get_by_role('button', name='نمایش نشانه‌های ترک').click()
        expect(mask).to_be_visible()
        panel.get_by_role('button', name='ایستگاه', exact=True).click()
        expect(panel.locator('canvas')).to_have_count(0)
        page.locator('.rail-pin a').click()
        expect(page.locator('.th-card .th-online')).to_be_visible()
        page.locator('a[href="#field"]').click()
        expect(page.get_by_test_id('field-A')).to_have_count(1)
        assert not any('/data/' in url for url in urls)
        page.close()
        assert not errors, errors
