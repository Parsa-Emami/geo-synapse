# SPDX-License-Identifier: MIT
"""Offline checks for the COCO streetscape selection, masks, and released counts."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock

import numpy as np
from PIL import Image

from scripts import coco_green as bench


class CocoGreenTest(unittest.TestCase):
    def test_select_requires_open_license_and_all_three_contexts(self):
        images, annotations = [], []
        for index, (lic, road, pavement, house, building, trees) in enumerate([
                (4, 1, 1, 1, 0, 0), (4, 2, 2, 0, 1, 34), (2, 1, 1, 1, 1, 1),
                (4, 0, 1, 2, 2, 20), (4, 1, 0, 2, 1, 3), (4, 1, 1, 0, 0, 4)]):
            images.append(dict(id=index, license=lic, width=10, height=10))
            areas = {149: road, 191: pavement, 128: house, 197: building, 184: trees}
            segments = [dict(category_id=k, area=v) for k, v in areas.items()]
            annotations.append(dict(image_id=index, segments_info=segments))
        selected = bench.select(dict(images=images, annotations=annotations[::-1]))
        self.assertEqual(list(selected), [0, 1])

    def test_reference_rgb_areas_crowd_void(self):
        frame = Image.new('RGB', (5, 1))
        frame.putdata([(1, 2, 3), (4, 0, 0), (0, 0, 0), (1, 2, 3), (0, 1, 0)])
        buffer = BytesIO()
        frame.save(buffer, format='PNG')
        segments = [dict(id=197121, category_id=184, area=2, iscrowd=0),
                    dict(id=4, category_id=149, area=1, iscrowd=0),
                    dict(id=256, category_id=64, area=1, iscrowd=1)]
        mask = bench.reference(buffer.getvalue(), frame.size, segments)
        self.assertEqual(mask.tolist(), [[1, 0, 255, 1, 255]])
        with self.assertRaises(ValueError):
            bench.reference(buffer.getvalue(), (1, 5), segments)
        segments[0]['area'] = 3
        with self.assertRaises(ValueError):
            bench.reference(buffer.getvalue(), frame.size, segments)

    def test_metrics_and_undefined_ratios(self):
        truth = np.array([1, 0, 255, 1, 255, 0])
        scored = bench.metrics(truth, np.array([4, 72, 66, 3, 4, 0]))
        self.assertEqual([scored[k] for k in bench.COUNTS], [1, 1, 1, 1, 2])
        self.assertEqual(scored['iou'], 1/3)
        self.assertEqual(scored['dice'], 0.5)
        self.assertEqual(scored['gvi_error_pp'], 0)
        empty = bench.metrics(np.zeros(4), np.zeros(4))
        self.assertIsNone(empty['iou'])
        self.assertIsNone(empty['recall'])
        equal = bench.summary([scored, empty])['equal_images']
        self.assertEqual(equal['images_with_nonempty_union'], 1)
        self.assertEqual(equal['images_with_valid_pixels'], 2)
        self.assertEqual(equal['mean_iou'], 1/3)
        with self.assertRaises(ValueError):
            bench.metrics(truth, np.zeros(4))

    def test_only_bounded_integrity_checked_files_cached(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        client = MagicMock()
        response = client.get.return_value.__enter__.return_value
        response.headers = {'Content-Length': '3', 'Content-Range': f'bytes 10-12/{bench.ARCHIVE_BYTES}'}
        response.raw.read.return_value = b'abc'
        expected = sha256(b'abc').hexdigest()
        response.status_code = 200
        with self.assertRaises(ValueError):
            bench._file(directory, client, 'test', 3, expected, offset=10)
        response.raw.read.assert_not_called()
        response.status_code = 206
        with self.assertRaises(ValueError):
            bench._file(directory, client, 'test', 3, 'f'*64, offset=10)
        self.assertFalse((directory / 'test').exists())
        self.assertEqual(bench._file(directory, client, 'test', 3, expected, offset=10), b'abc')
        self.assertIs(client.get.call_args.kwargs['allow_redirects'], False)
        self.assertEqual(client.get.call_args.kwargs['headers']['Range'], 'bytes=10-12')
        self.assertEqual(bench._file(directory, None, 'test', 3, expected), b'abc')
        (directory / 'test').write_bytes(b'abcd')
        with self.assertRaises(ValueError):
            bench._file(directory, None, 'test', 3, expected)

    def test_public_measurements_recompute_without_network_or_weights(self):
        items = bench.manifest()
        report = json.loads((bench.DATA / 'coco-green.json').read_bytes())
        self.assertEqual(report['manifest_sha256'], bench.MANIFEST_SHA)
        self.assertEqual(len(items), 37)
        for field in ('id', 'sha256', 'mask_sha256'):
            self.assertEqual(len({i[field] for i in items}), 37)
        self.assertEqual(report['model_sha256'], bench.pp_mobileseg_spec()['sha256'])
        self.assertEqual(report['vegetation_ids'], sorted(bench.GREEN))
        self.assertEqual(report['reference_ids'], sorted(bench.REFERENCE))
        rows = report['images']
        self.assertEqual([i['id'] for i in items], [r['id'] for r in rows])
        for row in rows:
            self.assertRegex(row['prediction_sha256'], r'^[0-9a-f]{64}$')
            counts = [row[k] for k in bench.COUNTS]
            self.assertTrue(all(type(v) is int and v >= 0 for v in counts))
            self.assertEqual({k: v for k, v in row.items() if k not in ('id', 'prediction_sha256')},
                             bench._metrics(*counts))
        for key, value in bench.summary(rows).items():
            self.assertEqual(value, report[key])
        self.assertEqual(report['equal_images']['images_with_nonempty_union'], 30)
        self.assertEqual(report['pooled_pixels']['valid_pixels'], 9_397_676)
