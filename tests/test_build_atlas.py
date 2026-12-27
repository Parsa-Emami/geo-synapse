# SPDX-License-Identifier: MIT
"""Exercise the downloadable atlas in temporary folders with no network or study data."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from app.services.stop_audit import audit
from app.services.teatr_audit import documents, field_sheet
from scripts.build_atlas import OPEN, build, public_views


class AtlasBuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.output = self.root / 'export'
        self.zip = self.output / 'GeoSynapse-GIS.zip'

    def test_both_models_are_bound_to_reviewed_inputs(self):
        local = copytree(OPEN, self.root / 'measurements')
        large = local / 'commons-8b.json'
        with patch('scripts.build_atlas.OPEN', local):
            build(self.output)
            report = json.loads((self.output / 'comparison.json').read_bytes())
            self.assertEqual(report['models'], ['qwen3-vl:2b-instruct', 'qwen3-vl:8b-instruct'])
            self.assertEqual(len(report['indicators']), 11)
            for item in report['indicators'].values():
                self.assertEqual(len(item['pairs']), 15)
                self.assertTrue(all(not row['panels'] for row in item['pairs']))
            overall = report['indicators']['overall_quality']
            self.assertEqual([c['judgeable'] for c in overall['conditions']], [1, 0, 0, 2, 1, 0])
            for key in ('overall_quality', 'crossing_conditions'):
                pairs = report['indicators'][key]['pairs']
                diagonal = [p for p in pairs if p['left'][0] != p['right'][0] and p['left'][1] == p['right'][1]]
                self.assertEqual([p['image_count'] for p in diagonal],
                                 [1, 0, 0] if key == 'overall_quality' else [0, 0, 1])
            large.write_bytes(large.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'measurements changed'):
                build(self.output)
            large.unlink()
            with self.assertRaises(FileNotFoundError):
                build(self.output)

    def test_public_probe_projection_retains_scores_without_free_text(self):
        original = json.loads((OPEN / 'commons-2b.json').read_bytes())
        original['results'][0]['reason'] = 'do not copy'
        rows = public_views([original])['qwen3-vl:2b-instruct']
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0]['scores']['overall_quality'], 4)
        self.assertEqual(rows[0]['flags'], ['uniform_all_indices', 'repeated_reason'])
        self.assertNotIn('do not copy', json.dumps(rows))
        original['results'][0]['quality_checks']['flags'] = ['do not copy']
        with self.assertRaisesRegex(ValueError, 'flags'):
            public_views([original])

    def test_offline_map_and_gis_summary_match_the_original_audit(self):
        build(self.output)
        files, html = documents()
        with ZipFile(self.zip) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read('report.html').decode(), html)
            for name, layer in files.items():
                self.assertEqual(json.loads(archive.read(name)), layer, name)
            sheet = field_sheet(files['targets.geojson']).encode('utf-8-sig')
            self.assertEqual(archive.read('fieldwork.csv'), sheet)
            self.assertEqual((self.output / 'fieldwork.csv').read_bytes(), sheet)
            self.assertEqual(sha256(archive.read('teatr.xml')).hexdigest(), files['summary.json']['snapshot_sha256'])
            for name in ('README.md', 'stops/README.md'):
                text = archive.read(name).decode()
                self.assertIn('©', text)
                self.assertIn('ODbL', text)
                self.assertIn('https://www.openstreetmap.org/copyright', text)
                self.assertNotIn('](../', text)
        atlas = json.loads((self.output / 'atlas.json').read_bytes())
        self.assertEqual(len(atlas['scenarios'][-1]['samples']), 112)
        self.assertTrue(all(s['paths'] for s in atlas['scenarios']))
        self.assertEqual(len(atlas['gates']), 8)
        self.assertEqual(len(atlas['stations']), 10)
        # Stable archive bytes do not depend on the source files' modification times.
        first = self.zip.read_bytes()
        build(self.output)
        self.assertEqual(first, self.zip.read_bytes())

    def test_only_audited_inputs_are_included_and_can_replay_the_stop_audit(self):
        local = copytree(OPEN, self.root / 'snapshots')
        (local / 'stops' / 'unreviewed.osm').write_text('not for export')
        (local / 'draft.csv').write_text('private')
        with patch('scripts.build_atlas.OPEN', local):
            build(self.output)
        stops = self.root / 'replay'
        stops.mkdir()
        with ZipFile(self.zip) as archive:
            report = json.loads(archive.read('stop-audit.json'))
            self.assertEqual(len(report['candidates']), 10)
            csv_data = archive.read('stops/selected.csv')
            self.assertEqual(archive.read('selected.csv'), csv_data)
            self.assertEqual(sha256(csv_data).hexdigest(), report['candidates_sha256'])
            (stops / 'selected.csv').write_bytes(csv_data)
            names = {*documents()[0], 'report.html', 'README.md', 'teatr.xml', 'fieldwork.csv',
                     'selected.csv', 'stop-audit.json', 'stops/README.md', 'stops/selected.csv'}
            for row in report['candidates']:
                name = row['candidate_id'] + '.osm'
                names.add('stops/' + name)
                data = archive.read('stops/' + name)
                self.assertEqual(sha256(data).hexdigest(), row['snapshot_sha256'])
                (stops / name).write_bytes(data)
            self.assertCountEqual(archive.namelist(), names)
        self.assertEqual(audit(stops / 'selected.csv', stops), report)

    def test_no_archive_for_unstripped_osm_or_unreviewed_station_columns(self):
        local = copytree(OPEN, self.root / 'snapshots')
        target = next((local / 'stops').glob('*.osm'))
        clean = target.read_bytes()
        target.write_bytes(clean.replace(b'<node ', b'<node user="editor" ', 1))
        with patch('scripts.build_atlas.OPEN', local):
            with self.assertRaisesRegex(ValueError, 'stripped'):
                build(self.output)
            self.assertFalse(self.zip.exists())
            target.write_bytes(clean)
            table = local / 'stops' / 'selected.csv'
            table.write_bytes(table.read_bytes().replace(b'lines,source_ids,status', b'lines,source_ids,status,notes'))
            with self.assertRaisesRegex(ValueError, 'station fields'):
                build(self.output)
            self.assertFalse(self.zip.exists())
