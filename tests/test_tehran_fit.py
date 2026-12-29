# SPDX-License-Identifier: MIT
"""Offline regression tests for the two Tehran point experiments."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from scripts import tehran_fit as fit


class TehranFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = json.loads(fit.FIT.read_bytes())
        cls.second = json.loads((fit.DATA / "tehran-extra-fit.json").read_bytes())

    def test_frozen_cohorts_and_roles(self):
        initial = fit.cohort()
        extra = fit.extra_cohort(initial)
        self.assertEqual((len(initial), len(extra)), (34, 29))
        for row in initial + extra:
            self.assertEqual(fit.preview(row).size, (row["width"], row["height"]))
        self.assertFalse(self.first["verified"] or self.second["verified"])
        self.assertEqual(self.first["annotationSha256"], fit.digest(fit.POINTS.read_bytes()))
        self.assertEqual(self.second["annotationSha256"], fit.digest(fit.EXTRA_POINTS.read_bytes()))
        self.assertEqual(self.second["originalFitSha256"], fit.digest(fit.FIT.read_bytes()))
        for key in ("visual", "fusion"):
            self.assertEqual(self.first["models"][key], self.second["models"][key])
        for report in (self.first, self.second):
            self.assertEqual(report["modelSha256"], fit.pp_mobileseg_spec()["sha256"])
        roles = self.second["groupIds"]
        self.assertEqual(set(roles["train"]), {r["id"] for r in initial if r["split"] == "train"} | set(fit.STREETS))
        self.assertEqual(set(roles["tune"]), {r["id"] for r in initial if r["split"] == "tune"})
        self.assertEqual(set(roles["extra"]), {r["id"] for r in extra})

    def test_confusion_counts_reconcile_with_labels(self):
        for report, source, variant in [(self.first, fit.POINTS, "fusion"), (self.second, fit.EXTRA_POINTS, "robust")]:
            labels = {p["id"]: p for p in json.loads(source.read_bytes())["photos"]}
            self.assertEqual({p["id"] for p in report["photos"]}, labels.keys())
            for row in report["photos"]:
                ref = labels[row["id"]]
                self.assertEqual(row["split"], ref["split"])
                self.assertEqual(row["points"], sum(map(len, ref["tags"].values())))
                self.assertEqual(row["positives"], len(ref["tags"].get("walk", [])))
                errors = row[variant + "Errors"]
                self.assertEqual(len(errors), row[variant]["fp"] + row[variant]["fn"])
                for x, y, tag in errors:
                    self.assertIn([x, y], ref["tags"][tag])
            for group in {p["split"] for p in report["photos"]}:
                photos = [p for p in report["photos"] if p["split"] == group]
                total = report["splits"][group]
                self.assertEqual(len(photos), total["images"])
                for kind in ["baseline", *report["models"]]:
                    for field in ("tp", "tn", "fp", "fn"):
                        self.assertEqual(sum(p[kind][field] for p in photos), total[kind][field])
                    m = total[kind]
                    self.assertEqual(m["tp"] + m["fn"], total["positives"])
                    self.assertEqual(m["tn"] + m["fp"], total["points"] - total["positives"])
                    self.assertEqual(m["f1"], round(2 * m["tp"] / (2 * m["tp"] + m["fp"] + m["fn"]), 6))

    def test_leakage_mutations_and_invalid_points_rejected(self):
        rows = fit.cohort()
        metro = {p["id"]: p for p in json.loads((fit.DATA / "metro-photos.json").read_bytes())["photos"]}
        for mutation in ({"split": "test"}, {"tags": {"walk": [[0, 1]], "person": [[0, 1]]}},
                         {"tags": {"other": [[-1, 5]]}}, {"sha256": rows[-1]["sha256"]}):
            with self.assertRaises(ValueError):
                fit.validate([dict(rows[0], **mutation), *rows[1:]], metro)
        with self.assertRaisesRegex(ValueError, "wet-weather"):
            fit.validate([*rows[:-1], dict(rows[-1], split="train")], metro)
        with self.assertRaisesRegex(ValueError, "Station"):
            changed = copy.deepcopy(metro)
            changed[107722058]["station"] = metro[193098094]["station"]
            fit.validate(rows, changed)

    def test_test_only_changes_cannot_change_weights_or_thresholds(self):
        rows = [{"id": i, "split": split} for i, split in enumerate(fit.LINE_GROUPS)]
        x = np.zeros((4, len(fit.VISUAL + fit.CONTEXT)), dtype=np.float32)
        x[:, 0] = [0, 1, 0, 1]
        x[:, len(fit.VISUAL)] = [0, 1, 0, 1]
        y = np.array([False, True, False, True])

        def sample(row, _):
            return dict(id=row["id"], x=x, y=~y if row.get("reverse") else y,
                        coords=[(i, 0, "walk" if v else "other") for i, v in enumerate(y)])

        with patch.object(fit, "sample", sample):
            before = fit.experiment(rows, None)
            rows[-1]["reverse"] = True
            after = fit.experiment(rows, None)
        self.assertEqual(before["models"], after["models"])
        self.assertNotEqual(before["splits"]["test"], after["splits"]["test"])

    def test_dense_and_sparse_scores_and_semantic_veto(self):
        image = Image.new("RGB", (128, 112), (130, 140, 150))
        labels = np.full((112, 128), 11, np.uint8)
        labels[:, :48] = 12
        model = self.second["models"]["robust"]
        x = fit.features(image, labels)
        mask = fit.eligible(image, labels, model)
        self.assertFalse(mask[:, :48].any())
        coords = np.s_[::11, ::17]
        np.testing.assert_array_equal(mask[coords], fit.scores(x[coords], model) >= model["threshold"])
        with self.assertRaisesRegex(ValueError, "Misaligned"):
            fit.features(image, labels[:-1])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            fit.scores(x, dict(model, features=[]))
        with self.assertRaisesRegex(ValueError, "coefficients"):
            fit.scores(x, dict(model, weights=[float("nan")]))
        with self.assertRaisesRegex(ValueError, "threshold"):
            fit.eligible(image, labels, dict(model, threshold=0))
        blank, result = fit.predict(image, np.zeros_like(labels), self.second, "robust")
        self.assertFalse(blank.any())
        self.assertEqual(result["reason"], "insufficient-sidewalk")
        self.assertIsNone(result["crackPixels"])

    def test_overlay_is_transparent_except_for_retained_interior_runs(self):
        mask = np.zeros((40, 60), bool)
        mask[20:30, 10:50] = True
        layer = np.asarray(fit.overlay_layer(mask, [21, 17, 3, 25, 10, 40]))
        self.assertEqual(layer.shape, (40, 60, 4))
        self.assertEqual(np.count_nonzero(layer[:, :, 3]), 43)
        self.assertFalse(layer[~mask].any())
        self.assertFalse(np.asarray(fit.overlay_layer(mask, [])).any())
        for malformed in ([10, 12, 4], [21, 40, 11], [22, -1, 6], [22, 15, 0]):
            with self.assertRaisesRegex(ValueError, "outside"):
                fit.overlay_layer(mask, malformed)

    def test_empty_metrics_and_untrusted_model(self):
        z = np.zeros(5, dtype=bool)
        m = fit.metrics(z, z)
        self.assertIsNone(m["precision"])
        self.assertIsNone(m["recall"])
        self.assertIsNone(m["f1"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.onnx"
            path.write_bytes(b"not a segmentation model")
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                fit.load_segmenter(path)
