# SPDX-License-Identifier: MIT
import unittest
from xml.etree import ElementTree as ET

from app.services.sampling_service import haversine_distance
from scripts.station_profiles import anchors, clip, geometry, measure, profile, profiles


class StationProfileTests(unittest.TestCase):
    def test_real_snapshots_have_only_two_connected_access_nodes(self):
        rows = profiles()
        self.assertEqual(len({r['station'] for r in rows}), 10)
        found = {}
        for r in rows:
            self.assertGreater(r['mapped_m'], 0)
            self.assertIn('clipped_at_bounds', r['flags'])
            if not r['anchor_count']:
                self.assertIn('no_linked_anchor', r['flags'])
                self.assertIsNone(r['reachable_100m'])
                self.assertIsNone(r['reachable_200m'])
                continue
            self.assertEqual(r['anchor_count'], 1)
            found[r['anchor_ids'][0]] = (r['mapped_m'], r['reachable_100m'], r['reachable_200m'])
        self.assertEqual(found, {'5783278065': (647.7, 186.7, 395.6), '4483402991': (1347.4, 144.4, 322.9)})

    def test_nearby_entrance_or_unresolved_platform_is_not_an_anchor(self):
        entrance = dict(node_id='1', walk_way_ids=['10'], explicit_entrance=False)
        other = dict(node_id='2', walk_way_ids=[], explicit_entrance=True)
        self.assertFalse(anchors(dict(mode='metro', entrances=[entrance, other])))
        checks = [dict(state='route_review', platforms=[entrance]), dict(state='corroborated', platforms=[other])]
        self.assertFalse(anchors(dict(mode='brt', platform_checks=checks)))
        result = measure('x', [('other', 'edge', 10)], set(), {'nearby'})
        self.assertIsNone(result['reachable_100m'])

    def test_clipped_legs_do_not_rejoin_outside_the_box(self):
        root = ET.fromstring('''<osm>
          <node id="A" lat="0" lon="0"/><node id="B" lat="0" lon=".001"/>
          <node id="C" lat=".0002" lon="0"/><node id="D" lat="0" lon="0"/>
          <way><nd ref="A"/><nd ref="B"/><nd ref="C"/><tag k="highway" v="footway"/></way>
          <way><nd ref="B"/><nd ref="A"/><tag k="highway" v="footway"/></way>
          <way><nd ref="D"/><nd ref="C"/><tag k="highway" v="steps"/></way>
          <way><nd ref="A"/><nd ref="C"/><tag k="highway" v="residential"/></way>
        </osm>''')
        edges, boundary = geometry(root, (-.0005, -.0005, .0005, .0005))
        self.assertEqual(len(boundary), 2)
        self.assertEqual(len(edges), 3)
        r = measure('x', edges, boundary, {'A'})
        # D has identical coordinates to A, but a different ID.
        expected = round(haversine_distance(0, 0, 0, .0005), 1)
        self.assertEqual((r['reachable_100m'], r['reachable_200m']), (expected, expected))
        self.assertIn('boundary_within_100m', r['flags'])
        self.assertIn('boundary_within_200m', r['flags'])

    def test_clip_crossing_parallel_tangent_and_outside(self):
        bbox = (0, 0, 1, 1)
        self.assertEqual(clip((.5, 1.5), (.5, -.5), bbox), (.25, .75))
        self.assertEqual(clip((0, .5), (1, .5), bbox), (0, 1))
        self.assertIsNone(clip((-1, 1), (1, -1), bbox))
        self.assertIsNone(clip((.1, 2), (.7, 2), bbox))

    def test_overlapping_and_disjoint_partial_spans(self):
        for length in (140, 270):
            r = measure('x', [('a', 'b', length), ('x', 'y', 30)], set(), {'a', 'b'})
            self.assertEqual(r['reachable_100m'], min(200, length))
            self.assertEqual(r['reachable_200m'], length)
            self.assertEqual(r['mapped_m'], length + 30)

    def test_snapshot_must_match_audit(self):
        with self.assertRaisesRegex(ValueError, 'changed'):
            profile(dict(snapshot_sha256='0' * 64), b'<osm/>')
