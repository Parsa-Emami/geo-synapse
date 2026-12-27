# SPDX-License-Identifier: MIT
"""Exercise the blind CPU wire format with synthetic model outputs and synthetic references."""
from copy import deepcopy
import json
from math import sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from scripts import mumbai_cpu as cpu, mumbai_report as report


def shards(size):
    manifest = cpu.MANIFEST.read_bytes().replace(b'\r\n', b'\n')
    base = report.read(report.OPEN / 'commons-2b.json')
    base['weight_digests'] = list(cpu.probe.WEIGHTS[size])
    records = []
    for shard in range(cpu.SHARDS):
        with patch.object(cpu.resources, 'verify_protocol', return_value=base):
            header = cpu.protocol(None, size, shard, manifest)
        responses = []
        for i, item in cpu.photos(manifest, shard).items():
            scores = dict.fromkeys(cpu.KEYS, 2 if size == '2b' else 5)
            row = cpu.missing(i, item, 'ok')
            row.update(scores=scores, elapsed_seconds=0.2, finish='stop',
                       tokens=dict(prompt_tokens=328, completion_tokens=41),
                       response_sha256=cpu.sha(json.dumps(scores).encode()))
            responses.append(row)
        records.append(dict(header, results=responses, complete=True, run_date=f'2026-02-0{1 + shard % 2}'))
    return records


def reference():
    return dict(schema='mumbai-human-v1', source='mumbai', doi=report.DOI, attributes=list(cpu.KEYS),
                scale=[1, 7], manifest_sha256=report.MANIFEST_SHA256, ratings_sha256=report.RATINGS_SHA256,
                images=[dict(id=str(i), attributes={k: dict(n=5, median=3.5) for k in cpu.KEYS})
                        for i in range(200)], audit=dict(raters=10))


class MumbaiReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = {s: shards(s) for s in report.SIZES}
        cls.compact = {s: report.verify(cls.raw[s], s) for s in report.SIZES}

    def test_cpu_artifacts_round_trip_and_reject_edited_human_reference(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        (directory / 'commons-2b.json').write_bytes((report.OPEN / 'commons-2b.json').read_bytes())
        (directory / 'mumbai-inputs.json').write_bytes(cpu.MANIFEST.read_bytes())
        ref = report.compact(reference()).encode()
        target = directory / 'mumbai-human.json'
        target.write_bytes(ref)
        self.enterContext(patch.object(report, 'OPEN', directory))
        self.enterContext(patch.object(report, 'HUMAN_SHA256', cpu.sha(ref)))
        for size, batch in self.raw.items():
            for row in batch:
                output = directory / f"mumbai-{row['shard']}-{size}.json"
                cpu.save(output, {k: v for k, v in row.items() if k not in ('results', 'complete', 'run_date')},
                         {r['index']: r for r in row['results']})
            model = report.collect(directory, size)
            self.assertEqual(model['rows'], self.compact[size]['rows'])
            (directory / f'mumbai-{size}.json').write_bytes(report.compact(model).encode())
        self.assertEqual(report.summary(), report.analyze(reference(), self.compact))
        target.write_bytes(ref.replace(b'3.5', b'4.5', 1))
        with self.assertRaisesRegex(ValueError, 'human reference'):
            report.summary()
        target.write_bytes(b'{"safe":1,"safe":2}')
        with self.assertRaisesRegex(ValueError, 'Repeated field'):
            report.read(target)

    def test_exact_protocol_complete_shards_and_distinct_photos(self):
        baseline = self.raw['2b']
        self.assertEqual(report.verify(iter(baseline), '2b')['dates'], ['2026-02-01', '2026-02-02'])
        for header in [dict(shard=False), dict(complete=1), dict(run_date=None), dict(run_date='2026-02-30'),
                       dict(generation=dict(cpu.PARAMS, temperature=False)), dict(server_version='drift'),
                       dict(prompt_sha256='a'*64), dict(manifest_sha256='a'*64), dict(weight_digests=[]),
                       dict(results=baseline[0]['results'][:-1]), dict(extra='private')]:
            with self.subTest(change=list(header)), self.assertRaises(ValueError):
                report.verify([dict(baseline[0], **header), *baseline[1:]], '2b')
        for incorrect in (baseline[:-1], baseline + [baseline[0]], [baseline[1], *baseline[1:]], self.raw['8b']):
            with self.assertRaises(ValueError):
                report.verify(incorrect, '2b')
        for change in (dict(id=0), dict(index=False), baseline[0]['results'][1], baseline[1]['results'][0],
                       dict(image_sha256='a'*64), dict(text='private'), dict(finish='length')):
            edited = deepcopy(baseline)
            edited[0]['results'][0].update(change)
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                report.verify(edited, '2b')

    def test_failure_rows_and_unjudgeable_values_remain_distinct(self):
        raw = deepcopy(self.raw['2b'])
        first = raw[0]['results']
        first[0].update(status='invalid', finish='length', scores=None)
        first[1].update(status='download_error', scores=None, elapsed_seconds=None,
                        response_sha256=None, tokens=None, finish=None)
        first[2].update(status='inference_error', scores=None, response_sha256=None, tokens=None, finish=None)
        first[3]['scores']['safe'] = None
        first.reverse()
        data = report.verify(raw, '2b')
        self.assertEqual([r['id'] for r in data['rows']], list(range(200)))
        human = reference()
        human['images'][10]['attributes']['safe']['n'] = 2
        result = report.analyze(human, dict(self.compact, **{'2b': data}))
        self.assertEqual(result['valid'], {'2b': 197, '8b': 200})
        self.assertIsNone(result['rows'][10]['reference']['safe']['median'])
        safe = result['metrics']['safe']
        self.assertEqual((safe['small'], safe['large'], safe['shared']), (196, 200, 195))
        self.assertEqual(safe['wins'], [0, 195, 0])
        self.assertEqual(result['metrics']['lively']['shared'], 197)
        self.assertEqual(result['macro'], dict(small_mae=1.5, large_mae=1.5, midpoint_mae=0.5, delta=0))

    def test_compact_revalidation_prevents_ambiguous_or_private_rows(self):
        for change in (dict(id=False), dict(id=1), dict(status='missing', scores=None), dict(status='invalid'),
                       dict(status='download_error', scores=None), dict(response_sha256='private'),
                       dict(seconds=float('nan')), dict(seconds=float('inf')), dict(seconds=-1), dict(seconds=True),
                       dict(tokens=dict(prompt_tokens=1, completion_tokens=131)), dict(tokens=None),
                       dict(extra='private'), dict(scores=None), dict(scores=dict.fromkeys(cpu.KEYS, True)),
                       dict(scores=dict.fromkeys(cpu.KEYS, 8)), dict(scores={'safe': 4})):
            edited = deepcopy(self.compact)
            edited['2b']['rows'][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                report.analyze(reference(), edited)
        for change in (dict(dates=[]), dict(dates=['2026-01-01']*2), dict(shards=8.0), dict(rows=[])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report.analyze(reference(), {'2b': dict(self.compact['2b'], **change), '8b': self.compact['8b']})
        for change in (dict(n=True), dict(n=11), dict(median=True), dict(median=8), dict(median=float('nan'))):
            human = reference()
            human['images'][0]['attributes']['safe'].update(change)
            with self.assertRaises(ValueError):
                report.analyze(human, self.compact)
        human = reference()
        human['audit']['respondent'] = 'private'
        with self.assertRaises(ValueError):
            report.analyze(human, self.compact)

    def test_paired_metrics_against_hand_calculation_and_independent_resampling(self):
        samples = [(1, 2, 3.5), (7, 4, 5), (3, 3, 2), (2, 6, 2), (5, 2, 6)]
        row = report.error_metrics(samples)
        self.assertEqual(row, report.error_metrics(samples))
        self.assertEqual(row['wins'], [2, 1, 2])
        self.assertEqual(row['small_mae'], 6.5 / 5)
        self.assertEqual(row['large_mae'], 11.5 / 5)
        self.assertEqual(row['midpoint_mae'], 7.5 / 5)
        self.assertAlmostEqual(row['small_rmse'], sqrt(12.25 / 5))
        self.assertAlmostEqual(row['large_rmse'], sqrt(36.25 / 5))
        self.assertEqual(row['delta'], 1)
        # Resample row indices, then interpolate the sorted means by hand.
        changes = [-1, -1, 0, 4, 3]
        indices = np.random.default_rng(42).integers(5, size=(2000, 5))
        means = sorted(sum(changes[i] for i in sample) / 5 for sample in indices)
        expected = [0.025 * means[49] + 0.975 * means[50], 0.975 * means[1949] + 0.025 * means[1950]]
        np.testing.assert_allclose(row['ci95'], expected)
        self.assertIsNone(report.error_metrics(samples[:4])['ci95'])

    def test_rank_ties_constant_series_bias_and_matched_latency(self):
        d = report.diagnostics([(2, 4, 1), (2, 4, 1), (5, 4, 4)])
        self.assertAlmostEqual(d['small_rho'], 1)
        self.assertIsNone(d['large_rho'])
        self.assertEqual(d['small_bias'], 1)
        self.assertEqual(d['large_bias'], 2)
        self.assertTrue(all(v is None for v in report.diagnostics([]).values()))
        data = deepcopy(self.compact)
        data['2b']['rows'][10]['status'] = 'invalid'
        self.assertEqual(report.timing(data), dict(shared=199, median_seconds={'2b': .2, '8b': .2}))

    def test_bounds_include_every_integer_and_bootstrap_preserves_photo_pairs(self):
        row = dict(reference={k: dict(median=3.5) for k in report.ATTRIBUTES},
                   small=dict.fromkeys(report.ATTRIBUTES, 2), large=dict.fromkeys(report.ATTRIBUTES, 5))
        full = report.sensitivity([row]*6)
        self.assertEqual(full, dict(ci95=[0,0], full_delta_bounds=[0,0], missing_cells=0))
        row['large']['safe'] = None
        limited = report.sensitivity([row]*6)
        self.assertIsNone(limited['ci95'])
        self.assertEqual(limited['missing_cells'], 6)
        self.assertEqual(limited['full_delta_bounds'], [-1/6, 2/6])
        self.assertIsNone(row['large']['safe'])
        row['reference']['safe']['median'] = None
        self.assertIsNone(report.sensitivity([row]*6)['full_delta_bounds'])

    def test_nonoverlap_hides_macro_even_if_both_models_provided_ratings(self):
        outputs = deepcopy(self.compact)
        for size, offset in zip(report.SIZES, (0, 1)):
            for row in outputs[size]['rows'][offset::2]:
                row['scores']['safe'] = None
        data = report.analyze(reference(), outputs)
        safe = data['metrics']['safe']
        self.assertEqual((safe['small'], safe['large'], safe['shared']), (100, 100, 0))
        self.assertTrue(all(v is None for k, v in safe.items() if k not in ('small', 'large', 'shared')))
        self.assertTrue(all(value is None for value in data['macro'].values()))
