# SPDX-License-Identifier: MIT
"""Offline tests of the fixed P6 evaluation, output safety, and point/pixel boundaries."""
from collections import Counter
from importlib.util import find_spec
from io import BytesIO
import json
import unittest

import numpy as np
from PIL import Image

from scripts import p6_data as data, p6_eval as check
from scripts.route_evidence import DATA, ROOT, digest

MODEL = ROOT / "web/public/models/tehran-sidewalk.onnx"


class PavementDataTest(unittest.TestCase):
    def test_disjoint_external_images_and_sources(self):
        manifest = json.loads(data.MANIFEST.read_bytes())
        rows = manifest["images"]
        for prop in ("sha256", "maskSha256", "source", "id"):
            self.assertEqual(len({r[prop] for r in rows}), 159)
        self.assertEqual(len(rows), 159)
        self.assertEqual(manifest["imageLicense"], "CC BY 2.0")
        self.assertEqual(manifest["annotationLicense"], "CC BY 4.0")
        for item in rows:
            self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(item["maskSha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(0 < item["bytes"] < 2**22)
        for split, pos, neg in [("train", 102, 21), ("tune", 13, 3), ("test", 17, 3)]:
            counts = Counter(row["stratum"] for row in rows if row["split"] == split)
            self.assertEqual(counts, {"pavement": pos, "road": neg})

    def test_no_dilation_or_duplicate_sparse_labels(self):
        subjects = data.local_groups()
        self.assertEqual({s: len(rows) for s, rows in subjects.items()}, dict(train=23, tune=7, test=29))
        for split, n in [("train", 375), ("tune", 98), ("test", 405)]:
            targets = [data.point_target(r) for r in subjects[split]]
            self.assertEqual(sum(np.count_nonzero(t != 255) for t in targets), n)
            for r, t in zip(subjects[split], targets, strict=True):
                self.assertEqual(np.count_nonzero(t == 1), len(r["tags"].get("walk", [])))
                self.assertTrue(set(np.unique(t)) <= {0, 1, 255})
        with self.assertRaises(ValueError):
            data.point_target(dict(width=500, height=300, tags={"walk": [[0, 0]], "road": [[1, 0]]}))

    def test_rgb_ids_ignore_void_and_crowds(self):
        pixels = np.array([[[0, 0, 0], [1, 2, 1], [0, 0, 1], [1, 0, 1]]], dtype=np.uint8)
        encoded = BytesIO()
        Image.fromarray(pixels).save(encoded, "PNG")
        segments = [dict(id=66049, area=1, iscrowd=0, category_id=191),
                    dict(id=65536, area=1, iscrowd=0, category_id=149),
                    dict(id=65537, area=1, iscrowd=1, category_id=191)]
        mask = data.reference(encoded.getvalue(), (4, 1), segments)
        self.assertEqual(np.asarray(mask).tolist(), [[255, 1, 0, 255]])
        with self.assertRaises(ValueError):
            data.reference(encoded.getvalue(), (4, 1), segments[:-1])
        with self.assertRaises(ValueError):
            data.reference(encoded.getvalue(), (1, 4), segments)

    def test_invalid_maps_and_heads_are_rejected(self):
        image = np.zeros((3, data.EDGE, data.EDGE), np.uint8)
        with self.assertRaises(ValueError):
            check.predict(None, image.astype(np.float32))
        for array in (np.zeros_like(image), np.full((1, 1, data.EDGE, data.EDGE), np.nan, np.float32),
                      np.full((1, 1, data.EDGE, data.EDGE), 1.1, np.float32)):
            class Session:
                def run(self, fetch, args):
                    return [array]

            with self.assertRaises(ValueError):
                check.predict(Session(), image)
        with self.assertRaisesRegex(ValueError, "hashes"):
            check.runtime(b"unknown", {"sha256": "f"*64})


class PavementModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((DATA / "p6-model.json").read_bytes())
        cls.training = json.loads((DATA / "p6-training.json").read_bytes())
        cls.breakdown = json.loads((DATA / "p6-images.json").read_bytes())

    def test_model_identity_and_tune_only_selection(self):
        report, train = self.report, self.training
        self.assertEqual(report["sha256"], digest(MODEL.read_bytes()))
        self.assertEqual(report["bytes"], MODEL.stat().st_size)
        self.assertLess(report["bytes"], 500 * 1024)
        self.assertEqual(report["sha256"], train["sha256"])
        self.assertEqual(report["cocoManifestSha256"], digest(data.MANIFEST.read_bytes()))
        self.assertEqual(report["trainPointsSha256"], digest(data.local.POINTS.read_bytes()))
        self.assertEqual(report["testPointsSha256"], digest(data.local.EXTRA_POINTS.read_bytes()))
        self.assertFalse(report["fieldVerified"])
        self.assertLessEqual(train["maxValidationDrift"], 1e-4)
        self.assertEqual(len(train["history"]), 30)
        adapted = [r for r in train["history"] if r["phase"] == "adapt"]
        self.assertEqual(len(adapted), 20)
        self.assertIn(train["selected"], adapted)
        self.assertEqual(report["threshold"], train["selected"]["threshold"])
        self.assertEqual(report["selectedEpoch"], train["selected"]["epoch"])
        self.assertEqual(max(r["criterion"] for r in adapted), train["selected"]["criterion"])
        for row in train["history"]:
            self.assertAlmostEqual((row["tuneTehran"]+row["tuneCOCO"])/2, row["criterion"], delta=1.1e-6)

    def test_per_image_counts_and_correspondence(self):
        groups = data.local_groups()
        coco = json.loads(data.MANIFEST.read_bytes())["images"]
        for split in data.SPLITS:
            for source in ("tehran", "coco"):
                rows = self.breakdown[split][source]
                records = groups[split] if source == "tehran" else [r for r in coco if r["split"] == split]
                self.assertEqual([r["id"] for r in rows], [r["id"] for r in records])
                summed = check.summary(*(sum(r[k] for r in rows) for k in ("tp", "fp", "fn", "tn")))
                self.assertEqual(self.report[source][split], dict(images=len(rows), **summed))
        prior = json.loads((DATA / "tehran-extra-fit.json").read_bytes())
        rows = self.breakdown["test"]["tehran"]
        self.assertEqual(check.paired_f1(rows, prior["photos"]), self.report["pairedTestF1"])
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            check.paired_f1(rows[::-1], prior["photos"])
        original = prior["splits"]["extra"]
        for field, count in original["baseline"].items():
            self.assertEqual(self.report["baseline"][field], count)

    @unittest.skipUnless(find_spec("onnx") and find_spec("onnxruntime"), "install requirements-segmentation.txt")
    def test_onnx_reruns_all_held_out_station_photos(self):
        session = check.runtime(MODEL.read_bytes(), self.training)
        threshold = self.report["threshold"]
        saved = self.breakdown["test"]["tehran"]
        tagged, marked, uncertain = Counter(), Counter(), Counter()
        for sample, expected in zip(data.local_groups()["test"], saved, strict=True):
            image, labels = data.resize(data.local.preview(sample)), data.point_target(sample)
            raster = check.predict(session, image)
            scores = raster[labels != 255]
            for tag, points in sample["tags"].items():
                for x, y in points:
                    line = int((y + .5)*data.EDGE / sample["height"])
                    col = int((x + .5)*data.EDGE / sample["width"])
                    value = raster[line, col]
                    tagged[tag] += 1
                    marked[tag] += int(value >= threshold)
                    uncertain[tag] += int(abs(value-threshold) < 1e-4)
            point = data.local.metrics(labels[labels != 255] == 1, scores >= threshold)
            # Different ORT kernels can round a probability across the threshold.
            boundary = int(np.count_nonzero(np.abs(scores-threshold) < 1e-4))
            for field in ("tp", "fp", "tn", "fn"):
                self.assertLessEqual(abs(point[field] - expected[field]), boundary)

        # Confirm the three principal false-positive sources disclosed in TEHRAN_P6.md.
        for tag, n, fp in [("road", 16, 16), ("structure", 137, 46), ("interior", 79, 54)]:
            self.assertEqual(tagged[tag], n)
            self.assertLessEqual(abs(marked[tag]-fp), uncertain[tag])
