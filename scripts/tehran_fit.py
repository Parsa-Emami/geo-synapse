# SPDX-License-Identifier: MIT
"""Train or use the Tehran sparse-point pavement pilot. No external requests."""
import argparse
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
import scipy
from scipy import ndimage, optimize, special

from app.services.mask_validation import pp_mobileseg_spec
from app.services.segment_masks import ModelSpec, _predict, _session
from scripts.route_evidence import DATA, PREVIEWS, ROOT, SIDEWALK, STREETS, digest, screen

POINTS = DATA / "tehran-points.json"
FIT = DATA / "tehran-fit.json"
EXTRA_POINTS = DATA / "tehran-extra-points.json"
LINE_GROUPS = {"train": {"1", "2", "3", "4", "6"}, "tune": {"1P", "4A", "7"}, "test": {"5", "5H"}}
TAGS = {"walk", "road", "edge", "other", "vehicle", "person", "structure", "interior", "water"}
VISUAL = ["height", "offCenter", "luma", "chroma", "green", "contrast15", "contrast51", "dx", "dy"]
CONTEXT = ["sidewalk", "road", "ground31", "sidewalk51", "person31", "carColumn", "roadBelowCar"]


def validate(rows, metro, *, extra=False):
    """Reject changed grouping even when a station has multiple viewpoints or lines."""
    stations, ids, hashes = {}, set(), set()
    for row in rows:
        code, split = row["id"], row["split"]
        invalid = split != "extra" if extra else split not in LINE_GROUPS
        if code in ids or row["sha256"] in hashes or invalid:
            raise ValueError("Repeated preview or invalid split")
        ids.add(code)
        hashes.add(row["sha256"])
        if extra:
            if code not in metro:
                raise ValueError("Unknown supplemental station")
        elif code in STREETS:
            if split != "test":
                raise ValueError("Keep the wet-weather series in the test partition")
        else:
            stop = metro[code]
            if not stop["lines"] or not set(stop["lines"]) <= LINE_GROUPS[split]:
                raise ValueError("Line group leakage")
            if stations.setdefault(stop["station"], split) != split:
                raise ValueError("Station leakage")
        seen = set()
        for tag, positions in row["tags"].items():
            if tag not in TAGS or not positions:
                raise ValueError("Unknown or empty point class")
            for x, y in positions:
                if (type(x) is not int or type(y) is not int or (x, y) in seen
                        or not 0 <= x < row["width"] or not 0 <= y < row["height"]):
                    raise ValueError("Duplicated or invalid point")
                seen.add((x, y))
        if not seen:
            raise ValueError("Missing point labels")
    if not extra and ids != metro.keys() | set(STREETS):
        raise ValueError("Incomplete original Tehran cohort")


def cohort():
    rows = json.loads(POINTS.read_bytes())["photos"]
    metro = json.loads((DATA / "metro-photos.json").read_bytes())["photos"]
    validate(rows, {p["id"]: p for p in metro})
    return rows


def extra_cohort(original):
    rows = json.loads(EXTRA_POINTS.read_bytes())["photos"]
    metro = json.loads((DATA / "metro-photos.json").read_bytes())["photos"]
    extra = json.loads((DATA / "metro-extra.json").read_bytes())["photos"]
    stops = {p["id"]: p for p in extra}
    validate(rows, stops, extra=True)
    if ({p["id"] for p in original} & {p["id"] for p in rows}
            or {p["sha256"] for p in original} & {p["sha256"] for p in rows}
            or {p["station"] for p in metro} & {stops[p["id"]]["station"] for p in rows}):
        raise ValueError("Station or image overlaps the initial experiment")
    return rows


def preview(row):
    raw = (PREVIEWS / f"{row['id']}.webp").read_bytes()
    if digest(raw) != row["sha256"]:
        raise ValueError("Changed preview")
    with Image.open(BytesIO(raw), formats=["WEBP"]) as image:
        if image.size != (row["width"], row["height"]) or image.n_frames != 1:
            raise ValueError("Preview dimensions or frame count changed")
        return image.convert("RGB")


