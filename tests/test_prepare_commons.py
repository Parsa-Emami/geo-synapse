# SPDX-License-Identifier: MIT
"""Exercise public-only artifact assembly and resource limits without a live service."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts import prepare_commons as job


class Response:
    def __init__(self, blocks=(), redirect=None, size=None, status=200):
        self.status_code = status
        self.blocks = blocks
        self.headers = {}
        self.is_redirect = redirect is not None
        if redirect:
            self.headers['Location'] = redirect
        if size is not None:
            self.headers['Content-Length'] = str(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, size):
        yield from self.blocks


class CommonsJobTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory()))
        self.free = self.enterContext(patch.object(job.shutil, 'disk_usage'))
        self.free.return_value = SimpleNamespace(free=10 * 1024**3)
        self.small = job.Source('https://github.com/example', 'sample', 3,
                                hashlib.sha256(b'ABC').hexdigest())

    def test_disk_guard_fires_before_network_or_process_start(self):
        self.free.return_value = SimpleNamespace(free=job.RESERVE + sum(s.size for s in job.SOURCES))
        with patch.object(job, 'OUTPUT', self.work/'public.json'), \
                patch.object(job.platform, 'system', return_value='Linux'), \
                patch.object(job.platform, 'machine', return_value='x86_64'), \
                patch.object(job.requests, 'Session') as client, \
                patch.object(job.subprocess, 'run') as launch:
            with self.assertRaisesRegex(RuntimeError, 'Insufficient space'):
                job.main()
            client.assert_not_called()
            launch.assert_not_called()
        self.assertFalse(list(self.work.iterdir()))

    def test_fixed_sources_match_protocol_and_provider_sizes(self):
        self.assertEqual(tuple(item.sha256 for item in job.SOURCES[:2]), job.probe.PHOTOS)
        self.assertEqual(tuple(item.sha256 for item in job.SOURCES[-2:]), job.probe.WEIGHTS['8b'])
        self.assertEqual(sum(item.size for item in job.SOURCES[-2:]), 6_190_960_192)
        self.assertEqual(job.ARCHIVE.sha256, json.loads(job.REFERENCE.read_bytes())['runtime_archive_sha256'])

    def test_rejects_unexpected_or_insecure_redirect_without_following_it(self):
        for target in ['http://github.com/a', 'https://github.com.invalid/a', 'https://127.0.0.1/',
                       'https://example@github.com/a']:
            client = Mock()
            client.get.return_value = Response(redirect=target)
            with self.assertRaisesRegex(RuntimeError, 'Unexpected download host'):
                job.download(client, self.small, self.work, float('inf'))
            self.assertEqual(client.get.call_count, 1)
            self.assertFalse(client.get.call_args.kwargs['allow_redirects'])

    def test_deadline_and_byte_limits(self):
        client = Mock()
        with self.assertRaises(TimeoutError):
            job.download(client, self.small, self.work, -1)
        client.get.assert_not_called()
        for index, response in enumerate([Response([b'A'], size=4), Response([b'AB', b'CD']),
                                          Response([b'AB']), Response([b'XYZ'])]):
            client.get.return_value = response
            destination = self.work / str(index)
            destination.mkdir()
            with self.assertRaises(ValueError):
                job.download(client, self.small, destination, float('inf'))
            self.assertTrue(all(f.stat().st_size <= 3 for f in destination.iterdir()))

    def test_validated_approved_redirect_and_no_overwrite(self):
        client = Mock()
        client.get.side_effect = [Response(redirect='https://release-assets.githubusercontent.com/file'),
                                  Response([b'AB', b'C'], size=3), Response([b'ABC'])]
        job.download(client, self.small, self.work, float('inf'))
        self.assertEqual((self.work/'sample').read_bytes(), b'ABC')
        with self.assertRaises(FileExistsError):
            job.download(client, self.small, self.work, float('inf'))

    def test_verify_archive_before_extraction_and_server_before_launch(self):
        path = self.work / job.ARCHIVE.filename
        path.write_bytes(b'incorrect')
        with patch.object(job.tarfile, 'open') as archive, patch.object(job.probe, 'protocol') as launch:
            with self.assertRaisesRegex(ValueError, 'archive'):
                job.unpack(self.work)
            with self.assertRaisesRegex(ValueError, 'executable'):
                job.verify_protocol(path)
            archive.assert_not_called()
            launch.assert_not_called()

    def test_rejects_prompt_drift_before_running_inference(self):
        baseline = json.loads(job.REFERENCE.read_bytes())
        changed = dict(baseline, size='8b', prompt_sha256={'BASE': 'drifted'})
        with patch.object(job.probe, 'checksum', return_value=baseline['server_sha256']), \
                patch.object(job.probe, 'protocol', return_value=changed):
            with self.assertRaisesRegex(ValueError, 'protocol'):
                job.verify_protocol(self.work/'server')

    def test_only_six_fixed_sanitized_measurements_are_released(self):
        sample = {key: dict(score=4, is_judgeable=True, reason='نشانه محرمانه') for key in job.probe.INDICES_METADATA}
        sample.update(overall_quality=None, visual_evidence_summary='نشانه محرمانه')
        body = dict(choices=[dict(finish_reason='stop', message=dict(content=json.dumps(sample)))],
                    usage=dict(prompt_tokens=150, completion_tokens=100), extra='UNPUBLISHED')
        for i in (1, 2):
            for key in job.probe.PROMPTS:
                raw = self.work/f'view{i}-{key}.json'
                raw.write_text(json.dumps(body))
        (self.work/'summary.json').write_text('UNPUBLISHED')
        published = job.publishable(dict(technical_only=True), self.work)
        self.assertEqual(len(published['results']), 6)
        self.assertTrue(all(r['protocol_valid'] for r in published['results']))
        self.assertNotIn('UNPUBLISHED', str(published))
        self.assertNotIn('محرمانه', str(published))
        self.assertTrue(all(r['scores']['overall_quality'] is None for r in published['results']))
        body['usage']['completion_tokens'] = 'UNPUBLISHED'
        raw.write_text(json.dumps(body))
        with self.assertRaisesRegex(ValueError, 'token'):
            job.publishable({}, self.work)
        body['usage']['completion_tokens'] = 100
        body['choices'][0]['finish_reason'] = 'UNPUBLISHED'
        raw.write_text(json.dumps(body))
        with self.assertRaisesRegex(ValueError, 'finish'):
            job.publishable({}, self.work)
        raw.unlink()
        with self.assertRaises(FileNotFoundError):
            job.publishable({}, self.work)

    def test_ephemeral_run_cleans_sources_and_keeps_only_public_summary(self):
        def replace_download(client, source, directory, deadline):
            self.assertFalse(client.trust_env)
            (directory/source.filename).write_text('TEST PRIVATE INPUT')

        def replace_inference(args, **kwargs):
            self.assertEqual(args[args.index('--size')+1], '8b')
            self.assertEqual(set(kwargs['env']), {'PATH', 'HOME', 'PYTHON_DOTENV_DISABLED'})
            self.assertTrue(kwargs['check'])
            raw = Path(args[args.index('--output')+1])
            raw.mkdir()
            record = dict(choices=[dict(finish_reason='length', message=dict(content='TEST PRIVATE RESPONSE'))],
                          usage=dict(prompt_tokens=1200, completion_tokens=2600))
            for i in (1, 2):
                for key in job.probe.PROMPTS:
                    (raw/f'view{i}-{key}.json').write_text(json.dumps(record))

        self.enterContext(redirect_stdout(StringIO()))
        output = self.work/'public.json'
        with patch.object(job, 'OUTPUT', output), \
                patch.object(job.platform, 'system', return_value='Linux'), \
                patch.object(job.platform, 'machine', return_value='x86_64'), \
                patch.object(job, 'download', side_effect=replace_download), \
                patch.object(job, 'unpack', return_value=self.work/'server'), \
                patch.object(job, 'verify_protocol', return_value=dict(size='8b', technical_only=True)), \
                patch.object(job.subprocess, 'run', side_effect=replace_inference) as runner:
            job.main()
            with self.assertRaises(FileExistsError):
                job.main()
            runner.assert_called_once()
        self.assertEqual(list(self.work.iterdir()), [output])
        self.assertNotIn('TEST PRIVATE', output.read_text())
        result = json.loads(output.read_bytes())
        self.assertEqual(len(result['results']), 6)
        self.assertFalse(any(r['protocol_valid'] for r in result['results']))
