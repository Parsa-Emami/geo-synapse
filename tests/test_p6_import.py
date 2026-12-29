# SPDX-License-Identifier: MIT
"""Temporary browser-export fixtures for the offline human review importer."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from scripts import p6_data as data, p6_import as importer, p6_masks as masks


class ImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = data.local_groups()

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.dst = self.folder / "converted"

    def draw(self, split="train", **changes):
        row = self.groups[split][0]
        width = row["width"]
        doc = dict(schema=importer.SCHEMA, id=row["id"], imageSha256=row["sha256"],
                   width=width, height=row["height"], humanReviewed=True,
                   reviewedBy="fixture", reviewedOn="2025-01-01", maskLicense="fixture",
                   runs=[[0, 0, 1, 1], [0, 1, 1, 0], [0, width-2, 2, 0]] +
                        [[line, 0, width, line//10] for line in range(1, 20)])
        doc.update(changes)
        file = self.folder / f"export {split} (۱).json"
        file.write_text(json.dumps(doc))
        return file

    def test_import_all_splits_and_unknowns(self):
        drawings = [self.draw(split) for split in data.SPLITS]
        manifest = importer.convert(self.dst, drawings)
        groups, sha = masks.reviewed(manifest)
        for split, samples in groups.items():
            (code, _, target), = samples
            self.assertEqual(code, self.groups[split][0]["id"])
            self.assertEqual(set(np.unique(target)), {0, 1, 255})
            with Image.open(self.dst / f"{code}.png") as mask:
                self.assertEqual(mask.mode, "L")
                self.assertEqual(list(np.asarray(mask)[0, :3]), [1, 0, 255])
                self.assertEqual(mask.getpixel((mask.width-1, 0)), 0)
                self.assertEqual(mask.getpixel((1, 21)), 255)
        with self.assertRaises(FileExistsError):
            importer.convert(self.dst, drawings)
        reordered = importer.convert(self.folder / "reverse", drawings[::-1])
        self.assertEqual(masks.reviewed(reordered)[1], sha)

    def test_partial_import_and_no_silent_overwrite(self):
        file = self.draw("test")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            importer.convert(self.dst, [file, file])
        self.assertFalse(self.dst.exists())
        manifest = importer.convert(self.dst, [file])
        masks.reviewed(manifest, require=("test",))
        with self.assertRaisesRegex(ValueError, "train partition"):
            masks.reviewed(manifest)

    def test_reject_altered_sources_metadata_and_incomplete_batches(self):
        good = self.draw("test")
        for change in [dict(imageSha256="0"*64), dict(width=1), dict(height=3.5), dict(id=False),
                       dict(reviewedOn="20250101"), dict(reviewedBy=" "), dict(humanReviewed=1),
                       dict(maskLicense=""), dict(schema="other"), dict(splitOverride="train")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                importer.convert(self.dst, [good, self.draw(**change)])
            self.assertFalse(self.dst.exists())
        file = self.draw()
        file.write_text('{"id":5, "id":9}')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            importer.convert(self.dst, [file])

    def test_bounds_order_type_and_nonoverlap(self):
        invalid = [[], [[1, 2, 1]], [[-1, 0, 1, 1]], [[3, 0, 1, 0]], [[0, 0, 0, 1]], [[0, 2, 2, 0]],
                   [[0, 0, 1, 255]], [[0, 0, 1, True]], [[0, 1.0, 1, 0]], [[0, 2, -1, 1]],
                   [[0, 0, 1, 0], [0, 0, 1, 0]], [[0, 0, 2, 0], [0, 1, 2, 1]],
                   [[1, 1, 1, 1], [0, 2, 1, 0]], [[1, 1, 1, 1], [1, 0, 1, 0]]]
        for runs in invalid:
            with self.subTest(runs=runs), self.assertRaises(ValueError):
                importer.rasterize(runs, 3, 3)