def features(image, labels):
    """Identical feature planes for sparse training and dense local inference."""
    if labels.shape != (image.height, image.width):
        raise ValueError("Misaligned image and semantic mask")
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    r, g, b = rgb.transpose(2, 0, 1)
    gray = .299 * r + .587 * g + .114 * b

    def mean(plane, size=15):
        return ndimage.uniform_filter(plane.astype(np.float32, copy=False), size=size, mode="reflect")

    def std(size):
        return np.sqrt(np.maximum(0, mean(gray * gray, size) - mean(gray, size) ** 2))

    y, x = np.ogrid[:image.height, :image.width]
    dy, dx = np.gradient(gray)
    walk = labels == SIDEWALK
    road = labels == 6
    cars = ndimage.uniform_filter1d((labels == 20).astype(np.float32), 31, axis=1)
    above = np.cumsum(cars, axis=0) / image.height
    planes = [
        (y + .5) / image.height, abs((x + .5) * 2 / image.width - 1),
        mean(gray), mean(np.ptp(rgb, axis=2)), mean(g - (r + b) * .5),
        std(15), std(51), mean(abs(dx)), mean(abs(dy)),
        walk, road, mean(walk | road, 31), mean(walk, 51),
        mean(labels == 12, 31), above, above * road,
    ]
    return np.stack(np.broadcast_arrays(*planes), axis=-1, dtype=np.float32)


def metrics(actual, predicted):
    tp = int(np.count_nonzero(actual & predicted))
    fp = int(np.count_nonzero(~actual & predicted))
    fn = int(np.count_nonzero(actual & ~predicted))

    def ratio(n, d):
        return round(n / d, 6) if d else None

    return dict(tp=tp, fp=fp, tn=int(actual.size) - tp - fp - fn, fn=fn,
                precision=ratio(tp, tp + fp), recall=ratio(tp, tp + fn), f1=ratio(2 * tp, 2 * tp + fp + fn))


def fit_linear(x, y, kind, penalty):
    names = VISUAL if kind == "visual" else VISUAL + CONTEXT
    train = x[:, :len(names)].astype(np.float64)
    offset, scale = train.mean(axis=0), np.maximum(.0001, train.std(axis=0))
    z = (train - offset) / scale

    def loss(theta):
        w = theta[1:]
        logit = z @ w + theta[0]
        error = special.expit(logit) - y
        score = np.sum(np.logaddexp(0, logit) - y * logit) + .5 * penalty * (w @ w)
        return score, np.r_[error.sum(), z.T @ error + penalty * w]

    result = optimize.minimize(loss, np.zeros(len(names) + 1), method="L-BFGS-B", jac=True)
    if not result.success:
        raise ValueError(result.message)
    # Fold standardization into the coefficients. No inference-time statistics.
    w = result.x[1:] / scale
    return dict(kind=kind, features=names, penalty=penalty, weights=w.round(9).tolist(),
                bias=round(float(result.x[0] - offset @ w), 9))


def scores(x, model):
    fusion = model["kind"] == "fusion"
    names = VISUAL + CONTEXT if fusion else VISUAL
    if model["kind"] not in {"visual", "fusion"} or model["features"] != names:
        raise ValueError("Model/feature mismatch")
    weights = np.asarray(model["weights"], dtype=np.float64)
    if weights.shape != (len(names),) or not np.isfinite(weights).all() or not np.isfinite(model["bias"]):
        raise ValueError("Invalid linear coefficients")
    logit = np.einsum("...i,i->...", x[..., :len(names)], weights)
    score = special.expit(logit + model["bias"])
    if fusion:
        # Deny people, water, vegetation and all other non-ground semantic classes.
        score = np.where(x[..., len(VISUAL)] + x[..., len(VISUAL) + 1] > 0, score, 0)
    return score


def eligible(image, labels, model):
    """Boolean in-frame pavement candidates before conservative route screening."""
    if model["kind"] != "fusion" or not 0 < model["threshold"] < 1:
        raise ValueError("A semantic model with a valid threshold is required")
    return scores(features(image, labels), model) >= model["threshold"]


