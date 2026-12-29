# SPDX-License-Identifier: MIT
import json
import unittest

from scripts.street_inventory import collect, DATA, parse, params


class Inventory(unittest.TestCase):
    def test_search_preserves_unavailability(self):
        def replies(source, line, ordinal, query):
            if source == 'panoramax':
                return {'features': [], 'links': []}
            return {'status': {'apiCode': 400, 'httpCode': 400}, 'result': {'data': []}}

        rows = collect(replies, '2026-12-29')['rows']
        self.assertEqual(len({(r['line'], r['ordinal']) for r in rows}), 20)
        self.assertEqual([(r['line'], r['ordinal']) for r in rows],
                         [(r['line'], r['ordinal']) for r in json.loads((DATA/'p5-inventory.json').read_bytes())['rows']])
        for row in rows:
            self.assertEqual(row['results']['panoramax']['status'], 'empty')
            self.assertEqual(row['results']['kartaview']['status'], 'unavailable')

    def test_results_require_review_and_carry_no_image_urls(self):
        result = parse('kartaview', {'status': {'apiCode': 600, 'httpCode': 200},
                                     'result': {'data': [{'id': 123, 'url': 'private'}], 'hasMoreData': True}})
        self.assertEqual(result, {'ids':['123'], 'more':True, 'status':'review'})
        self.assertEqual(params('kartaview', 35.7, 51.4)['radius'], 300)
        self.assertEqual(params('panoramax', 35.7, 51.4)['bbox'], '51.396600,35.697300,51.403400,35.702700')
        self.assertEqual(parse('panoramax', {'features':[], 'links':[{'rel':'next'}]})['status'], 'review')
