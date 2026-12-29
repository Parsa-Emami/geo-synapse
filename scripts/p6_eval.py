# SPDX-License-Identifier: MIT
"""Measure a fixed P6 ONNX checkpoint on disjoint public and local subsets, without PyTorch."""
import argparse
import json
from pathlib import Path

import numpy as np

from app.services.segment_masks import _check_embedded
from scripts import p6_data as data
from scripts.route_evidence import DATA, digest


def runtime(raw, record):
    if digest(raw) != record["sha256"]:
        raise ValueError("Training record and checkpoint hashes differ")
    import onnx
    import onnxruntime as ort
    graph = onnx.load_model_from_string(raw)
    _check_embedded(graph)
    onnx.checker.check_model(graph)
    if [(item.domain, item.version) for item in graph.opset_import] != [("", 17)]:
        raise ValueError("Expected the default ONNX opset 17")
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(raw, sess_options=options, providers=["CPUExecutionProvider"])
    if len(session.get_inputs()) != 1 or len(session.get_outputs()) != 1:
        raise ValueError("Expected one input and one output")
    for tensor, name, channels in [(session.get_inputs()[0], "rgb", 3), (session.get_outputs()[0], "walk", 1)]:
        if (tensor.name != name or tensor.type != "tensor(float)"
                or tensor.shape != [1, channels, data.EDGE, data.EDGE]):
            raise ValueError("Unexpected ONNX input/output contract")
    return session


def predict(session, rgb):
    if rgb.shape != (3, data.EDGE, data.EDGE) or rgb.dtype != np.uint8:
        raise ValueError("Use a 192x192 RGB uint8 image in CHW order")
    score, = session.run(["walk"], {"rgb": np.ascontiguousarray(rgb[None], dtype=np.float32) / 255})
    if (score.shape != (1, 1, data.EDGE, data.EDGE) or score.dtype != np.float32 or not np.isfinite(score).all()
            or score.min() < 0 or score.max() > 1):
        raise ValueError("Invalid segmentation map")
    return score[0, 0]


def summary(tp, fp, fn, tn):
    def ratio(n, d):
        return round(n / d, 6) if d else None

    return dict(tp=tp, fp=fp, fn=fn, tn=tn, valid=tp+fp+fn+tn, positives=tp+fn,
                precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                iou=ratio(tp, tp+fp+fn), f1=ratio(2*tp, 2*tp+fp+fn))


def evaluate(samples, session, threshold):
    counts = ("tp", "fp", "fn", "tn")
    rows = []
    for code, image, labels in samples:
        score = predict(session, image)
        valid = labels != 255
        truth = labels[valid] == 1
        result = data.local.metrics(truth, score[valid] >= threshold)
        rows.append(dict(id=code, **{name: result[name] for name in counts}))
    pooled = summary(*(sum(r[k] for r in rows) for k in counts))
    return dict(images=len(rows), **pooled), rows


def paired_f1(local, prior):
    """Resample the same held-out stations for both methods. Diagnostic for this cohort only."""
    stations = {p["id"]: p["station"] for p in json.loads((DATA / "metro-extra.json").read_bytes())["photos"]}
    if len({stations[r["id"]] for r in local}) != len(local):
        raise ValueError("Expected a single test photo per station")
    pairs = []
    for row, base in zip(local, prior, strict=True):
        ref = base["baseline"]
        if (row["id"] != base["id"] or row["tp"] + row["fn"] != ref["tp"] + ref["fn"]
                or row["fp"] + row["tn"] != ref["fp"] + ref["tn"]):
            raise ValueError("Unpaired reference points")
        pairs.append([[p[k] for k in ("tp", "fp", "fn")] for p in (row, ref)])
    seed, draws = 72026, 5000
    indices = np.random.default_rng(seed).integers(0, len(pairs), size=(draws, len(pairs)))
    counts = np.asarray(pairs, dtype=np.float64)
    tp, fp, fn = np.moveaxis(counts[indices].sum(axis=1), -1, 0)
    denom = 2*tp + fp + fn
    valid = (denom > 0).all(axis=1)
    score = 2*tp[valid] / denom[valid]
    delta = score[:, 0] - score[:, 1]
    interval = np.quantile(delta, [.025, .975]).round(6).tolist() if len(delta) else None
    return dict(method="paired station bootstrap, P6 minus PP-MobileSeg", stations=len(local),
                seed=seed, draws=draws, valid=len(delta), percentile95=interval)


