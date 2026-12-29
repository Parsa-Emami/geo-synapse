# SPDX-License-Identifier: MIT
"""Optional, small tests of PyTorch paths. Synthetic fixtures are never published as evidence."""
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from scripts import p6_data as data, p6_eval as check


@unittest.skipUnless(all(find_spec(p) for p in ("onnx", "onnxruntime", "torch")), "install optional P6 training tools")
class TrainerTest(unittest.TestCase):
    def test_ignore_void_per_image_and_per_frame_weights(self):
        import torch
        from scripts import p6_train as train
        logits = torch.zeros((2, 1, 1, 2), requires_grad=True)
        labels = torch.tensor([[[[1., 255.]]], [[[0., 0.]]]])
        loss = train.loss(logits, labels)
        self.assertAlmostEqual(loss.item(), 1.5*np.log(2), places=6)
        loss.backward()
        np.testing.assert_allclose(logits.grad.numpy().ravel(), [-.5, 0., .125, .125])

    def test_reviewed_training_tiny_subset_export(self):
        from scripts import p6_train as train
        example = np.zeros((3, data.EDGE, data.EDGE), dtype=np.uint8)
        labels = np.zeros(example.shape[1:], np.uint8)
        labels[data.EDGE//2:, :] = 1
        # More than two minibatches per available local photo. No test group.
        rows = {split: {"tehran": [(1, example, labels)], "coco": [(2, example, labels)]}
                for split in ("train", "tune")}
        with TemporaryDirectory() as work, patch.object(train, "PRETRAIN", 0), patch.object(train, "ADAPT", 1):
            folder = Path(work)
            import onnxruntime as ort
            with patch.object(ort, "disable_telemetry_events", wraps=ort.disable_telemetry_events) as disable:
                train.fit(rows, folder, reviewed_sha="a"*64)
                disable.assert_called_once_with()
            report = json.loads((folder/"training.json").read_bytes())
            self.assertEqual(report["reviewedManifestSha256"], "a"*64)
            self.assertEqual(report["selected"]["phase"], "adapt")
            session = check.runtime((folder/"tehran-sidewalk.onnx").read_bytes(), report)
            self.assertEqual(check.predict(session, example).shape, labels.shape)