def fit(train, tune, kind):
    """Regularization and cutoff selected only on tune, favoring precision."""
    x, y = train
    tx, ty = tune
    if not y.any() or y.all() or not ty.any() or ty.all():
        raise ValueError("Both training and tuning need positive and negative examples")
    best, chosen = None, None
    for penalty in (0.5, 2, 8, 32):
        model = fit_linear(x, y, kind, penalty)
        score = scores(tx, model)
        for percent in range(10, 96, 5):
            threshold = percent / 100
            m = metrics(ty, score >= threshold)
            # F0.5, then recall, stronger regularization, cutoff nearer 0.5.
            key = (5 * m["tp"] / (5 * m["tp"] + 4 * m["fp"] + m["fn"]),
                   m["tp"], penalty, -abs(percent - 50))
            if best is None or key > best:
                best, chosen = key, dict(model, threshold=threshold)
    return chosen


def sample(row, segment):
    image = preview(row)
    labels = segment(image)
    points = [(x, y, tag) for tag, pairs in row["tags"].items() for x, y in pairs]
    xx, yy = np.array([p[:2] for p in points]).T
    return dict(id=row["id"], coords=points, x=features(image, labels)[yy, xx],
                y=np.array([p[2] == "walk" for p in points]))


def stack(samples):
    return np.vstack([p["x"] for p in samples]), np.concatenate([p["y"] for p in samples])


def evaluate(samples, models):
    x, y = stack(samples)
    predictions = {"baseline": x[:, len(VISUAL)] == 1}
    predictions.update({kind: scores(x, model) >= model["threshold"] for kind, model in models.items()})
    return dict(points=int(y.size), positives=int(y.sum()),
                **{kind: metrics(y, pred) for kind, pred in predictions.items()})


def experiment(rows, segment):
    def partition(split):
        return [sample(row, segment) for row in rows if row["split"] == split]

    groups = {"train": partition("train"), "tune": partition("tune")}
    train, tune = stack(groups["train"]), stack(groups["tune"])
    models = {kind: fit(train, tune, kind) for kind in ("visual", "fusion")}
    groups["test"] = partition("test")
    splits, photos = {}, []
    for split, samples in groups.items():
        splits[split] = dict(images=len(samples), **evaluate(samples, models))
        for p in samples:
            fusion = models["fusion"]
            pred = scores(p["x"], fusion) >= fusion["threshold"]
            errors = [point for point, wrong in zip(p["coords"], pred != p["y"]) if wrong]
            photos.append(dict(id=p["id"], split=split, **evaluate([p], models), fusionErrors=errors))
    return dict(schema="tehran-fit-v1", verified=False, supervision="AI visual weak points",
                annotationSha256=digest(POINTS.read_bytes()), models=models, splits=splits, photos=photos)


def supplement(segment, spec):
    """A second experiment. All eight wet photos become training data here."""
    original = cohort()
    external = extra_cohort(original)
    raw = FIT.read_bytes()
    first = json.loads(raw)
    if first["annotationSha256"] != digest(POINTS.read_bytes()) or first["modelSha256"] != spec.sha256:
        raise ValueError("Incompatible original fit")
    train = [sample(p, segment) for p in original if p["split"] == "train" or p["id"] in STREETS]
    tune = [sample(p, segment) for p in original if p["split"] == "tune"]
    models = dict(first["models"], robust=fit(stack(train), stack(tune), "fusion"))
    # Neither fitting nor model selection above can see a single supplemental feature.
    extra = [sample(row, segment) for row in external]
    groups = dict(train=train, tune=tune, extra=extra)
    splits = {name: dict(images=len(rows), **evaluate(rows, models)) for name, rows in groups.items()}
    photos = []
    for p in extra:
        robust = models["robust"]
        pred = scores(p["x"], robust) >= robust["threshold"]
        errors = [point for point, wrong in zip(p["coords"], pred != p["y"]) if wrong]
        photos.append(dict(id=p["id"], split="extra", **evaluate([p], models), robustErrors=errors))
    return dict(schema="tehran-extra-fit-v1", verified=False, supervision="AI visual weak points",
                originalFitSha256=digest(raw), annotationSha256=digest(EXTRA_POINTS.read_bytes()),
                groupIds={name: [p["id"] for p in rows] for name, rows in groups.items()},
                models=models, splits=splits, photos=photos)


