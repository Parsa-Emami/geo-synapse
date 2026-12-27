# SPDX-License-Identifier: MIT
from copy import deepcopy
import hashlib
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from PIL import Image

from scripts import tehran_views as views


class TehranViewsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(views.MANIFEST.read_text(encoding='utf-8'))

    def test_screen_and_search_totals(self):
        views.validate(self.data)
        self.assertEqual(len(self.data['search']), 11)
        self.assertEqual(sum(r['hits'] for r in self.data['search']), 459)
        self.assertEqual(len(self.data['usable']), 8)
        self.assertEqual(len(self.data['rejected']), 13)
        self.assertEqual(sum(r['gps_in_original'] for r in self.data['usable']), 6)
        self.assertEqual(len({r['station'] for r in self.data['usable']}), 4)
        self.assertTrue(all('url' not in r for r in self.data['rejected']))

    def test_tehran_model_inputs_match_reviewed_evidence(self):
        paired = json.loads((views.DATA / 'paired-inputs.json').read_text(encoding='utf-8'))
        rows = [r for r in paired if r['source'] == 'tehran']
        fields = ('id', 'url', 'bytes', 'sha256', 'station', 'date', 'lat', 'lon', 'credit', 'license')
        expected = [[r[k] for k in fields] for r in self.data['usable']]
        self.assertEqual([[r[k] for k in fields] for r in rows], expected)

    def test_changes_fail_closed(self):
        changes = [
            ('usable', {'url': 'https://example.org/file.jpg'}),
            ('usable', {'lat': 35.5}),
            ('usable', {'license': 'unknown'}),
            ('usable', {'credit': ''}),
            ('usable', {'sha256': self.data['usable'][1]['sha256']}),
            ('rejected', {'id': self.data['usable'][0]['id']}),
            ('rejected', {'reason_fa': ''}),
            ('rejected', {'exif': {}}),
            ('search', {'hits': 1}),
        ]
        for group, patch_data in changes:
            with self.subTest(change=patch_data), self.assertRaises(ValueError):
                changed = deepcopy(self.data)
                changed[group][0].update(patch_data)
                views.validate(changed)

    def test_pinned_bytes_and_gps_are_independent_checks(self):
        buf = BytesIO()
        Image.new('RGB', (4, 4)).save(buf, 'JPEG')
        raw = buf.getvalue()
        row = dict(self.data['usable'][0], width=4, height=4, bytes=len(raw),
                   sha256=hashlib.sha256(raw).hexdigest(), gps_in_original=False)
        views.check_original(row, raw)
        with self.assertRaisesRegex(ValueError, 'pinned'):
            views.check_original(row, raw[:-1] + b'x')
        with self.assertRaisesRegex(ValueError, 'GPS'):
            views.check_original(dict(row, gps_in_original=True), raw)

    @patch('scripts.tehran_views.requests.get')
    def test_search_never_counts_an_incomplete_reply(self, get):
        get.return_value.json.return_value = {'continue': {'gscontinue': 'x'}, 'query': {'geosearch': []}}
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            views.search()

    @patch('scripts.tehran_views.requests.get')
    def test_commons_coordinates_checked_for_camera_only_photo(self, get):
        r = self.data['usable'][3]
        self.assertFalse(r['gps_in_original'])
        meta = {'LicenseShortName': r['license'], 'Artist': r['credit'],
                'GPSLatitude': str(r['lat']), 'GPSLongitude': str(r['lon'])}
        info = dict(url=r['url'] + '?tracking', size=r['bytes'],
                    extmetadata={k: {'value': v} for k, v in meta.items()})
        page = dict(revisions=[{'revid': int(r['page'].split('=')[-1])}], imageinfo=[info])
        get.return_value.json.return_value = {'query': {'pages': {r['id'].split('-')[1]: page}}}
        subset = dict(usable=[r], rejected=[])
        views.check_sources(subset)
        info['extmetadata']['GPSLatitude']['value'] = '35.5'
        with self.assertRaisesRegex(ValueError, 'camera'):
            views.check_sources(subset)
