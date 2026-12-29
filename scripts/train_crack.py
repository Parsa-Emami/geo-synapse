# SPDX-License-Identifier: MIT
"""Fit or reproduce the local crack screening benchmark on the pinned real photos."""
import argparse
import base64
from collections import Counter
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile
import zlib

import numpy as np
from PIL import Image


REVISION = "e9779cb3ef89fa6d271e7f1abe9383855422a836"
SOURCE = f"https://github.com/supervisely-ecosystem/cracks-synthetic-dataset/tree/{REVISION}"
ARCHIVE_SHA = "04fc2f8aa062ce9617bae7db1e3a3677da5620674021ede5ed89b94b00c86b2c"
ROOT = f"cracks-synthetic-dataset-{REVISION}/project/validation/"
RUNNER = Path(__file__).with_name("crack_runner.mjs")
SEED = 4261


def split_for(filename):
    # Keep *all* related crops together, including captures from the same day.
    group = filename.split("_")[0]
    if group in {"sidewalk", "20220820"}:
        return "test"
    if group in {"basewall", "20220825"}:
        return "tune"
    return "train"


def decode_pair(archive, name):
    image = Image.open(BytesIO(archive.read(ROOT + "img/" + name))).convert("RGBA")
    annotation = json.loads(archive.read(ROOT + "ann/" + name + ".json"))
    if image.size != (annotation["size"]["width"], annotation["size"]["height"]):
        raise ValueError("Misaligned image and mask")
    labels = Image.new("L", image.size)
    obj, = annotation["objects"]
    if obj["classTitle"] != "cracks" or obj["geometryType"] != "bitmap":
        raise ValueError("Unexpected annotation")
    bitmap = obj["bitmap"]
    tile = Image.open(BytesIO(zlib.decompress(base64.b64decode(bitmap["data"]))))
    if tile.mode != "P" or tile.getextrema() != (0, 1) or tile.info.get("transparency") != 0:
        raise ValueError("Unknown label encoding")
    x, y = bitmap["origin"]
    if not (0 <= x <= image.width - tile.width and 0 <= y <= image.height - tile.height):
        raise ValueError("Invalid annotation extent")
    labels.paste(Image.fromarray(np.asarray(tile)), (x, y))
    image.thumbnail((768, 768), Image.Resampling.LANCZOS)
    labels = labels.resize(image.size, Image.Resampling.NEAREST)
    return image, np.asarray(labels, dtype=np.uint8).ravel()