def load_segmenter(path):
    spec = ModelSpec.model_validate(pp_mobileseg_spec())
    raw = path.read_bytes()
    if digest(raw) != spec.sha256:
        raise ValueError("Unrecognized segmentation model")
    session, runtime = _session(raw)
    runtime["scipy"] = scipy.__version__
    return lambda image: np.asarray(_predict(session, spec, image)), spec, runtime


def overlay_layer(mask, runs):
    """Transparent layer only. Recheck containment before painting any candidate."""
    layer = np.zeros((*mask.shape, 4), dtype=np.uint8)
    for y, x, width in np.asarray(runs, dtype=np.int64).reshape(-1, 3):
        if (not 0 <= y < mask.shape[0] or not 0 <= x < x + width <= mask.shape[1]
                or not mask[y, x:x + width].all()):
            raise ValueError("Candidate outside the eligible surface")
        layer[y, x:x + width] = (255, 82, 28, 220)
    return Image.fromarray(layer)


def predict(image, labels, report, variant="fusion", *, runs=None):
    mask = eligible(image, labels, report["models"][variant])
    crack_hash = digest((ROOT / "web/src/crack-model.json").read_bytes())
    if crack_hash != json.loads((DATA / "crack-results.json").read_bytes())["weights_sha256"]:
        raise ValueError("Crack weights differ from the evaluated model")
    result = screen(image, np.where(mask, SIDEWALK, 0).astype(np.uint8), runs=runs)
    return mask, dict(schema="tehran-fit-prediction-v1", verified=False, width=image.width,
                      height=image.height, crackModelSha256=crack_hash, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    train = modes.add_parser("train")
    train.add_argument("weights", type=Path)
    train.add_argument("output", type=Path)
    extra = modes.add_parser("supplement")
    extra.add_argument("weights", type=Path)
    extra.add_argument("output", type=Path)
    run = modes.add_parser("predict")
    run.add_argument("weights", type=Path)
    run.add_argument("input", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--mask", type=Path, help="Optional new 0/1 PNG mask before erosion")
    run.add_argument("--overlay", type=Path, help="Transparent PNG of screened candidates only")
    run.add_argument("--fit", type=Path, default=FIT)
    run.add_argument("--variant", choices=["fusion", "robust"], default="fusion")
    args = parser.parse_args()
    destinations = [args.output]
    if args.mode == "predict":
        destinations.extend(path for path in (args.mask, args.overlay) if path)
    if (len({path.resolve() for path in destinations}) != len(destinations)
            or any(p.exists() or p.is_symlink() for p in destinations)):
        parser.error("Choose distinct new output files")
    segment, spec, runtime = load_segmenter(args.weights)
    if args.mode == "train":
        result = experiment(cohort(), segment)
    elif args.mode == "supplement":
        result = supplement(segment, spec)
    else:
        raw = args.fit.read_bytes()
        report = json.loads(raw)
        if (report["schema"] not in {"tehran-fit-v1", "tehran-extra-fit-v1"}
                or report["modelSha256"] != spec.sha256 or args.variant not in report["models"]):
            parser.error("Expected a compatible Tehran fit")
        with Image.open(args.input, formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.n_frames != 1 or min(source.size) < 64 or max(source.size) > 768:
                parser.error("Use one preview with both dimensions in 64..768 pixels")
            image = ImageOps.exif_transpose(source).convert("RGB")
        runs = [] if args.overlay else None
        mask, result = predict(image, segment(image), report, args.variant, runs=runs)
        result["variant"] = args.variant
        result["fitSha256"] = digest(raw)
        if args.overlay:
            layer = overlay_layer(mask, runs)
            with args.overlay.open("xb") as target:
                layer.save(target, format="PNG")
        if args.mask:
            with args.mask.open("xb") as target:
                Image.fromarray(mask.astype(np.uint8)).save(target, format="PNG")
    result.update(model=spec.name, modelSha256=spec.sha256, runtime=runtime)
    with args.output.open("x", encoding="utf-8") as target:
        target.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
