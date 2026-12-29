# SPDX-License-Identifier: MIT
"""Offline regression checks for the source split and ground truth decoder."""
import base64
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
import zlib

import numpy as np
from PIL import Image

from scripts.train_crack import ROOT, decode_pair, metrics, prepare, split_for


class CrackModelTest(unittest.TestCase):
    def test_holdout_is_by_source_and_date(self):
        for name in ("sidewalk_0266_a.jpg", "sidewalk_0266_b.jpg", "sidewalk_0333.jpg",
                     "20220820_131958.jpg", "20220820_134201_other.jpg"):
            self.assertEqual(split_for(name), "test")
        for name in ("basewall_0030_a.jpg", "20220825_194627.jpg"):
            self.assertEqual(split_for(name), "tune")
        self.assertEqual(split_for("20220821_200928.jpg"), "train")

    def test_decodes_bitmap_origin_and_rejects_misalignment(self):
        photo = BytesIO()
        Image.new("RGB", (96, 80)).save(photo, format="JPEG")
        tile = Image.new("P", (2, 3))
        tile.putpalette([0, 0, 0, 255, 255, 255])
        tile.putpixel((1, 2), 1)
        png = BytesIO()
        tile.save(png, format="PNG", transparency=0)
        bitmap = dict(data=base64.b64encode(zlib.compress(png.getvalue())).decode(), origin=[30, 20])
        target = dict(classTitle="cracks", geometryType="bitmap", bitmap=bitmap)
        with ZipFile(BytesIO(), "w") as source:
            for name, width in (("synthetic.jpg", 96), ("misaligned.jpg", 95)):
                source.writestr(ROOT + "img/" + name, photo.getvalue())
                source.writestr(ROOT + "ann/" + name + ".json", json.dumps(
                    dict(objects=[target], size=dict(width=width, height=80))))
            _, labels = decode_pair(source, "synthetic.jpg")
            self.assertEqual(np.flatnonzero(labels).tolist(), [22 * 96 + 31])
            with self.assertRaisesRegex(ValueError, "Misaligned"):
                decode_pair(source, "misaligned.jpg")

    def test_untrusted_archive_fails_before_unpacking(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "tampered.zip"
            path.write_bytes(b"unknown version")
            with self.assertRaisesRegex(ValueError, "Archive mismatch"):
                prepare(path, Path(temp), False)

    def test_micro_average_and_empty_predictions(self):
        result = metrics([dict(tp=0, fp=0, fn=5, abstained=1),
                          dict(tp=6, fp=2, fn=1, abstained=0)])
        self.assertEqual(result["precision"], 0.75)
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["f1"], 0.6)
        self.assertEqual(result["abstained"], 1)
        self.assertIsNone(metrics([dict(tp=0, fp=0, fn=1, abstained=1)])["precision"])
