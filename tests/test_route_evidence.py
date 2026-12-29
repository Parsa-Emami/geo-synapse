# SPDX-License-Identifier: MIT
"""Geometry, abstention and release checks without an ONNX model download."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from scripts.route_evidence import (
    DATA, EXTRA, METRO, PREVIEWS, ROOT, SIDEWALK, STREETS, analyze, digest, encode_rows, interior, screen, selected,
)


class RouteEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (200, 200))
        self.labels = np.full((200, 200), SIDEWALK, dtype=np.uint8)

    def test_percent_uses_entire_frame_but_crack_scan_is_interior_only(self):
        self.labels[:20, :] = 6
        self.labels[150:160, 40:50] = 12
        region = interior(self.labels)
        self.assertFalse(region[:100].any())
        self.assertFalse(region[:, :15].any())
        self.assertFalse(region[135:175, 25:65].any())
        markers = np.zeros_like(self.labels)
        markers[50, :] = 1
        markers[150, 38:55] = 1
        markers[150, 100:120] = 1
        markers[175, 100:110] = 1
        runs = []
        result = screen(self.image, self.labels, lambda _: (markers, None), runs=runs)
        self.assertEqual(runs, [150, 100, 20])
        self.assertEqual(result["sidewalkPercent"], 89.75)
        self.assertEqual(result["crackPixels"], 20)
        self.assertIsNone(result["reason"])

    def test_runs_preserve_edges_holes_and_rows(self):
        mask = np.array([[0, 1, 1, 0, 1], [1, 1, 1, 1, 1], [0, 0, 0, 0, 0]], dtype=bool)
        self.assertEqual(encode_rows(mask), [0, 1, 2, 0, 4, 1, 1, 0, 5])
        self.assertEqual(encode_rows(~mask[-1:]), [0, 0, 5])
        self.assertEqual(encode_rows(mask[-1:]), [])

    def test_empty_response_is_distinct_from_abstention(self):
        empty = screen(self.image, self.labels, lambda _: (np.zeros_like(self.labels), None))
        self.assertEqual(empty["crackPixels"], 0)
        self.assertIsNone(empty["reason"])
        for mask, reason in [(None, "soft"), (np.ones_like(self.labels), None)]:
            result = screen(self.image, self.labels, lambda _: (mask, reason))
            self.assertIsNone(result["crackPixels"])
            self.assertEqual(result["reason"], reason or "ambiguous-texture")
        self.labels[100:, :] = 6
        insufficient = screen(self.image, self.labels, lambda _: self.fail("No useful region"))
        self.assertEqual(insufficient["sidewalkPercent"], 50)
        self.assertEqual(insufficient["reason"], "insufficient-sidewalk")
        self.assertIsNone(insufficient["crackPixels"])

    def test_shape_and_model_mismatch_fail_closed(self):
        with self.assertRaises(ValueError):
            screen(self.image, self.labels[:, :-1])
        with self.assertRaises(ValueError):
            screen(self.image, self.labels, lambda _: (self.labels[:-1, :], None))
        with TemporaryDirectory() as tmp:
            model = Path(tmp) / "unverified.onnx"
            model.write_bytes(b"synthetic")
            with self.assertRaisesRegex(ValueError, "Unrecognized segmentation"):
                analyze(model)

    def test_release_links_exact_previews_and_reviewed_outdoor_ids(self):
        report = json.loads((DATA / "route-results.json").read_bytes())
        self.assertFalse(report["verified"])
        self.assertEqual(report["crackModelSha256"], digest((ROOT / "web/src/crack-model.json").read_bytes()))
        self.assertEqual([row["id"] for row in report["photos"]], list(STREETS + METRO + EXTRA))
        self.assertEqual(len(set(STREETS + METRO + EXTRA)), 31)
        for row, (code, source) in zip(report["photos"], selected(), strict=True):
            self.assertEqual(row["source"], source)
            self.assertEqual(row["id"], code)
            with Image.open(PREVIEWS / f"{code}.webp") as image:
                self.assertEqual(image.size, (row["width"], row["height"]))
            self.assertEqual(row["previewSha256"], digest((PREVIEWS / f"{code}.webp").read_bytes()))
            self.assertEqual(row["sidewalkPercent"],
                             round(100 * row["sidewalkPixels"] / (row["width"] * row["height"]), 3))
            self.assertLessEqual(row["innerPixels"], row["sidewalkPixels"])
            self.assertEqual(row["crackPixels"] is None, row["reason"] is not None)
            if row["crackPixels"] is not None:
                self.assertTrue(0 <= row["crackPixels"] <= row["innerPixels"] / 4)

    def test_extra_release_keeps_insufficient_and_zero_separate(self):
        report = json.loads((DATA / "route-results.json").read_bytes())
        extra = {row["id"]: row for row in report["photos"] if row["source"] == "metro-extra"}
        self.assertEqual(set(extra), set(EXTRA))
        self.assertEqual(sum(bool(row["crackPixels"]) for row in extra.values()), 13)
        self.assertEqual(extra[80562170]["reason"], "insufficient-sidewalk")
        self.assertIsNone(extra[80562170]["crackPixels"])
        self.assertEqual(extra[80562170]["innerPixels"], 0)
        self.assertIsNone(extra[166208972]["reason"])
        self.assertEqual(extra[166208972]["crackPixels"], 0)
        self.assertGreaterEqual(extra[166208972]["innerPixels"], 2048)

    def test_original_release_measurements_and_rle_are_unchanged(self):
        # Pin the initial 16, independent of JSON formatting or added entrances.
        rows = json.loads((DATA / "route-results.json").read_bytes())["photos"][:16]
        runs = json.loads((DATA / "route-runs.json").read_bytes())
        original = {str(code): runs[str(code)] for code in STREETS + METRO}
        blob = json.dumps([rows, original], sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(digest(blob), "5c09f8e9971ee89e19601819d73a0837d33df1dcf1682b4d375e60711557ebd1")
