# SPDX-License-Identifier: MIT
"""Fit a binary logistic head on each frozen digit distribution. No network or weights required."""
import argparse
import json
import math
from pathlib import Path
from statistics import median

import numpy as np
from scipy.special import expit

from scripts import tehran_bench as bench
from scripts.tehran_cases import CASES, PROMPTS, digest

DATA = CASES.parent
SPLITS = ('train', 'tune', 'test')


def verify(report, model, task, cases):
    required = dict(schema='tehran-vlm-v1', model=model, task=task, name=bench.MODELS[model][0],
                    manifest=bench.MANIFEST, runtime=bench.files.ARCHIVE.sha256,
                    digests=[s.sha256 for s in bench.sources(model)], options=bench.options(model),
                    decode=bench.DECODE, prompt=digest(PROMPTS[task].encode()))
    if report.keys() != required.keys() | {'rows'} or any(report[k] != v for k, v in required.items()):
        raise ValueError('Protocol drift')
    hashes = []
    for row, ref in zip(report['rows'], cases[task], strict=True):
        scores = row['scores']
        if (row.keys() != {'id', 'digit', 'scores', 'sha256', 'tokens', 'ms'} or row['id'] != ref['id']
                or type(row['digit']) != int or not 0 <= row['digit'] <= 9 or len(scores) != 10
                or not all(type(v) in (int, float) and 0 <= v <= 1 for v in scores)
                or not math.isclose(sum(scores), 1, abs_tol=1e-6) or scores[row['digit']] <= 0
                or any(type(row[k]) != int or row[k] <= 0 for k in ('ms', 'tokens'))
                or len(bytes.fromhex(row['sha256'])) != 32):
            raise ValueError('Invalid measurement')
        hashes.append(row['sha256'])
    if len(hashes) != len(set(hashes)):
        raise ValueError('Repeated raster')
    return hashes


def design(rows):
    p = np.array([r['scores'] for r in rows])
    return np.column_stack([np.ones(len(rows)), p, p @ np.linspace(0, 1, 10)])


def fit(x, y, penalty):
    """Class-balanced logistic regression by damped Newton iteration. Intercept is free."""
    counts = np.bincount(y, minlength=2)
    if min(counts) == 0:
        raise ValueError('Both labels required')
    w = len(y) / (2 * counts[y])
    b = np.zeros(x.shape[1])
    reg = np.diag([0.] + [penalty] * (len(b)-1))

    def loss(v):
        return np.dot(w, np.logaddexp(0., (1 - 2*y)*(x @ v))) + .5 * v @ reg @ v

    for _ in range(60):
        p = expit(x @ b)
        g = x.T @ (w * (p - y)) + reg @ b
        if np.linalg.norm(g) < 1e-7:
            return b
        h = x.T @ ((w * p * (1 - p))[:, None] * x) + reg
        step = np.linalg.solve(h, g)
        while loss(b - step) > loss(b) + 1e-12:
            step *= .5
        b -= step
    raise ArithmeticError('Head did not converge')


def ratio(n, d):
    return round(float(n/d), 6) if d else None


def metrics(y, p):
    pred = p >= .5
    tn, fp, fn, tp = map(int, np.bincount(2*y + pred, minlength=4))
    return dict(tp=tp, fp=fp, tn=tn, fn=fn, f1=ratio(2*tp, 2*tp+fp+fn),
                precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn), specificity=ratio(tn, tn+fp),
                accuracy=ratio(tp+tn, len(y)), brier=round(float(np.mean((p-y)**2)), 6))


def sensitivity(actual, score):
    """Range after dropping one image at a time, with all weights and thresholds fixed."""
    values = []
    for j in range(len(actual)):
        keep = np.arange(len(actual)) != j
        f1 = metrics(actual[keep], score[keep])['f1']
        if f1 is not None:
            values.append(f1)
    return [min(values), max(values)] if len(values) == len(actual) else [None, None]


def calibrate(rows, targets):
    x = design(rows)
    y = np.array([c['label'] for c in targets])
    masks = {s: np.array([c['split'] == s for c in targets]) for s in SPLITS}
    train, tune = masks['train'], masks['tune']
    penalties = (10., 1., .1)
    candidates = [(value, fit(x[train], y[train], value)) for value in penalties]
    # Fixed tie break in favor of stronger regularization. Never select by test labels.
    penalty, beta = min(candidates, key=lambda c: np.mean((expit(x[tune] @ c[1])-y[tune])**2))
    p = expit(x @ beta)
    original = np.array([r['digit']/9. for r in rows])
    splits = {}
    for k, pick in masks.items():
        latencies = [r['ms'] for r, use in zip(rows, pick, strict=True) if use]
        splits[k] = dict(n=int(pick.sum()), positive=int(y[pick].sum()), medianMs=median(latencies),
                         head=metrics(y[pick], p[pick]), raw=metrics(y[pick], original[pick]),
                         omitOneF1=sensitivity(y[pick], p[pick]))
    predictions = {row['id']: dict(digit=row['digit'], score=round(float(v), 6), positive=bool(v >= .5))
                   for row, v in zip(rows, p, strict=True)}
    return dict(l2=penalty, coef=beta.round(9).tolist(), splits=splits, predictions=predictions)


def build(directory):
    data = CASES.read_bytes()
    if digest(data) != bench.MANIFEST:
        raise ValueError('Case manifest changed')
    cases = json.loads(data)
    records = []
    hashes = {}
    for model, (name, *_) in bench.MODELS.items():
        item = dict(model=model, name=name)
        for task in PROMPTS:
            raw = (directory / f'{model}-{task}.json').read_bytes()
            report = json.loads(raw)
            ids = verify(report, model, task, cases)
            if hashes.setdefault(task, ids) != ids:
                raise ValueError('Models did not see the same pixels')
            item[task] = dict(sha256=digest(raw), **calibrate(report['rows'], cases[task]))
        records.append(item)
    return dict(schema='tehran-heads-v1', manifest=bench.MANIFEST, models=records)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=DATA/'tehran-vlm')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = build(args.directory)
    with args.output.open('x', encoding='utf-8') as f:
        f.write(json.dumps(result, allow_nan=False, indent=2) + '\n')
