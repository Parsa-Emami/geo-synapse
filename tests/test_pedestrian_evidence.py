# SPDX-License-Identifier: MIT
"""Cross-check evidence attribution, geographic separation and link features."""
from datetime import date
import json
import math
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import numpy as np
from PIL import Image

from scripts.metro_network import refresh
from scripts.prepare_photos import images
from scripts.train_gap import ROOT, features, partition, report, samples, train

DATA = ROOT / 'docs/open-data'


def point(x, y=0):
    return dict(lon=51.4+x/90500, lat=35.7+y/111000)


class Evidence(unittest.TestCase):
    def test_sources_and_previews(self):
        ids = set()
        lines = {l['id'] for l in json.loads((DATA / 'metro.json').read_bytes())['lines']}
        seen = set()
        for row in images():
            code = row['id']
            self.assertIs(type(code), int)
            self.assertNotIn(code, ids)
            ids.add(code)
            self.assertTrue(row['credit'].strip())
            self.assertTrue(row['caption'].strip())
            self.assertRegex(row['sha256'], '^[a-f0-9]{64}$')
            if row['date_basis'] == 'publication':
                self.assertIsNone(row['captured'])
                self.assertLessEqual(date.fromisoformat(row['published']), date(2026, 12, 29))
            else:
                self.assertLessEqual(date.fromisoformat(row['captured']), date(2026, 12, 29))
                self.assertIn(row['date_basis'], ('exif', 'source', 'event'))
            if row.get('source') == 'Mehr News Agency':
                self.assertTrue(row['page'].startswith('https://www.mehrnews.com/photo/'))
                self.assertTrue(row['url'].startswith('https://media.mehrnews.com/d/'))
                self.assertEqual(row['license'], 'CC BY 4.0')
            elif row.get('source') == 'Tasnim News Agency':
                self.assertTrue(row['page'].startswith('https://www.tasnimnews.ir/fa/media/'))
                self.assertTrue(row['url'].startswith('https://newsmedia.tasnimmedia.com/Tasnim/Uploaded/Image/'))
                self.assertEqual(row['license'], 'CC BY 4.0')
            elif row.get('source') == 'Tehran Picture Agency':
                self.assertTrue(row['page'].startswith('https://www.tehranpicture.ir/fa/album/'))
                self.assertTrue(row['url'].startswith('https://www.tehranpicture.ir/MediaServer/'))
                self.assertEqual(row['license'], 'CC BY 4.0')
            else:
                self.assertTrue(row['page'].startswith('https://commons.wikimedia.org/'))
                self.assertIn(urlsplit(row['url']).hostname, {'upload.wikimedia.org', 'thumb.wikimedia.org'})
            if row['license'] == 'Attribution':
                self.assertEqual(row['license_url'], 'https://commons.wikimedia.org/wiki/Template:Attribution_only_license')
            else:
                self.assertTrue(row['license_url'].startswith('https://creativecommons.org/'))
                self.assertIn(row['license'], {'CC0', 'CC BY-SA 2.0', 'CC BY-SA 3.0', 'CC BY-SA 4.0',
                                               'CC BY 3.0', 'CC BY 4.0'})
            seen.update(row['lines'])
            if not row['lines']:
                self.assertEqual(row['category'], 'street')
                self.assertNotIn('lat', row)
                self.assertNotIn('lon', row)
            with Image.open(ROOT / f'web/public/evidence/{code}.webp', formats=['WEBP']) as image:
                self.assertFalse(image.getexif())
                self.assertTrue(image.width <= 720 and image.height <= 540)
                image.load()
        extra = json.loads((DATA / 'metro-extra.json').read_bytes())['photos']
        self.assertGreaterEqual(len(extra), 49)
        self.assertEqual(len(ids), 34 + len(extra))
        self.assertEqual(lines, seen)
        self.assertEqual({p.name for p in (ROOT / 'web/public/evidence').iterdir()},
                         {f'{i}.webp' for i in ids})

    def test_extra_photos_reference_the_reviewed_stop_and_vicinity(self):
        lines = json.loads((DATA / 'metro.json').read_bytes())['lines']
        stations = {line['id']: line['stations'] for line in lines}
        for row in json.loads((DATA / 'metro-extra.json').read_bytes())['photos']:
            with self.subTest(photo=row['id']):
                self.assertEqual(set(row['lines']), set(row['stops']))
                self.assertEqual('lat' in row, 'lon' in row)
                for line, ordinal in row['stops'].items():
                    self.assertGreaterEqual(ordinal, 1)
                    stop = stations[line][ordinal - 1]
                    self.assertEqual(stop['name'], row['station'])
                    if row.get('nearby') or row['category'] == 'street':
                        self.assertIn(row['category'], ('overview', 'street'))
                        if 'lat' in row:
                            # Locations are approximate camera positions, never metro entrances.
                            dx = (row['lon'] - stop['lon']) * math.cos(math.radians(stop['lat']))
                            dy = row['lat'] - stop['lat']
                            self.assertLessEqual(111195 * math.hypot(dx, dy), 300)

    def test_raster_runs_round_trip_to_published_measurements(self):
        runs = json.loads((DATA / 'route-runs.json').read_bytes())
        report = json.loads((DATA / 'route-results.json').read_bytes())
        border = report['borderPixels']
        for photo in report['photos']:
            triples = runs.pop(str(photo['id']))
            self.assertEqual(len(triples) % 3, 0)
            self.assertEqual(bool(triples), bool(photo['crackPixels']))
            self.assertEqual(photo['reason'] is None, photo['crackPixels'] is not None)
            previous = (-1, 0)
            for y, x, n in zip(triples[::3], triples[1::3], triples[2::3], strict=True):
                self.assertGreater((y, x), previous)
                self.assertTrue((photo['height'] + 1)//2 <= y < photo['height'] - border)
                self.assertTrue(border <= x < x+n <= photo['width'] - border)
                previous = (y, x+n)
            self.assertEqual(sum(triples[2::3]), photo['crackPixels'] or 0)
        self.assertFalse(runs)

    @patch('scripts.metro_network.extract')
    def test_unreviewed_changes_preserve_dated_snapshot(self, extract):
        reviewed = json.loads((DATA / 'metro.json').read_bytes())
        fresh = json.loads((DATA / 'metro.json').read_bytes())
        fresh['timestamp'] = '2026-12-29T01:10:45Z'
        extract.return_value = fresh
        self.assertIs(refresh('mock', reviewed), fresh)
        fresh['lines'][0]['stations'].pop()
        self.assertIs(refresh('mock', reviewed), reviewed)
        extract.side_effect = ValueError('Disconnected')
        self.assertIs(refresh('mock', reviewed), reviewed)


class LinkModel(unittest.TestCase):
    def test_whole_way_partition_and_buffer(self):
        self.assertEqual(partition([point(0)]), 'train')
        self.assertEqual(partition([point(0, -2000)]), 'test')
        self.assertIsNone(partition([point(0), point(1, -2000)]))
        self.assertIsNone(partition([point(0, -1100)]))

    def test_hidden_edges_and_symmetric_features(self):
        line = dict(id=1, nodes=[11, 12, 13, 14], geometry=[point(x) for x in (0, 7, 16, 30)],
                    tags={'highway': 'footway'})
        np.testing.assert_allclose(samples([line], 'train'), [[.5, 0, 0, 0, 1]])
        a, b = point(0), point(9, 1)
        left, right = (1, 0), (-.8, .6)
        self.assertEqual(features(a, b, left, right), features(b, a, right, left))
        self.assertIsNone(features(a, b, left, left))

    def test_logistic_fit_and_metrics(self):
        rows = np.array([[x, 0, 0, 0, int(x < .5)] for x in (.1, .2, .8, .9)])
        beta = train(rows)
        self.assertLess(beta[1], 0)
        self.assertEqual(report(rows, beta)['f1'], 1)