def report(inputs, raw, record, *, reviewed_manifest=None):
    threshold = record["selected"]["threshold"]
    if not 0 < threshold < 1:
        raise ValueError("Invalid decision threshold")
    session = runtime(raw, record)
    results = dict(coco={}, tehran={})
    breakdown = {}
    for split in data.SPLITS:
        breakdown[split] = {}
        for source in results:
            group = inputs[split][source]
            results[source][split], breakdown[split][source] = evaluate(group, session, threshold)

    supervision = "AI visual weak points"
    trained_on = record.get("reviewedManifestSha256")
    if trained_on and not reviewed_manifest:
        raise ValueError("Missing training review manifest")
    if reviewed_manifest:
        from scripts.p6_masks import reviewed
        masks, sha = reviewed(reviewed_manifest, require=("test",))
        if trained_on and trained_on != sha:
            raise ValueError("Review manifest differs from training")
        if trained_on:
            supervision = "Local masks declared human-reviewed"
        results["reviewedManifestSha256"] = sha
        results["reviewedTest"], breakdown["test"]["reviewed"] = evaluate(masks["test"], session, threshold)
    baseline = json.loads((DATA / "tehran-extra-fit.json").read_bytes())
    if (baseline["modelSha256"] != data.local.pp_mobileseg_spec()["sha256"]
            or baseline["annotationSha256"] != digest(data.local.EXTRA_POINTS.read_bytes())
            or baseline["groupIds"]["extra"] != [p[0] for p in inputs["test"]["tehran"]]):
        raise ValueError("Incomparable baseline cohort")
    reference = baseline["splits"]["extra"]["baseline"]
    baseline_scores = summary(*(reference[k] for k in ("tp", "fp", "fn", "tn")))
    if baseline_scores["valid"] != results["tehran"]["test"]["valid"]:
        raise ValueError("Inconsistent test sample sizes")
    return dict(schema="tehran-sidewalk-p6-v1", sha256=digest(raw), bytes=len(raw), threshold=threshold,
                opset=17, input=dict(name="rgb", shape=[1, 3, data.EDGE, data.EDGE], dtype="float32",
                                     transform="RGB/255 bilinear stretch, upright"),
                output=dict(name="walk", shape=[1, 1, data.EDGE, data.EDGE], dtype="float32",
                            transform="sigmoid, positive >= threshold"),
                fieldVerified=False, tehranSupervision=supervision,
                cocoSupervision="COCO panoptic category 191 pavement-merged; human-derived",
                cocoManifestSha256=digest(data.MANIFEST.read_bytes()), trainPointsSha256=digest(data.local.POINTS.read_bytes()),
                testPointsSha256=digest(data.local.EXTRA_POINTS.read_bytes()), baseline=baseline_scores,
                baselineSha256=baseline["modelSha256"],
                pairedTestF1=paired_f1(breakdown["test"]["tehran"], baseline["photos"]),
                parameters=record["parameters"], selectedEpoch=record["selected"]["epoch"], **results), breakdown


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Local COCO cache")
    parser.add_argument("model", type=Path)
    parser.add_argument("training", type=Path)
    parser.add_argument("output", type=Path, help="New directory for reports")
    parser.add_argument("--reviewed", type=Path, help="Also score a separate reviewed Tehran test partition")
    args = parser.parse_args()
    record = json.loads(args.training.read_bytes())
    model, images = report(data.prepare(args.directory), args.model.read_bytes(), record, reviewed_manifest=args.reviewed)
    args.output.mkdir(exist_ok=False, parents=True)
    for key, value in [("model", model), ("images", images)]:
        (args.output / f"p6-{key}.json").write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    print(json.dumps(model, indent=2))
