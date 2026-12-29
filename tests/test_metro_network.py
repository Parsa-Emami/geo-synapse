# SPDX-License-Identifier: MIT
"""Offline contract and synthetic topology tests, without requiring the regional PBF."""
import json
import re
import unittest
from datetime import datetime
from pathlib import Path

from scripts.metro_network import ROUTES, active, chain, members

ROOT = Path(__file__).resolve().parents[1]


class MetroTopologyTest(unittest.TestCase):
    def test_join_by_node_id_trim_terminal_sidings_and_preserve_bends(self):
        parts = [[6, 5, 4], [2, 3, 4], [2, 1], [6, 7]]
        self.assertEqual(chain(parts, [2, 4, 6]), [2, 3, 4, 5, 6])
        self.assertEqual(chain(parts, [6, 4, 2]), [6, 5, 4, 3, 2])

    def test_no_synthetic_connection_or_ambiguous_route(self):
        for paths, stops in [
            ([[1, 2], [3, 4]], [1, 4]),
            ([[1, 2], [2, 3], [2, 4]], [1, 3]),
            ([[1, 2, 3]], [1, 4]),
            ([[1, 2, 3]], [1, 3, 2]),
            ([[1, 2, 3], [4, 5], [5, 4]], [1, 3]),
        ]:
            with self.subTest(paths=paths, stops=stops), self.assertRaises(ValueError):
                chain(paths, stops)

    def test_inactive_members_and_platform_ways_excluded(self):
        tags = dict(network='متروی تهران', route='subway', type='route', ref='4')
        items = [('n', 'stop_entry_only', 1), ('n', 'stop', 2), ('n', 'inactive_stop', 3),
                 ('n', 'stop_exit_only', 4), ('w', 'platform', 10), ('w', 'inactive', 11), ('w', '', 12)]
        self.assertEqual(members('4A', tags, items), ([1, 2, 4], [12]))
        for extra in [dict(proposed='yes'), dict(route='train'), dict(network='other')]:
            with self.assertRaises(ValueError):
                members('4A', tags | extra, items)
        with self.assertRaises(ValueError):
            members('4A', tags, items + [('n', 'stop', 5)])
        for flag in ['inactive', 'disused', 'abandoned', 'construction', 'proposed']:
            self.assertFalse(active({flag: 'yes'}))


class PublishedMetroTest(unittest.TestCase):
    def test_reviewed_routes_and_stations_on_tracks(self):
        raw = (ROOT / 'docs/open-data/metro.json').read_bytes()
        self.assertLessEqual(len(raw), 250_000)
        data = json.loads(raw)
        self.assertIsNotNone(datetime.fromisoformat(data['timestamp']).tzinfo)
        self.assertIn('OpenStreetMap contributors', data['attribution'])
        self.assertIn('ODbL', data['attribution'])
        lines = {line['id']: line for line in data['lines']}
        counts = {'1': 29, '2': 22, '3': 25, '4': 20, '5': 11, '6': 26, '7': 22,
                  '1P': 4, '4A': 3, '5H': 3}
        self.assertEqual(len(data['lines']), len(counts))
        self.assertEqual(set(lines), set(counts))
        names = set()
        for key, line in lines.items():
            with self.subTest(key=key):
                self.assertEqual(line['relations'], list(ROUTES['5' if key == '5H' else key][:2]))
                self.assertTrue(re.fullmatch('#[0-9a-fA-F]{6}', line['color']))
                self.assertEqual(len(line['stations']), counts[key])
                self.assertIn(len(line['paths']), [1, 2])
                for path in line['paths']:
                    self.assertGreater(len(path), len(line['stations']))
                    for lon, lat in path:
                        self.assertTrue(50.5 < lon < 51.8 and 35.2 < lat < 36.2)
                vertices = line['paths'][0]
                index = -1
                for station in line['stations']:
                    self.assertTrue(station['name'].strip())
                    names.add(station['name'])
                    index = vertices.index([station['lon'], station['lat']], index + 1)
                self.assertEqual(index, len(vertices) - 1)
        self.assertEqual(len(names), 145)
        self.assertNotIn('واوان', names)
        self.assertEqual(lines['7']['stations'][-1]['name'], 'ورزشگاه تختی')
        self.assertEqual(lines['4']['stations'][-1]['name'], 'علامه جعفری')
        for key in ['1P', '4A', '5H']:
            self.assertIn(lines[key]['stations'][0]['name'],
                          [s['name'] for s in lines[key[0]]['stations']])
            self.assertEqual(lines[key]['color'], lines[key[0]]['color'])
        for main, branch in zip(lines['5']['paths'], lines['5H']['paths'], strict=True):
            self.assertEqual(main[-1], branch[0])
        self.assertLess(lines['5H']['stations'][-1]['lon'], 50.8)
        self.assertLess(lines['1P']['stations'][-1]['lat'], 35.5)
