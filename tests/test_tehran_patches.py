# SPDX-License-Identifier: MIT
"""Verify public inspector inputs without downloading the full dataset or any weights."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from scripts import tehran_patches as export
from scripts.tehran_cases import CASES, ROOT, digest


class TehranPatches(unittest.TestCase):
    def test_exact_metadata_free_pngs_are_frozen_model_inputs(self):
        folder = ROOT / export.IMAGES
        cases = json.loads(CASES.read_bytes())['crack']
        self.assertEqual({p.name for p in folder.iterdir()}, {f'c{i}.png' for i in range(70)})
        hashes = {}
        for row in cases:
            png = (folder / (row['id'] + '.png')).read_bytes()
            hashes[row['id']] = digest(png)
            with Image.open(BytesIO(png), formats=['PNG']) as image:
                self.assertEqual(image.size, (160, 160))
                self.assertEqual(image.mode, 'RGB')
                self.assertFalse(image.info)
                self.assertEqual(digest(image.tobytes()), row['pixels'])
        self.assertEqual(len(set(hashes.values())), 70)
        self.assertTrue(export.REPORT.exists())
        for path in export.REPORT.parent.glob('*-crack.json'):
            report = json.loads(path.read_bytes())
            self.assertEqual(report['manifest'], digest(CASES.read_bytes()))
            self.assertEqual({r['id']: r['sha256'] for r in report['rows']}, hashes, path.name)

    def test_reference_masks_match_every_trial_and_keep_spatial_alignment(self):
        payload = (ROOT / export.OVERLAYS).read_bytes()
        # Protect geometry as well as pixel totals, without needing the source ZIP.
        self.assertEqual(digest(payload), '9b1dadbfeb235d344df6e64e781c2acacfbffe96852982c94c69ba43e141f3e7')
        overlays = json.loads(payload)
        for row in json.loads(CASES.read_bytes())['crack']:
            bars = overlays.pop(row['id'])
            self.assertEqual(bool(bars), bool(row['label']))
            self.assertEqual(sum(bars[2::3]), row['annotated'])
            last = (-1, 0)
            for y, x, size in zip(bars[::3], bars[1::3], bars[2::3], strict=True):
                self.assertTrue(0 <= y < 160 and 0 <= x < x+size <= 160)
                self.assertGreater((y, x), last)
                last = (y, x+size)
        self.assertFalse(overlays)

    def test_crop_uses_xy_and_runs_use_yx_with_both_boundaries(self):
        mask = np.zeros((202, 172), np.uint8)
        mask[42, 11:111] = 1
        mask[201, 171] = 1
        row = dict(xy=[12, 42], annotated=100, label=1)
        self.assertEqual(export.reference(row, mask), [0, 0, 99, 159, 159, 1])
        for invalid in [dict(xy=[13, 42]), dict(xy=[-1, 0]), dict(annotated=0), dict(label=0)]:
            with self.assertRaises(ValueError):
                export.reference({**row, **invalid}, mask)

    def test_wrong_archive_cannot_write_files(self):
        with TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'unrecognized.zip'
            archive.write_bytes(b'unrecognized')
            with self.assertRaisesRegex(ValueError, 'Unexpected archive'):
                export.export(archive, Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [archive])

    def test_check_mode_and_conflicts_do_not_leave_partial_exports(self):
        trial = export.IMAGES / 'c0.png'
        files = {trial: b'png', export.OVERLAYS: b'{}'}
        with TemporaryDirectory() as tmp, patch.object(export, 'build', return_value=files):
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'Missing output'):
                export.export(None, root, check=True)
            self.assertFalse((root / trial).exists())
            dest = root / export.OVERLAYS
            dest.parent.mkdir(parents=True)
            dest.write_bytes(b'other')
            with self.assertRaisesRegex(ValueError, 'Existing output differs'):
                export.export(None, root)
            self.assertEqual(dest.read_bytes(), b'other')
            self.assertFalse((root / trial).exists())
