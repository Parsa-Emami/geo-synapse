# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from scripts import tehran_fracture as crack
from scripts.tehran_transfer import SUT_SHA

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'docs/open-data'
MODEL = ROOT/'web/public/models/fracture.onnx'


class TestCrack(unittest.TestCase):
    def test_split_and_tile_order(self):
        self.assertEqual([sum(crack.part(i) == s for i in range(156))
                          for s in ['train', 'validation', 'test']], [101, 19, 36])
        with self.assertRaises(ValueError):
            crack.part(156)
        full = np.arange(512**2).reshape(512, 512)
        tiles = crack.tiles(full)
        self.assertEqual(tiles[:, 0, 0, 0].tolist(), [0, 256, 512*256, 512*256+256])
        self.assertEqual(np.unique(tiles).size, full.size)

    def test_grid(self):
        y = np.array([1, 1, 0, 1, 0, 0])
        p = np.array([.1, .5, .4, .8, .8, .3])
        self.assertEqual(crack.counts(p, y, [.1, .5, .9]).tolist(), [[3,3,0], [2,1,1], [0,0,3]])
        with self.assertRaises(ValueError):
            crack.counts(p*np.nan, y, [.5])

    def test_holdouts(self):
        local = json.loads((DATA/'fracture.json').read_bytes())
        transfer = json.loads((DATA/'fracture-transfer.json').read_bytes())
        self.assertEqual(crack.sha(MODEL), local['sha256'])
        self.assertEqual(local['archive'], crack.NJ_SHA)
        self.assertEqual(transfer['archive'], SUT_SHA)
        self.assertEqual(transfer['sha256'], local['sha256'])
        self.assertEqual(transfer['threshold'], local['threshold'])
        best = max(local['validation_history'], key=lambda r: r['f1'])
        self.assertEqual((best['epoch'], best['threshold']), (local['selected_epoch'], local['threshold']))
        for name, frames in [('train',101), ('validation',19), ('test',36), ('transfer',130)]:
            row = transfer if name == 'transfer' else local['splits'][name]
            self.assertEqual(row['frames'], frames)
            self.assertEqual(row['tp']+row['fn'], row['positive_pixels'])
            for k, value in crack.metrics([row['tp'], row['fp'], row['fn']]).items():
                self.assertEqual(row[k], value)

    def test_actual_cpu_inference(self):
        x = np.zeros((2,1,256,256), dtype=np.float32)
        x[1,0,:,:] = .55
        x[1,0,:,120:123] = .06
        import onnxruntime as ort
        with patch.object(ort, 'disable_telemetry_events', wraps=ort.disable_telemetry_events) as disable:
            y = crack.runner(MODEL)(x)
            disable.assert_called_once_with()
        self.assertEqual(y.shape, x.shape)
        self.assertTrue(((y>=0) & (y<=1)).all())
        self.assertFalse(np.array_equal(y[0], y[1]))
