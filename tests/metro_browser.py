# SPDX-License-Identifier: MIT
"""Test every Metro selection, all reviewed previews, local masks and field links."""
import json
from pathlib import Path

from playwright.sync_api import expect

ROOT = Path(__file__).resolve().parents[1]


def check_metro(browser, base):
    lines = json.loads((ROOT / 'web/dist/tehran/metro.json').read_bytes())['lines']
    entries, streets = [json.loads((ROOT / ('docs/open-data/' + name + '.json')).read_bytes())['photos']
                        for name in ('metro-photos', 'tehran-streets')]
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

        def gallery(rows):
            for row in rows:
                expect(panel.locator('figure')).to_have_attribute('data-id', str(row['id']))
                image.evaluate('(el) => el.decode()')
                assert image.evaluate('(el) => el.naturalWidth > 0')
                expect(panel.locator('time')).to_have_attribute('datetime', row['captured'])
                expect(panel.locator('.rail-credit a').first).to_have_attribute('href', row['page'])
                expect(panel.locator('.rail-credit a').last).to_have_attribute('href', row['license_url'])
                if len(rows) > 1:
                    panel.get_by_role('button', name='عکس بعدی').click()

        for line in lines:
            chip = page.locator('.rail-lines a[href="#metro/' + line['id'] + '"]')
            chip.click()
            expect(chip).to_have_attribute('aria-current', 'page')
            select = page.locator('.th-filter select')
            expect(select.locator('option')).to_have_count(1+len(line['stations']))
            assert page.evaluate('document.documentElement.scrollWidth') <= width
            if width > 500:
                gallery(sorted([p for p in entries if line['id'] in p['lines']],
                               key=lambda p: p['captured'], reverse=True))
            select.select_option(str(len(line['stations'])-1))
            expect(page.locator('.rail-pin h2')).to_have_text(line['stations'][-1]['name'])
            if line['id'] in ('1P', '5H'):
                expect(page.locator('.rail-pin')).to_contain_text('بیرون')
                expect(page.locator('.rail-pin a')).to_have_count(0)
            page.get_by_role('button', name='کل خط', exact=True).click()
            expect(page.locator('.rail-pin')).to_have_count(0)

        panel.get_by_role('button', name='معابر تهران').click()
        gallery(streets)
        expect(panel.locator('.rail-camera')).to_have_count(0)
        expect(panel.locator('.rail-credit')).to_contain_text('شایان محرابی')
        expect(panel.locator('.rail-check')).to_contain_text('برای تشخیص ترک مناسب نیست')
        expect(panel.get_by_role('button', name='نمایش نشانه‌های ترک')).to_have_count(0)
        panel.get_by_role('button', name='بررسی خطای مدل').click()
        mask = panel.locator('canvas[data-ready=true]')
        expect(mask).to_be_visible()
        assert mask.evaluate("""c => c.getContext('2d').getImageData(0,0,c.width,c.height).data
            .filter((v,i) => i%4 === 3 && v > 0).length""") == 5925
        panel.get_by_role('button', name='بزرگ‌نمایی عکس').click()
        expect(page.locator('dialog[open] canvas[data-ready=true]')).to_be_visible()
        page.keyboard.press('Escape')
        panel.get_by_role('button', name='عکس بعدی').click()
        expect(panel.locator('canvas')).to_have_count(0)
        for _ in range(2):
            panel.get_by_role('button', name='عکس بعدی').click()
        panel.get_by_role('button', name='نمایش نشانه‌های ترک').click()
        expect(mask).to_be_visible()
        # A hash navigation may still display the previous suburban line until
        # React commits. Wait for the new controls before picking a station.
        third = page.locator('.rail-lines a[href="#metro/3"]')
        third.click()
        expect(third).to_have_attribute('aria-current', 'page')
        page.locator('.th-filter select').select_option(label='۱۶ · تئاتر شهر')
        expect(page.locator('.rail-pin h2')).to_have_text('تئاتر شهر')
        page.locator('.rail-pin a').click()
        expect(page.locator('.th-card .th-online')).to_be_visible()
        page.locator('a[href="#field"]').click()
        expect(page.get_by_test_id('field-A')).to_have_count(1)
        assert not any('/data/' in url for url in urls)
        page.close()
        assert not errors, errors
