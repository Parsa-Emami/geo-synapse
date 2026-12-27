# SPDX-License-Identifier: MIT
"""Open-image pairing tests. All network and inference calls are fixtures."""
from contextlib import nullcontext, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from PIL import Image, UnidentifiedImageError

from scripts import open_pair as job


def photo(kind='JPEG', *, source='tehran', label='a'):
    content = io.BytesIO()
    Image.new('RGB', (32, 20), 'gray').save(content, format=kind)
    raw = content.getvalue()
    return raw, dict(id=label, source=source, url='https://upload.wikimedia.org/test/photo',
                     sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw), private='DO_NOT_EXPORT')


def response(finish='stop'):
    fields = {k: dict(score=3, reason='اطلاعات محرمانه', is_judgeable=True) for k in job.probe.INDICES_METADATA}
    fields.update(overall_quality=None, visual_evidence_summary='DO_NOT_EXPORT')
    return dict(choices=[dict(finish_reason=finish, message=dict(content=json.dumps(fields)))],
                usage=dict(prompt_tokens=100, completion_tokens=50), private='DO_NOT_EXPORT')


class PairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.raw, self.record = photo()

    def test_selects_source_relative_index_without_implicitly_grouping_across_sources(self):
        _, other = photo(source='other')
        _, png = photo(kind='PNG', label='b')
        png['url'] = 'https://raw.githubusercontent.com/test/source/commit/img.png'
        name, item = job.select([self.record, other, png], 'tehran', 1)
        self.assertEqual(name, 'b')
        self.assertEqual(item.sha256, png['sha256'])
        self.assertEqual(item.filename, 'view')
        for source, index in [('other', 1), ('../tehran', 0), ('', 0), ('a b', 0),
                              ('tehran', -1), ('tehran', True), ('tehran', 2)]:
            with self.assertRaises(ValueError):
                job.select([self.record, other, png], source, index)

    def test_rejects_unreviewed_origins_and_unsafe_manifest_rows(self):
        bad_urls = ['https://upload.wikimedia.org@evil.test/view', 'https://upload.wikimedia.org.evil.test/a',
                    'https://localhost/a', 'http://upload.wikimedia.org/a', 'https://upload.wikimedia.org/a?k=x',
                    'https://upload.wikimedia.org:1234/a', 'https://upload.wikimedia.org/a#b']
        for field, value in [('url', link) for link in bad_urls] + [
                ('bytes', True), ('bytes', job.MAX_BYTES+1), ('bytes', 0), ('id', '/tmp/private'),
                ('sha256', 'A'*64), ('sha256', '0')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                job.select([dict(self.record, **{field:value})], 'tehran', 0)
        for clone in [dict(self.record, id='diff'), dict(self.record, sha256='0'*64)]:
            with self.assertRaisesRegex(ValueError, 'Repeated'):
                job.select([self.record, clone], 'tehran', 0)

    def test_matches_both_ollama_receipts(self):
        for size, expected in [('2b', (1_108_016_576, 822_540_352)), ('8b', (5_028_391_520, 1_162_568_672))]:
            inputs = job.model_files(size)
            self.assertEqual(tuple(s.size for s in inputs), expected)
            self.assertEqual(tuple(s.sha256 for s in inputs), job.probe.WEIGHTS[size])
            self.assertTrue(all(s.url == job.resources.BLOB_BASE + s.sha256 for s in inputs))
        with self.assertRaises(ValueError):
            job.model_files('custom')

    def test_pinned_image_format_size_and_hash(self):
        filename = self.tmp/'view'
        for kind in ('JPEG', 'PNG', 'GIF'):
            raw, row = photo(kind)
            filename.write_bytes(raw)
            _, spec = job.select([row], 'tehran', 0)
            if kind == 'GIF':
                with self.assertRaises(UnidentifiedImageError):
                    job.image_bytes(filename, spec)
                continue
            content, mime = job.image_bytes(filename, spec)
            self.assertEqual(content, raw)
            self.assertEqual(mime, 'image/'+kind.lower())
            with patch.object(job, 'MAX_PIXELS', 1), self.assertRaisesRegex(ValueError, 'megapixels'):
                job.image_bytes(filename, spec)
            filename.write_bytes(raw[:-1] + bytes([raw[-1]^1]))
            with self.assertRaisesRegex(ValueError, 'matches'):
                job.image_bytes(filename, spec)

    def test_three_requests_use_identical_image_settings_and_elapsed_time(self):
        local = Mock()
        local.post.return_value.status_code = 200
        local.post.return_value.json.side_effect = [response(), response('length'), response()]
        raw, _ = photo('PNG')
        with patch.object(job, 'monotonic', side_effect=[0., 1.5, 2., 4., 5., 5.5]):
            rows = job.evaluate(local, 'http://127.0.0.1:18325', raw, 'image/png')
        self.assertEqual([r['elapsed_seconds'] for r in rows], [1.5, 2., .5])
        self.assertEqual([r['level'] for r in rows], ['BASE', 'GUIDED', 'EXPERT'])
        self.assertIsNone(rows[1]['scores'])
        self.assertFalse(rows[1]['protocol_valid'])
        self.assertIsNone(rows[2]['scores']['overall_quality'])
        for call, level in zip(local.post.call_args_list, job.probe.PROMPTS, strict=True):
            expected = job.probe.request_body(raw, level)
            image = expected['messages'][0]['content'][0]['image_url']
            image['url'] = image['url'].replace('image/jpeg', 'image/png')
            self.assertEqual(call.kwargs['json'], expected)
            self.assertFalse(call.kwargs['allow_redirects'])
        self.assertNotIn('DO_NOT_EXPORT', str(rows))

    def setup_runner(self):
        source = self.tmp/'manifest.json'
        source.write_text(json.dumps([self.record]), encoding='utf-8')
        self.enterContext(patch.object(job, 'MANIFEST', source))
        self.enterContext(patch.object(job, 'OUTPUT_DIR', self.tmp/'results'))
        self.enterContext(patch.object(job.platform, 'system', return_value='Linux'))
        self.enterContext(patch.object(job.platform, 'machine', return_value='x86_64'))

        def fake_download(client, item, directory, deadline, *, hosts):
            self.assertFalse(client.trust_env)
            expected = job.IMAGE_HOSTS if item.filename == 'view' else job.resources.HOSTS
            self.assertEqual(hosts, expected)
            (directory/item.filename).write_bytes(self.raw if item.filename == 'view' else b'DO_NOT_EXPORT')

        self.download = self.enterContext(patch.object(job.resources, 'download', side_effect=fake_download))
        self.space = self.enterContext(patch.object(job.resources, 'require_space'))
        self.enterContext(patch.object(job.resources, 'unpack', return_value=self.tmp/'server'))
        self.verify = self.enterContext(patch.object(job.resources, 'verify_protocol',
                                                     side_effect=lambda _, size: dict(size=size, technical_only=True)))
        self.local = Mock()
        self.local.post.return_value.status_code = 200
        self.local.post.return_value.json.return_value = response()
        self.serve = self.enterContext(patch.object(job.probe, 'serve', return_value=nullcontext(
            (self.local, 'http://127.0.0.1:18325'))))

    def test_full_public_summary_and_repeat_label(self):
        self.setup_runner()
        for size, repeat in [('2b', False), ('8b', True)]:
            path = job.run(size, 'tehran', 0, repeat=repeat)
            summary = json.loads(path.read_bytes())
            self.assertEqual(path.name, f'probe-tehran-0-{size}.json')
            self.assertEqual(summary['size'], size)
            self.assertEqual(summary['repeat'], 2 if repeat else 1)
            self.assertEqual(summary['images'], [self.record['sha256']])
            self.assertEqual(len(summary['results']), 3)
            self.assertTrue(summary['technical_only'])
            self.assertNotIn('DO_NOT_EXPORT', str(summary))
            self.assertNotIn('محرمانه', str(summary))
            self.assertNotIn(self.record['url'], str(summary))
            self.assertFalse(any(p.is_dir() for p in path.parent.iterdir()))
            self.verify.assert_called_with(self.tmp/'server', size=size)
            with self.assertRaises(FileExistsError):
                job.run(size, 'tehran', 0)
        self.assertEqual(self.serve.call_count, 2)
        self.assertEqual(self.download.call_count, 8)

    def test_failed_download_or_inference_does_not_publish(self):
        self.setup_runner()
        self.space.side_effect = RuntimeError('No disk')
        with self.assertRaisesRegex(RuntimeError, 'No disk'):
            job.run('8b', 'tehran', 0)
        self.download.assert_not_called()
        self.space.side_effect = None
        self.verify.side_effect = ValueError('Protocol drift')
        with self.assertRaisesRegex(ValueError, 'Protocol drift'):
            job.run('8b', 'tehran', 0)
        self.assertEqual(self.download.call_count, 2)
        self.serve.assert_not_called()
        self.verify.side_effect = None
        self.local.post.return_value.status_code = 502
        with self.assertRaisesRegex(RuntimeError, '502'):
            job.run('8b', 'tehran', 0)
        self.assertFalse(list(job.OUTPUT_DIR.iterdir()))
