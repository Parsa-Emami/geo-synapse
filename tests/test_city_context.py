# SPDX-License-Identifier: MIT
"""Check the public map without downloading OSM or installing the optional generator."""
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest
from collections import Counter

from scripts.city_context import build, height, ORIGIN, project, RAW_SHA, ROAD_CLASSES, serialize, SOURCE

CITY = Path(__file__).resolve().parents[1] / 'web/public/city.json'
PUBLIC_SHA = '494c85317ced438f679956843b674f8eb340fe8c08fdd48110e278c0a1bd1f10'


class CityContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = CITY.read_bytes().replace(b'\r\n', b'\n')
        cls.city = json.loads(cls.raw)

    def test_attributed_minimal_asset(self):
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(), PUBLIC_SHA)
        self.assertLess(len(self.raw), 100000)
        self.assertEqual(serialize(self.city), self.raw)
        self.assertEqual(set(self.city), {
            'version', 'origin', 'halfExtent', 'attribution', 'copyright', 'license', 'retrieved',
            'source', 'sha256', 'buildings', 'roads', 'parks', 'water', 'treeRows', 'plazas', 'blocks'})
        self.assertEqual(self.city['license'], 'ODbL-1.0')
        self.assertEqual(self.city['attribution'], '© OpenStreetMap contributors')
        self.assertEqual(self.city['copyright'], 'https://www.openstreetmap.org/copyright')
        self.assertEqual(self.city['source'], SOURCE)
        self.assertEqual(self.city['sha256'], RAW_SHA)
        self.assertEqual(self.city['origin'], list(ORIGIN))
        self.assertEqual(self.city['halfExtent'], 375)
        self.assertEqual(self.city['retrieved'], '2026-12-27')

    def test_projection_is_east_north_in_metres(self):
        lon, lat = ORIGIN
        self.assertEqual(project(lon, lat), (0, 0))
        x, y = project(lon + 0.001, lat - 0.001)
        self.assertAlmostEqual(x, 90.3, delta=0.1)
        self.assertAlmostEqual(y, -111.2, delta=0.1)

    def test_heights_retain_provenance(self):
        self.assertEqual(height({'height': '35', 'building:levels': '5'}, 500), (35, 'height'))
        self.assertEqual(height({'building:levels': '4'}, 500), (12.8, 'levels'))
        self.assertEqual(height({'building': 'apartments'}, 400), (15, 'illustrative'))
        self.assertEqual(Counter(b['s'] for b in self.city['buildings']),
                         {'height': 2, 'levels': 18, 'illustrative': 196})

    def check_points(self, points, polygon=False):
        self.assertGreaterEqual(len(points), 3 if polygon else 2)
        for p in points:
            self.assertEqual(len(p), 2)
            for value in p:
                self.assertIn(type(value), (float, int))
                self.assertTrue(math.isfinite(value) and abs(value) <= 375)
        self.assertFalse(any(a == b for a, b in zip(points, points[1:])))
        if polygon:
            self.assertNotEqual(points[0], points[-1])
            area2 = sum(x * v - y * u for (x, y), (u, v) in zip(points, points[1:] + points[:1]))
            self.assertGreater(area2, 0, 'Expected a counterclockwise open ring')

    def test_bounded_footprints_and_lines_no_free_text(self):
        expected = {'buildings': 216, 'roads': 196, 'parks': 2, 'water': 3, 'treeRows': 6,
                    'plazas': 1, 'blocks': 49}
        self.assertEqual({k: len(self.city[k]) for k in expected}, expected)
        for b in self.city['buildings']:
            self.assertEqual(set(b), {'p', 's', 'h'})
            self.assertTrue(0 < b['h'] <= 35)
            self.check_points(b['p'], True)
        for r in self.city['roads']:
            self.assertEqual(set(r), {'kind', 'p'})
            self.assertIn(r['kind'], ROAD_CLASSES)
            self.check_points(r['p'])
        for k in ('parks', 'water', 'plazas', 'blocks', 'treeRows'):
            for points in self.city[k]:
                self.check_points(points, k != 'treeRows')

    def test_refuses_another_snapshot_before_parsing(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / 'map.osm'
            source.write_bytes(b'<osm/>')
            with self.assertRaisesRegex(ValueError, 'snapshot'):
                build(source)