def prepare(path, directory, evaluation_only):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA:
            raise ValueError("Archive mismatch, verify the release before use")
    rng = np.random.default_rng(SEED)
    cases, targets, seen = [], [], set()
    with ZipFile(path) as archive:
        images = sorted(p.split("/")[-1] for p in archive.namelist()
                        if p.startswith(ROOT + "img/") and p.endswith(".jpg"))
        for i, name in enumerate(images):
            split = split_for(name)
            if evaluation_only and split != "test":
                continue
            image, mask = decode_pair(archive, name)
            rgba = image.tobytes()
            digest = hashlib.sha256(rgba).digest()
            if digest in seen:
                raise ValueError("Duplicate decoded image")
            seen.add(digest)
            key = str(i)
            cases.append(dict(id=key, width=image.width, height=image.height, split=split,
                              group=name.split("_")[0]))
            (directory / (key + ".rgba")).write_bytes(rgba)
            if split == "train":
                # Stratify only training pixels. Tuning and test retain every pixel.
                indices = []
                for value, count in [(0, 3600), (1, 1200)]:
                    eligible = np.flatnonzero(mask == value)
                    indices.extend(rng.choice(eligible, min(len(eligible), count), replace=False))
                np.asarray(indices, dtype="<u4").tofile(directory / (key + ".idx"))
                targets.append(mask[indices])
            else:
                mask.tofile(directory / (key + ".labels"))
    counts = Counter(case["split"] for case in cases)
    expected = {"test": 20} if evaluation_only else {"train": 40, "tune": 10, "test": 20}
    if counts != expected:
        raise ValueError("Unexpected real-photo split")
    (directory / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    return cases, targets


def run(phase, directory):
    return json.loads(subprocess.check_output(
        ["node", "--experimental-strip-types", str(RUNNER), phase, str(directory)]))


def metrics(rows):
    counts = {key: sum(row[key] for row in rows) for key in ("tp", "fp", "fn", "abstained")}
    tp, fp, fn = (counts[k] for k in ("tp", "fp", "fn"))
    return dict(images=len(rows), **counts, precision=round(tp / (tp + fp), 6) if tp + fp else None,
                recall=round(tp / (tp + fn), 6) if tp + fn else None,
                f1=round(2 * tp / (2 * tp + fp + fn), 6) if tp + fp + fn else None)


def fit(cases, targets, directory):
    from sklearn.neural_network import MLPClassifier
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits

    run("train", directory)
    train = [case for case in cases if case["split"] == "train"]
    matrix = np.vstack([
        np.fromfile(directory / (case["id"] + ".f32"), dtype="<f4").reshape(len(target), -1)
        for case, target in zip(train, targets, strict=True)
    ]).astype(float)
    scaler = StandardScaler()
    classifier = MLPClassifier(hidden_layer_sizes=(12,), random_state=SEED, batch_size=512,
                               learning_rate_init=0.004, max_iter=160, tol=0.0004)
    with threadpool_limits(limits=1):
        classifier.fit(scaler.fit_transform(matrix), np.concatenate(targets))
    # Fold normalization into the first affine layer before serializing.
    hidden = classifier.coefs_[0] / scaler.scale_[:, None]
    bias = classifier.intercepts_[0] - scaler.mean_ @ hidden
    model = dict(schema="surface-mlp-v1", source=SOURCE,
                 attribution="Supervisely, Cracks Synthetic Dataset (2023), real validation subset, CC BY 4.0",
                 license="https://creativecommons.org/licenses/by/4.0/",
                 hidden=np.column_stack([hidden.T, bias]).round(10).tolist(),
                 output=np.r_[classifier.coefs_[1][:, 0], classifier.intercepts_[1]].round(10).tolist())
    (directory / "model.json").write_text(json.dumps(model), encoding="utf-8")
    tune = run("tune", directory)
    grid = [dict(cutoff=t, **metrics([r for r in tune if r["cutoff"] == t]))
            for t in sorted({r["cutoff"] for r in tune})]
    best = max(grid, key=lambda row: (row["f1"], row["cutoff"]))
    model["cutoff"] = best["cutoff"]
    print("Training pixels", len(matrix), "Tuning", best, flush=True)
    return json.dumps(model, separators=(",", ":")) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--evaluate", type=Path, help="Use existing weights and run only the test split")
    parser.add_argument("--tune-only", action="store_true", help="Fit and select cutoff without test scores")
    args = parser.parse_args()
    if sys.byteorder != "little":
        raise RuntimeError("Use a little-endian Node.js and Python environment")
    args.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=args.out) as temporary:
        directory = Path(temporary)
        cases, targets = prepare(args.archive, directory, bool(args.evaluate))
        weights = args.evaluate.read_text(encoding="utf-8") if args.evaluate else fit(cases, targets, directory)
        (directory / "model.json").write_text(weights, encoding="utf-8")
        (args.out / "crack-model.json").write_text(weights, encoding="utf-8")
        if args.tune_only:
            return
        results = run("test", directory)
        groups = {case["id"]: case["group"] for case in cases}
        report = dict(source=SOURCE, archive_sha256=ARCHIVE_SHA,
                      weights_sha256=hashlib.sha256(weights.encode()).hexdigest(),
                      split={"train": 40, "tune": 10, "test": 20}, cutoff=json.loads(weights)["cutoff"])
        for group in ("all", "20220820", "sidewalk"):
            report[group] = {method: metrics([r[method] for r in results
                                             if group == "all" or groups[r["id"]] == group])
                             for method in ("mlp", "baseline")}
        print(report["all"])
        shared = [r for r in results if not r["mlp"]["abstained"] and not r["baseline"]["abstained"]]
        report["paired"] = {method: metrics([r[method] for r in shared]) for method in ("mlp", "baseline")}
        report["test_rows"] = [dict(group=groups[row["id"]], **row) for row in results]
        (args.out / "crack-results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
