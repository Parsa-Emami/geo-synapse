# SPDX-License-Identifier: MIT
"""Keep the public technical check separate from private, synthetic validation panels."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import Settings
from app.main import create_app
from app.models.evaluation import PROMPT_LEVELS
from app.prompts.rubrics import INDICES_METADATA
from app.services.benchmark_service import GROUPS, MODELS, digest
from app.services.mllm_service import MODEL_SCHEMA, OLLAMA_OPTIONS, PROMPTS
from app.services.model_comparison import compare, extend, main, _canonical
from app.static.research import run_validation_scores as runner
from scripts.commons_probe import WEIGHTS


PROBE = Path(__file__).resolve().parents[1] / 'docs/open-data/commons-2b.json'
FIRST, SECOND = MODELS


def ratings(number):
    values = {key: dict(score=number, is_judgeable=True, reason='private evidence') for key in INDICES_METADATA}
    return dict(values, overall_quality=number, visual_evidence_summary='private summary')


def identities(names):
    return {m: dict(runtime='mock', digest=digest(m.encode())) for m in names}


def fixture(n=7, models=MODELS):
    ids = [f'view{i}' for i in range(n)]
    images = [dict(image_id=i, point_id=f'private-{i}', panorama_id=None, path=f'images/{i}.jpg',
                   azimuth_heading=90.0, sha256=digest(i.encode())) for i in ids]
    manifest = dict(version=1, station_id='private-station', models=list(models), prompts=PROMPTS, schema=MODEL_SCHEMA,
                    options=dict(OLLAMA_OPTIONS, temperature=0), images=images)
    scores = {m: {i: {p: ratings(2 if m == FIRST else 4) for p in PROMPT_LEVELS} for i in ids} for m in models}
    groups, status = {}, {}
    for g, reference in zip(GROUPS, [2, 5]):
        groups[g], counts = {}, {}
        for key in (*INDICES_METADATA, 'overall_quality'):
            medians = dict.fromkeys(ids, reference)
            counts[key] = len(medians)
            groups[g][key] = dict(reference_images=len(medians), human_median_scores=medians)
        status[g] = dict(remaining_by_image=dict.fromkeys(ids, 0), reference_images=counts)
    cohort = digest(_canonical(manifest))
    return dict(cohort_id=cohort, manifest=manifest, scores=scores, groups=groups,
                identities=identities(models), identity_check='verified',
                panel_status=dict(cohort_id=cohort, required_per_image_per_group=3, groups=status, image_count=n))


def pair(report):
    data = compare('validation', [report])
    return next(p for p in data['indicators']['overall_quality']['pairs']
                if p['left'] == [FIRST, 'BASE'] and p['right'] == [SECOND, 'BASE'])


class ComparisonTests(unittest.TestCase):
    def test_real_probe_is_descriptive_and_null_is_not_zero(self):
        data = compare('commons', [json.loads(PROBE.read_bytes())])
        self.assertEqual((data['technical_only'], data['image_count'], data['cluster_count']), (True, 2, 1))
        self.assertEqual(data['models'], [FIRST])
        overall = data['indicators']['overall_quality']
        self.assertEqual([r['judgeable'] for r in overall['conditions']], [1, 0, 0])
        for row in overall['pairs']:
            self.assertEqual(row['panels'], {})
            self.assertEqual(row['image_count'], 0)
            self.assertIsNone(row['delta_score'])
            self.assertIsNone(row['mean_gap'])
        width = data['indicators']['effective_sidewalk_width']['pairs'][1]
        self.assertEqual((width['left_mean'], width['right_mean'], width['mean_gap']), (3.5, 5, 1.5))
        self.assertNotIn('sha256', json.dumps(data))

    def test_two_technical_conditions_handle_invalid_and_missing_cells(self):
        original = json.loads(PROBE.read_bytes())
        # Synthetic shape check only. Never report a copied score as an inference.
        other = dict(deepcopy(original), size='8b', weight_digests=list(WEIGHTS['8b']))
        other['results'][0].update(protocol_valid=False, scores=None, finish='length')
        del other['results'][3]
        data = compare('commons', [original, other])
        result = data['indicators']['route_legibility']
        self.assertEqual(len(result['pairs']), 15)
        self.assertEqual(result['conditions'][3]['missing'], 2)
        self.assertEqual(result['conditions'][3]['invalid'], 1)
        self.assertIsNone(result['conditions'][3]['mean_score'])

    def test_probe_rejects_drift_and_duplicates(self):
        probe = json.loads(PROBE.read_bytes())
        for key in ('server_sha256', 'server_version', 'images', 'generation', 'protocol',
                    'prompt_sha256', 'schema_sha256', 'weight_digests', 'technical_only', 'server_options'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare('commons', [dict(probe, **{key: None})])
        with self.assertRaises(ValueError):
            compare('commons', [probe, probe])
        with self.assertRaises(ValueError):
            compare('commons', [dict(probe, results=probe['results']*2)])
        for invalid in (True, 0, 6, 2.2):
            probe['results'][0]['scores']['overall_quality'] = invalid
            with self.assertRaises(ValueError):
                compare('commons', [probe])

    def test_paired_intersection_and_independent_panels(self):
        report = fixture()
        report['scores'][FIRST]['view0']['BASE']['overall_quality'] = None
        del report['scores'][SECOND]['view1']['BASE']
        report['scores'][SECOND]['view2'].pop('GUIDED')
        refs = report['groups']['CITIZEN']['overall_quality']
        refs['human_median_scores'].pop('view2')
        refs['reference_images'] = 6
        report['panel_status']['groups']['CITIZEN']['reference_images']['overall_quality'] = 6
        row = pair(report)
        self.assertEqual((row['image_count'], row['mean_gap'], row['delta_score']), (5, 2, 2))
        experts = row['panels']['URBAN_EXPERT']
        self.assertEqual((experts['image_count'], experts['left_mae'], experts['right_mae']), (5, 0, 2))
        self.assertEqual(experts['ci95'], [2, 2])
        citizens = row['panels']['CITIZEN']
        self.assertEqual((citizens['image_count'], citizens['delta_mae'], citizens['ci95']), (4, -2, None))

    def test_mixed_directions_and_missing_bridge_observation(self):
        report = fixture(6)
        images = report['manifest']['images']
        images[0]['point_id'] = images[1]['point_id']
        images[1]['panorama_id'] = images[2]['panorama_id'] = 'private-panorama'
        report['cohort_id'] = report['panel_status']['cohort_id'] = digest(_canonical(report['manifest']))
        report['scores'][FIRST]['view1']['BASE']['overall_quality'] = None
        report['scores'][SECOND]['view2']['BASE']['overall_quality'] = 1
        row = pair(report)
        self.assertEqual((row['image_count'], row['cluster_count']), (5, 4))
        self.assertAlmostEqual(row['mean_gap'], 1.8)
        self.assertAlmostEqual(row['delta_score'], 1.4)
        self.assertIsNone(row['panels']['URBAN_EXPERT']['ci95'])

    def test_frozen_data_digest_runtime_alias_and_rater_guard(self):
        for change in ('cohort', 'different_digest', 'identity', 'runtime', 'alias', 'group', 'pending', 'test'):
            r = fixture()
            if change == 'cohort':
                r['manifest']['images'][0]['point_id'] = 'other'
            elif change == 'different_digest':
                r['manifest']['images'][1]['sha256'] = '0'*64
            elif change == 'identity':
                r['identities'][FIRST]['digest'] = 'unpinned'
            elif change == 'runtime':
                r['identities'][FIRST]['runtime'] = 'other'
            elif change == 'alias':
                r['identities'][FIRST]['digest'] = 'sha256:' + r['identities'][SECOND]['digest']
            elif change == 'group':
                r['panel_status']['groups']['CITIZEN']['remaining_by_image']['view0'] = 1
            elif change == 'pending':
                r['identity_check'] = 'pending'
            else:
                r['manifest']['dataset_split'] = 'main'
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare('validation', [r])

    def test_independent_reports_use_same_reference(self):
        first = fixture(1, [FIRST])
        second = fixture(1, [SECOND])
        self.assertEqual(compare('validation', [first, second])['models'], list(MODELS))
        second['groups']['CITIZEN']['route_continuity']['human_median_scores']['view0'] = 1
        with self.assertRaisesRegex(ValueError, 'human references'):
            compare('validation', [first, second])

    def test_cli_never_overwrites_outputs(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / 'public.json'
            with patch('sys.argv', ['compare', 'commons', str(PROBE), '--output', str(output)]):
                main()
                self.assertTrue(json.loads(output.read_bytes())['technical_only'])
                with self.assertRaises(FileExistsError):
                    main()

    def test_real_dashboard_export_and_additional_model_handoff(self):
        work = Path(self.enterContext(TemporaryDirectory()))
        app = create_app(Settings(data_dir=work, ai_backend='disabled'))
        client = self.enterContext(TestClient(app))
        service = app.state.collection
        station = 'TEH_METRO_VALIASR'
        base = f'/api/stations/{station}'
        point = service.registry.add_custom_point(station, 35.7, 51.4)
        photo = Image.new('RGB', (400, 400), 'blue')
        ImageDraw.Draw(photo).rectangle((50, 50, 340, 270), fill='white')
        out = BytesIO()
        photo.save(out, 'PNG')
        view, _ = service.register(out.getvalue(), point, 'FIELD_PHOTO', 90., '', 35.7, 51.4, 'fixture', 'fixture')
        iid = view['image_id']
        client.post(f'/api/images/{iid}/review', json=dict(status='ACCEPTED', sidewalk_visible=True,
                    location_verified=True, privacy_checked=True, rights_confirmed=True,
                    dataset_split='validation')).raise_for_status()
        bundle = client.post(base+'/validation-bundle')
        bundle.raise_for_status()
        for i in range(3):
            client.post('/api/evaluations/submit', json=dict(ratings(4), image_id=iid, evaluator_type='CITIZEN',
                        evaluator_id=f'private-code{i}', consent=True)).raise_for_status()
        frozen, extra = work/'v.zip', work/'e.zip'
        frozen.write_bytes(bundle.content)
        extend(frozen, ['private-org/custom:latest'], extra)
        with redirect_stdout(StringIO()), patch.object(runner, 'identities', side_effect=identities), \
                patch.object(runner, 'evaluate', return_value=ratings(5)):
            original = runner.run(frozen, work/'v.json')
            scores = runner.run(extra, work/'e.json')
        doc = client.post(base+'/validation-comparison', json=original).json()
        doc['manifest']['images'][0]['azimuth_heading'] = 90  # Browser serialization of integer-valued floats.
        result = compare('validation', [doc], [scores])
        self.assertEqual(result['models'], [FIRST, SECOND, 'model-3'])
        panels = result['indicators']['overall_quality']['pairs'][0]['panels']
        self.assertIsNone(panels['URBAN_EXPERT']['left_mae'])
        self.assertEqual(panels['CITIZEN']['left_mae'], 1)
        for token in ('private', iid, station, doc['cohort_id'], view['stored_sha256']):
            self.assertNotIn(token, json.dumps(result))
        scores['cohort_id'] = doc['cohort_id']
        with self.assertRaisesRegex(ValueError, 'Additional'):
            compare('validation', [doc], [scores])
        with ZipFile(work/'bad.zip', 'w') as archive:
            archive.writestr('validation-manifest.json', _canonical(doc['manifest']))
            archive.writestr(f'images/{iid}.jpg', b'wrong')
        with self.assertRaisesRegex(ValueError, 'digest'):
            extend(work/'bad.zip', ['private:latest'], work/'out.zip')
        self.assertFalse((work/'out.zip').exists())
