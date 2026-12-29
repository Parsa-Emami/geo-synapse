# SPDX-License-Identifier: MIT
"""Reproduce offline sidewalk-interior screening on the reviewed Tehran previews."""
import argparse
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image
from scipy import ndimage

from app.services.mask_validation import pp_mobileseg_spec
from app.services.segment_masks import ModelSpec, _predict, _session

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/open-data"
PREVIEWS = ROOT / "web/public/evidence"
STREETS = (203148109, 203148111, 203148118, 203148213, 203148876, 203148885, 203148897, 203148950)
METRO = (193098094, 157701821, 164557084, 130305188, 132609947, 107722058, 147225934, 83261390)
# Frozen visual shortlist of entrance views with outdoor pedestrian paving in
# the foreground. Retain model abstentions, including on small/occluded areas.
EXTRA = (
    102288993, 10471259, 147823582, 80562170, 130026677, 130026681, 140030863, 34822675,
    132808145, 77052856, 166208972, 147821733, 92368095, 47148237, 97408995,
)
SIDEWALK = 11
RADIUS = 15  # Maximum reach of the local features used in web/src/crack.ts.


def digest(data):
    return hashlib.sha256(data).hexdigest()


def selected():
    for name, expected in (("tehran-streets", STREETS), ("metro-photos", METRO), ("metro-extra", EXTRA)):
        rows = json.loads((DATA / f"{name}.json").read_bytes())["photos"]
        by_id = {row["id"]: row for row in rows}
        if len(by_id) != len(rows) or not set(expected) <= by_id.keys():
            raise ValueError("Duplicate or missing reviewed ID")
        for code in expected:
            if by_id[code]["category"] not in {"entrance", "street"}:
                raise ValueError("Unexpected indoor category")
            yield code, name


def coherent(mask, minimum):
    groups, _ = ndimage.label(mask, structure=np.ones((3, 3)))
    sizes = np.bincount(groups.ravel())
    return (groups > 0) & (sizes[groups] >= minimum)


def interior(labels):
    # Erode relative to *all* other classes including roads and people.
    inside = ndimage.minimum_filter((labels == SIDEWALK).astype(np.uint8),
                                    size=2 * RADIUS + 1, mode="constant", cval=0)
    inside[: (labels.shape[0] + 1) // 2] = 0
    return coherent(inside, 1024)


def crack_prediction(image):
    response = subprocess.check_output([
        "node", "--experimental-strip-types", str(ROOT / "scripts/screen_route.mjs"),
        str(image.width), str(image.height)], input=image.convert("RGBA").tobytes(), timeout=45)
    output = json.loads(response)
    if output["reason"]:
        return None, output["reason"]
    mask = np.frombuffer(base64.b64decode(output["mask"], validate=True), dtype=np.uint8)
    if mask.size != image.width * image.height or mask.max() > 1:
        raise ValueError("Invalid crack mask")
    return mask.reshape(image.height, image.width), None


def encode_rows(mask):
    """Row-major (y, x, length) triples with zero-based coordinates and no row wrap."""
    diff = np.diff(mask.astype(np.int8), axis=1, prepend=0, append=0)
    y, x = np.where(diff == 1)
    _, end = np.where(diff == -1)
    return np.column_stack((y, x, end - x)).ravel().tolist()


def screen(image, labels, predict=crack_prediction, *, runs=None):
    if labels.shape != (image.height, image.width):
        raise ValueError("Mismatched segmentation dimensions")
    inner = interior(labels)
    count = int(inner.sum())
    sidewalk = int((labels == SIDEWALK).sum())
    result = dict(sidewalkPixels=sidewalk, sidewalkPercent=round(sidewalk * 100 / labels.size, 3),
                  innerPixels=count, crackPixels=None, reason=None)
    if count < max(2048, labels.size * .01):
        return dict(result, reason="insufficient-sidewalk")
    mask, reason = predict(image)
    if reason:
        return dict(result, reason=reason)
    if mask.shape != labels.shape:
        raise ValueError("Misaligned crack mask")
    # Reapply the minimum component size after removing out-of-mask responses.
    retained = coherent((mask == 1) & inner, 16)
    hits = int(retained.sum())
    if hits > count * .25:
        return dict(result, reason="ambiguous-texture")
    if runs is not None:
        runs.extend(encode_rows(retained))
    return dict(result, crackPixels=hits)


def analyze(weights, runs=None):
    raw = weights.read_bytes()
    spec = ModelSpec.model_validate(pp_mobileseg_spec())
    if digest(raw) != spec.sha256:
        raise ValueError("Unrecognized segmentation model")
    model = (ROOT / "web/src/crack-model.json").read_bytes()
    if digest(model) != json.loads((DATA / "crack-results.json").read_bytes())["weights_sha256"]:
        raise ValueError("Crack weights differ from the evaluated model")
    session, runtime = _session(raw)
    rows = []
    for code, source in selected():
        data = (PREVIEWS / f"{code}.webp").read_bytes()
        with Image.open(BytesIO(data), formats=["WEBP"]) as image:
            if image.n_frames != 1 or max(image.size) > 768 or min(image.size) < 64:
                raise ValueError("Unexpected preview format")
            labels = np.asarray(_predict(session, spec, image))
            output = runs.setdefault(str(code), []) if runs is not None else None
            row = screen(image, labels, runs=output)
            rows.append(dict(id=code, source=source, width=image.width, height=image.height,
                             previewSha256=digest(data), **row))
            print(code, row, flush=True)
    return dict(schema="tehran-route-screen-v1", model=spec.name, modelSha256=spec.sha256,
                crackModelSha256=digest(model), runtime=runtime, verified=False,
                sidewalkClass=SIDEWALK, borderPixels=RADIUS, photos=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path, help="Reviewed PP-MobileSeg ONNX file")
    parser.add_argument("output", type=Path, help="New JSON report")
    parser.add_argument("--runs", type=Path, help="Optional new JSON file for per-image candidate mask runs")
    args = parser.parse_args()
    if args.output.exists() or (args.runs and (args.runs.exists() or args.runs.resolve() == args.output.resolve())):
        parser.error("Choose a new output file")
    runs = {} if args.runs else None
    report = analyze(args.weights, runs)
    if args.runs:
        with args.runs.open("x", encoding="utf-8") as target:
            target.write(json.dumps(runs, separators=(",", ":")) + "\n")
    with args.output.open("x", encoding="utf-8") as target:
        target.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
