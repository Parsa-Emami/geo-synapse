# SPDX-License-Identifier: MIT
"""Recompute the public comparisons from the reviewed measurements."""
from copy import deepcopy
import json
import statistics
import unittest
from unittest.mock import patch

from scripts import study_data as public
from scripts.coco_green import summary as coco_summary
from scripts.tehran_results import read

class PublicStudyTests(unittest.TestCase):
    def test_unreviewed_changes_block_the_site(self):
        changed = public.fingerprints(public.OPEN)
        changed['mumbai-2b'] = '0' * 64
        with patch.object(public, 'fingerprints', return_value=changed):
            with self.assertRaisesRegex(ValueError, 'inputs changed'):
                public.study()

    def test_projection_matches_exact_sources(self):
        data = public.study()
        self.assertEqual(len(data['stops']), 10)
        self.assertEqual(sum(s['reachable_100m'] is None for s in data['stops']), 8)
        self.assertEqual(data['london']['ratings'], 86400)
        self.assertEqual(len(data['tehran']['views']), 8)
        self.assertFalse(data['tehran']['human_ratings'])
        self.assertEqual(sum(x['gps_in_original'] for x in data['tehran']['views']), 6)
        self.assertEqual(len(data['mumbai']['rows']), 200)
        raw = json.dumps(data, allow_nan=False)
        for key in ('Ann_no', 'rater_alias', 'response_sha256', 'access_token', 'download_url',
                    'data:image', 'X-Amz-', 'repeated_indices', 'Clip_number'):
            self.assertNotIn(key, raw)
        coco = read(public.OPEN/'coco-green.json')
        result = data['tehran']['external_segmentation']
        for key, stats in coco_summary(coco['images']).items():
            self.assertEqual(result[key], stats)

    def test_locations_do_not_join_by_proximity(self):
        screen = read(public.OPEN/'tehran-views.json')
        green = read(public.OPEN/'tehran-green.json')
        t = dict(views=[dict(id=v['id']) for v in screen['usable']])
        for change in ({'green_pixels': -1}, {'sha256': '0'*64}, {'width': 42}, {'id': 'other'}):
            modified = deepcopy(green)
            modified['images'][0].update(change)
            with self.assertRaises(ValueError):
                public.add_locations(t, public.stations(), screen, modified)
        t['views'][0], t['views'][1] = t['views'][1], t['views'][0]
        with self.assertRaises(ValueError):
            public.add_locations(t, public.stations(), screen, green)

    def test_independent_aggregate_computation(self):
        data = public.study()
        m = data['mumbai']
        for key in m['attributes']:
            d = m['metrics'][key]
            rows = [(r['reference'][key]['median'], (r['small'] or {}).get(key), (r['large'] or {}).get(key))
                    for r in m['rows']]
            rows = [r for r in rows if None not in r]
            self.assertEqual(len(rows), d['shared'])
            if rows:
                self.assertAlmostEqual(statistics.mean(abs(b-c) - abs(a-c) for c,a,b in rows), d['delta'])
                self.assertAlmostEqual(statistics.mean(abs(4-c) for c,_,_ in rows), d['midpoint_mae'])
                self.assertEqual(sum(d['wins']),len(rows))
        t = data['tehran']
        for level in t['levels']:
            for key in t['indicators']:
                values = [tuple((v['models'][size][level]['scores'] or {}).get(key) for size in t['sizes'])
                          for v in t['views']]
                delta = [b-a for a,b in values if a is not None and b is not None]
                row = t['by_level'][level][key]
                self.assertEqual(row['shared'], len(delta))
                self.assertEqual(row['mad'], statistics.mean(map(abs, delta)) if delta else None)
