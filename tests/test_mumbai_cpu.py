# SPDX-License-Identifier: MIT
"""Blind image-only Mumbai pilot tests. No remote access or actual scores."""
from contextlib import nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import mumbai_cpu as job


class MumbaiTests(unittest.TestCase):
    def setUp(self):
        self.manifest = job.MANIFEST.read_bytes()
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.items = job.photos(self.manifest, 0)
        self.ratings = dict(zip(job.KEYS, [1, 2, 3, 4, None, 7], strict=True))
        self.body = dict(choices=[dict(message=dict(content=json.dumps(self.ratings)), finish_reason='stop')],
                         usage=dict(prompt_tokens=455, completion_tokens=38), extra='PRIVATE')
        self.client = Mock()
        self.client.post.return_value.status_code = 200
        self.client.post.return_value.json.return_value = self.body

    def test_disjoint_shards_match_every_pinned_public_image_and_exclude_labels(self):
        seen = set()
        for shard in range(8):
            images = job.photos(self.manifest, shard)
            self.assertEqual(list(images), list(range(shard, 200, 8)))
            self.assertEqual(len(images), 25)
            seen.update(row.sha256 for row in images.values())
        self.assertEqual(len(seen), 200)
        for bad in (-1, 8, True):
            with self.assertRaises(ValueError):
                job.photos(self.manifest, bad)
        for change in (dict(id='x'), dict(score=4), dict(url='https://wrong.com/a.jpg'),
                       dict(sha256='abc'), dict(bytes=-1), dict(source='other')):
            rows = json.loads(self.manifest)
            rows[0].update(change)
            with self.assertRaises(ValueError):
                job.photos(json.dumps(rows), 0)

    def test_public_cdn_keeps_original_bytes_and_digests(self):
        for shard in range(8):
            items = job.photos(self.manifest, shard)
            cdn = job.published_assets(items)
            for i, item in items.items():
                self.assertTrue(cdn[i].url.startswith('https://' + job.ASSET_HOST + '/'))
                self.assertNotIn('?', cdn[i].url)
                self.assertEqual((cdn[i].filename, cdn[i].sha256, cdn[i].size),
                                 (item.filename, item.sha256, item.size))
        path = self.work / 'unknown.json'
        path.write_text('[]')
        with patch.object(job, 'ASSETS', path), self.assertRaisesRegex(ValueError, 'Unreviewed'):
            job.published_assets(self.items)

    def test_fixed_prompt_one_to_seven_and_no_filename_or_human_reference(self):
        request = job.request(b'photo')
        self.assertEqual(request['max_tokens'], 130)
        self.assertEqual(request['temperature'], 0)
        self.assertIn('1 (not at all) to 7 (very much)', job.PROMPT)
        self.assertEqual(request['messages'][0]['content'][1]['text'], job.PROMPT)
        self.assertNotIn('Mumbai', str(request))
        self.assertNotIn('Clip_number', str(request))
        self.assertEqual(job.OPTIONS[job.OPTIONS.index('--image-min-tokens')+1], '256')
        self.assertEqual(job.OPTIONS[job.OPTIONS.index('--image-max-tokens')+1], '384')
        self.assertEqual(job.probe.OPTIONS[job.probe.OPTIONS.index('--image-min-tokens')+1], '1024')

    def predict(self):
        return job.predict(self.client, 'http://127.0.0.1:18325', 0, self.items[0], b'photo')

    def test_masks_missing_invalid_or_truncated_scores_and_never_leaks_text(self):
        result = self.predict()
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['scores'], self.ratings)
        self.assertNotIn('PRIVATE', json.dumps(result))
        for value in (0, 8, 1.5, '5', True, {'secret': 'PRIVATE'}):
            self.body['choices'][0]['message']['content'] = json.dumps(dict(self.ratings, safe=value))
            row = self.predict()
            self.assertIsNone(row['scores'])
            self.assertEqual(row['status'], 'invalid')
        self.body['choices'][0]['message']['content'] = '{"safe":6,' + json.dumps(self.ratings)[1:]
        self.assertEqual(self.predict()['status'], 'invalid')
        self.body['choices'][0]['message']['content'] = json.dumps(self.ratings)
        self.body['choices'][0]['finish_reason'] = 'length'
        self.assertIsNone(self.predict()['scores'])
        self.client.post.side_effect = job.requests.Timeout('PRIVATE')
        self.assertEqual(self.predict()['status'], 'inference_error')

    def test_checkpoint_retries_missing_only_and_blocks_wrong_identity(self):
        output = self.work/'snapshot.json'
        header = dict(protocol='fixture', size='2b')
        rows = {0: self.predict(), 8: job.missing(8, self.items[8], 'invalid')}
        job.save(output, header, rows)
        self.assertEqual(list(self.work.iterdir()), [output])
        self.assertFalse(json.loads(output.read_bytes())['complete'])
        self.assertEqual(job.resume(output, header, self.items), {0: rows[0]})
        with self.assertRaises(ValueError):
            job.resume(output, dict(header, size='8b'), self.items)
        rows[0]['extra'] = 'PRIVATE'
        job.save(output, header, rows)
        with self.assertRaises(ValueError):
            job.resume(output, header, self.items)

    def test_transient_download_retries_and_nontransient_provider_refusal(self):
        with patch.object(job.resources, 'download', side_effect=[job.requests.Timeout(), None]) as fetch, \
                patch.object(job, 'sleep'), patch.object(job, 'image_bytes', return_value=(b'img', 'image/jpeg')):
            self.assertTrue(job.fetch_photo(self.client, self.items[0], self.work, 100))
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(fetch.call_args.kwargs['hosts'], job.HOSTS)
        with patch.object(job.resources, 'download', side_effect=RuntimeError('HTTP 403.')) as fetch:
            self.assertFalse(job.fetch_photo(self.client, self.items[0], self.work, 100))
            fetch.assert_called_once()

    def mock_runner(self):
        self.enterContext(patch.object(job.platform, 'system', return_value='Linux'))
        self.enterContext(patch.object(job.platform, 'machine', return_value='x86_64'))
        self.enterContext(patch.object(job, 'OUTPUT_DIR', self.work))
        self.enterContext(patch.object(job.resources, 'require_space'))
        self.download = self.enterContext(patch.object(job.resources, 'download'))
        self.enterContext(patch.object(job.resources, 'unpack', return_value=self.work/'server'))
        self.enterContext(patch.object(job.resources, 'verify_protocol', return_value={
            'server_sha256':'a'*64, 'server_version':'fixture', 'weight_digests':['b'*64,'c'*64]}))
        self.serve = self.enterContext(patch.object(job.probe, 'serve',
            return_value=nullcontext((self.client, 'http://127.0.0.1:18325'))))

    def test_three_consecutive_failures_stop_before_model_download(self):
        self.mock_runner()
        with patch.object(job, 'fetch_photo', return_value=False), self.assertRaisesRegex(RuntimeError, 'Three'):
            job.run('8b', 0)
        snapshot = json.loads((self.work/'mumbai-0-8b.json').read_bytes())
        self.assertFalse(snapshot['complete'])
        self.assertEqual([row['index'] for row in snapshot['results']], [0, 8, 16])
        self.download.assert_called_once()
        self.serve.assert_not_called()

    def test_full_shard_partial_recovery_and_complete_noop(self):
        self.mock_runner()
        rows = json.loads(self.manifest)
        for row in rows:
            row['sha256'] = job.sha(row['id'].encode())
        source = self.work/'testing.json'
        source.write_text(json.dumps(rows))
        self.enterContext(patch.object(job, 'MANIFEST', source))

        def download(client, item, directory, deadline):
            (directory/item.filename).write_bytes(Path(item.filename).stem.encode())
            return True

        self.client.post.side_effect = [job.requests.Timeout()] + [self.client.post.return_value]*25
        with patch.object(job, 'fetch_photo', side_effect=download):
            path = job.run('2b', 4)
            data = json.loads(path.read_bytes())
            self.assertEqual(len(data['results']), 25)
            self.assertEqual(data['results'][0]['status'], 'inference_error')
            self.assertTrue(data['complete'])
            self.assertEqual(job.run('2b', 4), path)
            self.assertEqual(job.run('2b', 4), path)
        data = json.loads(path.read_bytes())
        self.assertTrue(all(r['status'] == 'ok' for r in data['results']))
        self.assertEqual(self.client.post.call_count, 26)
        self.assertEqual(self.serve.call_count, 2)
        self.assertNotIn('PRIVATE', str(data))
        self.assertEqual(set(self.work.iterdir()), {path, source})
