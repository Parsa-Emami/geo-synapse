# SPDX-License-Identifier: MIT
"""Local declared mask loader. Temporary synthetic label patterns only exercise the format."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from scripts import p6_data as data, p6_masks as masks
from scripts.route_evidence import digest


class ReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = data.local_groups()

    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.file = Path(self.work.name) / "review.json"
        self.doc = masks.template()
        self.assertEqual(len(self.doc["rows"]), 59)
        self.assertTrue(all(not r["humanReviewed"] for r in self.doc["rows"]))
        self.doc["rows"] = [next(r for r in self.doc["rows"] if r["split"] == k) for k in data.SPLITS]
        for row in self.doc["rows"]:
            row.update(reviewedBy="fixture", reviewedOn="2025-01-01", maskLicense="fixture", humanReviewed=True)
            sample = self.groups[row["split"]][0]
            target = np.zeros((sample["height"], sample["width"]), dtype=np.uint8)
            target[:sample["height"]//4] = 255
            target[sample["height"]//2:] = 1
            self.save(row, target)

    def save(self, row, target):
        encoded = BytesIO()
        Image.fromarray(target).save(encoded, "PNG")
        row["maskSha256"] = digest(encoded.getvalue())
        (self.file.parent / f"{row['id']}.png").write_bytes(encoded.getvalue())

    def load(self, **kwargs):
        self.file.write_text(json.dumps(self.doc))
        return masks.reviewed(self.file, **kwargs)

    def test_aligned_nearest_target_and_fixed_splits(self):
        groups, sha = self.load()
        self.assertEqual(sha, digest(self.file.read_bytes()))
        for split, samples in groups.items():
            (code, rgb, labels), = samples
            self.assertEqual(code, self.groups[split][0]["id"])
            self.assertEqual(rgb.shape, (3, data.EDGE, data.EDGE))
            self.assertEqual(labels.shape, (data.EDGE, data.EDGE))
            self.assertEqual(set(np.unique(labels)), {0, 1, 255})
        self.doc["rows"] = self.doc["rows"][-1:]
        with self.assertRaisesRegex(ValueError, "train partition"):
            self.load()
        self.load(require=("test",))

    def test_no_automatic_acceptance_or_stale_review(self):
        item = self.doc["rows"][0]
        for k, bad in [("humanReviewed", False), ("humanReviewed", 1), ("maskLicense", ""),
                       ("reviewedBy", " "), ("reviewedOn", "9999-01-01"), ("split", "test"),
                       ("maskSha256", "0"*64), ("imageSha256", "0"*64), ("id", "../1")]:
            old, item[k] = item[k], bad
            with self.subTest(k=k, bad=bad), self.assertRaises(ValueError):
                self.load()
            item[k] = old
        self.doc["rows"].append(item)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.load()

    def test_invalid_pixel_values_single_class_or_orientation(self):
        item = self.doc["rows"][0]
        r = self.groups["train"][0]
        blank = np.zeros((r["height"], r["width"]), np.uint8)
        for bad in [blank, blank+2, blank+255, blank[1:], np.repeat(blank[..., None], 3, axis=2)]:
            self.save(item, bad)
            with self.assertRaises(ValueError):
                self.load()
