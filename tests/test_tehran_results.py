# SPDX-License-Identifier: MIT
"""Synthetic Tehran measurement matrices. No photos, inference, or survey input."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import tehran_results as target


FIRST, SECOND, THIRD = target.INDICATORS[:3]


def cell(view, level, key, *, old=False):
    scores = {name: 1 + i % 5 for i, name in enumerate(target.INDICATORS)}
    result = dict(view=view, level=level, finish='stop', protocol_valid=True, persian_screen=True,
                  response_sha256=hashlib.sha256(key.encode()).hexdigest(), scores=scores,
                  tokens=dict(prompt_tokens=1111, completion_tokens=111),
                  quality_checks=dict(flags=[], repeated_indices=[], judgeable_indices=10))
    if not old:
        result['elapsed_seconds'] = 4.25
    return result


class TehranResultsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.header, baseline = target._reference()
        for size, info in baseline.items():
            info['results'] = [cell(i+1, level, f'{size}:historical:{i}:{level}', old=True)
                               for i in range(2) for level in target.LEVELS]
        self.enterContext(patch.object(target, '_reference', return_value=(self.header, baseline)))
        self.reports = {}
        for photo in self.header['photos']:
            source, i = photo['source'], photo['index']
            for size, model in self.header['models'].items():
                rows = [cell(1, level, f'{size}:{source}:{i}:{level}') for level in target.LEVELS]
                self.reports[source, i, size] = dict(self.header['common'], **photo, **model,
                                                     run_date=baseline[size]['run_date'], results=rows)
        self.paths = [self.tmp / f'{i}.json' for i in range(len(self.reports))]

    def write(self):
        for path, report in zip(self.paths, self.reports.values(), strict=True):
            path.write_text(json.dumps(report), encoding='utf-8')

    def test_cli_sorted_bounded_and_exclusive(self):
        self.write()
        result = target.collect(reversed(self.paths))
        output = Path(self.enterContext(TemporaryDirectory())) / 'public.json'
        with patch('sys.argv', ['tehran_results', '--input', str(self.tmp), '--output', str(output)]):
            target.main()
            self.assertEqual(result, target.read(output))
            self.assertLess(output.stat().st_size, 80_000)
            self.assertNotIn('url', output.read_text())
            with self.assertRaises(FileExistsError):
                target.main()
        public = target.summarize(result)
        self.assertLess(len(json.dumps(public)), 100_000)
        self.assertEqual(len(public['views']), 8)
        self.assertEqual(len(public['indicators']), 11)
        self.assertEqual(len(public['by_level']), 3)
        self.assertIs(public['human_ratings'], False)
        self.assertIs(public['technical_only'], True)
        self.assertEqual(public['views'][0]['id'], self.header['photos'][0]['id'])
        self.assertNotIn('response_sha256', json.dumps(public))

    def test_pairwise_signed_change_missing_and_invalid(self):
        for i in range(8):
            for size in target.SIZES:
                self.reports['tehran', i, size]['results'][0]['scores']['overall_quality'] = None
        for i, size, new in [(0, '8b', 4), (1, '2b', 3)]:
            self.reports['tehran', i, size]['results'][0]['scores'][FIRST] = new
        missing = self.reports['tehran', 2, '2b']['results'][0]
        missing['scores'][FIRST] = None
        missing['quality_checks']['judgeable_indices'] = 9
        bad = self.reports['tehran', 3, '8b']['results'][0]
        bad.update(finish='length', protocol_valid=False, scores=None, persian_screen=None)
        del bad['quality_checks']
        flagged = self.reports['tehran', 4, '8b']['results'][0]
        flagged['persian_screen'] = False
        flagged['quality_checks'].update(flags=['repeated_reason', 'check_language'],
                                         repeated_indices=[[FIRST, SECOND, THIRD]])
        self.write()
        public = target.summarize(target.collect(self.paths))
        by = public['by_level']['BASE']
        self.assertEqual(by[FIRST], dict(n=8, small=7, large=7, shared=6, changed=2, mad=5/6, delta=1/6))
        self.assertEqual(by[SECOND]['shared'], 7)
        self.assertEqual(by['overall_quality'], dict(n=8, small=0, large=0, shared=0, changed=0,
                                                    mad=None, delta=None))
        self.assertEqual(public['by_level']['EXPERT'][FIRST]['shared'], 8)
        self.assertIsNone(public['views'][3]['models']['8b']['BASE']['scores'])
        self.assertEqual(public['views'][4]['models']['8b']['BASE']['flags'], flagged['quality_checks']['flags'])

    def test_retest_distinguishes_digest_vector_and_shared_scores(self):
        rows = self.reports['historical', 1, '8b']['results']
        for i, row in enumerate(rows):
            row['response_sha256'] = hashlib.sha256(str(i).encode()).hexdigest()
        rows[0]['scores'][FIRST] = 5
        rows[1]['scores']['overall_quality'] = None
        self.write()
        retest = target.summarize(target.collect(self.paths))['retest']
        self.assertEqual(retest['8b'], dict(responses=6, valid_pairs=6, hash_matches=3, numeric_matches=4,
                                            shared=65, changed=1, mad=4/65, delta=4/65))
        self.assertEqual(retest['2b']['shared'], 66)
        self.assertEqual(retest['2b']['hash_matches'], 6)
        self.assertEqual(retest['2b']['numeric_matches'], 6)

    def test_reject_incomplete_duplicate_or_ambiguous_inputs(self):
        self.write()
        for selection in [self.paths[:-1], self.paths + self.paths[:1], [self.paths[0]] * 20]:
            with self.assertRaises(ValueError):
                target.collect(selection)
        self.paths[0].write_text('{"id": "x", "id": "x"}')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            target.collect(self.paths)
        with self.assertRaisesRegex(ValueError, 'digest'):
            target.read(self.paths[0], '0'*64)

    def test_all_metadata_pinned(self):
        self.write()
        original = self.reports['tehran', 0, '2b']
        for key in list(original) + ['secret_text']:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.paths[0].write_text(json.dumps(dict(original, **{key: 'forged'})))
                target.collect(self.paths)
        for key, value in [('index', False), ('repeat', True), ('run_date', '2026-02-30'),
                           ('run_date', '9999-12-31'), ('point_count', 1.0), ('technical_only', 1)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.paths[0].write_text(json.dumps(dict(original, **{key: value})))
                target.collect(self.paths)

    def test_invalid_cells_and_conflicting_hashes(self):
        self.write()
        original = self.reports['tehran', 0, '2b']
        for field, value in [
            ('scores.'+FIRST, True), ('scores.'+FIRST, 0), ('scores.'+SECOND, 5.0),
            ('scores.overall_quality', 6), ('scores.unexpected', None), ('scores.'+FIRST, None),
            ('tokens.prompt_tokens', True), ('tokens.completion_tokens', 2601), ('level', 'GUIDED'),
            ('view', True), ('quality_checks.flags', ['uniform_all_indices']),
            ('quality_checks.repeated_indices', [[FIRST, FIRST, FIRST]]), ('quality_checks.private', 'text'),
            ('response_sha256', 'g' * 64), ('protocol_valid', False), ('persian_screen', False),
            ('elapsed_seconds', float('nan')), ('elapsed_seconds', -1), ('finish', 'length'),
            ('protocol_valid', 1), ('model_text', 'private')
        ]:
            bad = deepcopy(original)
            item = bad['results'][0]
            *parents, key = field.split('.')
            for parent in parents:
                item = item[parent]
            item[key] = value
            self.paths[0].write_text(json.dumps(bad))
            with self.subTest(key=field, value=value), self.assertRaises(ValueError):
                target.collect(self.paths)
        duplicate = deepcopy(original)
        duplicate['results'][0]['response_sha256'] = duplicate['results'][1]['response_sha256']
        duplicate['results'][0]['scores'][FIRST] = 5
        self.paths[0].write_text(json.dumps(duplicate))
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            target.collect(self.paths)

    def test_compact_file_revalidated(self):
        self.write()
        original = target.collect(self.paths)
        for item in ('metadata', 'extra', 'duplicate', 'cell'):
            result = deepcopy(original)
            if item == 'metadata':
                result['common']['server_sha256'] = 'a'*64
            elif item == 'extra':
                result['runs'][0]['text'] = 'private'
            elif item == 'duplicate':
                result['runs'][-1] = result['runs'][0]
            else:
                result['runs'][-1]['results'][0]['scores'][FIRST] = 6
            with self.subTest(key=item), self.assertRaises(ValueError):
                target.summarize(result)
