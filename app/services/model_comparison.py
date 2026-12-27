# SPDX-License-Identifier: MIT
"""Export paired model and prompt contrasts without publishing individual observations."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import re
from statistics import fmean
from zipfile import ZipFile

import numpy as np

from app.models.evaluation import PROMPT_LEVELS
from app.prompts.rubrics import INDICES_METADATA
from app.services.benchmark_service import GROUPS, MODELS, digest, score, validated_cells
from app.services.mllm_service import MODEL_SCHEMA, OLLAMA_OPTIONS, PROMPTS
from app.services.paired_effects import _clusters, _intervals, _MIN_CLUSTERS, _DRAWS, _SEED


KEYS = (*INDICES_METADATA, 'overall_quality')
SCHEMA = 'geo-synapse-comparison-v1'
MANIFEST = 'validation-manifest.json'


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def _unique(items):
    obj = dict(items)
    _require(len(items) == len(obj), 'Duplicate JSON key.')
    return obj


def _read(raw):
    return json.loads(raw, object_pairs_hook=_unique)


def _hex(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def _rating(value):
    return type(value) is int and 1 <= value <= 5


def _commons(reports):
    from scripts.commons_probe import PHOTOS, WEIGHTS, OPTIONS, PARAMS

    pinned = _read((Path(__file__).resolve().parents[2] / 'docs/open-data/commons-2b.json').read_bytes())
    standard = dict(protocol='commons-smoke-v1', technical_only=True, images=list(PHOTOS), point_count=1,
                    server_sha256=pinned['server_sha256'], server_version=pinned['server_version'],
                    server_options=OPTIONS, generation=PARAMS,
                    schema_sha256=digest(json.dumps(MODEL_SCHEMA, sort_keys=True).encode()),
                    prompt_sha256={k: digest(v.encode()) for k, v in PROMPTS.items()})
    frozen = {n: {'point_id': 'commons'} for n in range(1, len(PHOTOS) + 1)}
    cells = {}
    for report in reports:
        size = report['size']
        _require(isinstance(report['results'], list), 'Expected an array of probe cells.')
        _require(size in WEIGHTS and report['weight_digests'] == list(WEIGHTS[size]),
                 'Unexpected model or projection weights.')
        _require(_canonical({k: report[k] for k in standard}) == _canonical(standard),
                 'Photos, runtime, prompts or inference settings differ from the Commons protocol.')
        model = f'qwen3-vl:{size}-instruct'
        _require((model, 'BASE') not in cells, 'Duplicate model.')
        for level in PROMPT_LEVELS:
            cells[model, level] = {}
        for row in report['results']:
            view, level = row['view'], row['level']
            _require(type(view) is int and view in frozen and level in PROMPT_LEVELS
                     and view not in cells[model, level], 'Unexpected or repeated probe cell.')
            _require(_hex(row['response_sha256']) and type(row['protocol_valid']) is bool,
                     'Malformed response metadata.')
            scores = row['scores']
            if row['protocol_valid']:
                _require(row['finish'] == 'stop' and isinstance(scores, dict) and set(scores) == set(KEYS)
                         and all(v is None or _rating(v) for v in scores.values()), 'Invalid probe response.')
            else:
                _require(scores is None, 'Invalid responses cannot contribute scores.')
            cells[model, level][view] = scores
    return frozen, cells, {}


def _models(names):
    _require(isinstance(names, list) and names and len(set(names)) == len(names)
             and all(isinstance(k, str) and re.fullmatch(r'[a-z0-9][a-z0-9._/-]*:[a-zA-Z0-9._-]+', k)
                     for k in names), 'Use distinct, explicitly tagged models.')


def _manifest(manifest):
    _require(type(manifest['version']) is int and manifest['version'] == 1
             and manifest.get('dataset_split', 'validation') == 'validation'
             and manifest['station_id'] and manifest['prompts'] == PROMPTS and manifest['schema'] == MODEL_SCHEMA
             and _canonical(manifest['options']) == _canonical(dict(OLLAMA_OPTIONS, temperature=0)),
             'Expected an independent validation batch with the fixed prompts and settings.')
    _models(manifest['models'])
    images = manifest['images']
    _require(isinstance(images, list), 'Expected a frozen image list.')
    frozen = {row['image_id']: row for row in images}
    _require(frozen and len(frozen) == len(images) == len({row['sha256'] for row in images}),
             'Empty or repeated validation image.')
    for iid, row in frozen.items():
        _require(isinstance(iid, str) and iid.strip() and _hex(row['sha256'])
                 and isinstance(row['point_id'], str) and row['point_id'].strip()
                 and (row['panorama_id'] is None or isinstance(row['panorama_id'], str))
                 and row['path'] == f'images/{iid}.jpg' and '/' not in iid and '\\' not in iid
                 and type(row['azimuth_heading']) in (int, float) and 0 <= row['azimuth_heading'] < 360,
                 'Invalid frozen view.')
    return frozen


def _bind(report):
    manifest = report['manifest']
    frozen = _manifest(manifest)
    if digest(_canonical(manifest)) != report['cohort_id']:
        # Browser JSON.stringify serializes e.g. 90.0 as 90. The upload API uses float headings.
        manifest = dict(manifest, images=[dict(row, azimuth_heading=float(row['azimuth_heading']))
                                          for row in manifest['images']])
        _require(digest(_canonical(manifest)) == report['cohort_id'], 'Frozen report digest mismatch.')
    return manifest, frozen


def _references(report, frozen):
    panel = report['panel_status']
    _require(panel['cohort_id'] == report['cohort_id'] and panel['required_per_image_per_group'] == 3
             and panel['image_count'] == len(frozen), 'Mismatched panel and cohort.')
    references = {}
    for group in GROUPS:
        status = panel['groups'][group]
        remaining = status['remaining_by_image']
        _require(remaining.keys() == frozen.keys() and all(type(n) is int and 0 <= n <= 3
                                                          for n in remaining.values()), 'Invalid panel counts.')
        references[group] = {}
        for key in KEYS:
            stats = report['groups'][group][key]
            medians = stats['human_median_scores']
            _require(len(medians) == stats['reference_images'] == status['reference_images'][key]
                     and all(iid in frozen and remaining[iid] == 0 and _rating(v) for iid, v in medians.items()),
                     'Reference requires three valid ratings for that group and image.')
            references[group][key] = medians
    return references


def _validation(reports, extras):
    first, frozen = _bind(reports[0])
    references = _references(reports[0], frozen)
    cells, digests, runtimes = {}, set(), set()

    def merge(document, manifest):
        _require(document.get('identity_check') == 'verified' and not document.get('resumed_legacy')
                 and document.get('dataset_split', 'validation') == 'validation' and 'retest' not in document,
                 'Re-run incomplete, legacy or non-validation predictions.')
        checked = validated_cells(document, manifest, frozen)
        for model in manifest['models']:
            identity = document['identities'][model]
            sha = identity['digest'].removeprefix('sha256:')
            _require(_hex(sha) and sha not in digests and (model, 'BASE') not in cells,
                     'Unpinned or duplicate model identity.')
            digests.add(sha)
            _require(identity['runtime'].strip(), 'Missing runtime.')
            runtimes.add(identity['runtime'])
            _require(len(runtimes) == 1, 'All conditions must use the same runtime.')
            for level in PROMPT_LEVELS:
                cells[model, level] = {iid: {key: score(row, key) for key in KEYS}
                                       for iid, row in checked.get((model, level), {}).items()}

    merge(dict(reports[0], predictions=reports[0]['scores']), first)
    for report in reports[1:]:
        manifest, batch = _bind(report)
        _require(_canonical(dict(manifest, models=[])) == _canonical(dict(first, models=[]))
                 and _references(report, batch) == references,
                 'Different cohort, protocol or human references.')
        merge(dict(report, predictions=report['scores']), manifest)
    for extra in extras:
        names = list(extra['identities'])
        _models(names)
        manifest = dict(first, models=names)
        _require(type(extra['version']) is int and extra['version'] == 1 and extra['cohort_id'] == digest(_canonical(manifest)),
                 'Additional scores must use the same frozen cohort with only the models changed.')
        merge(extra, manifest)

    # Registry paths and tags may contain private names. Expose only recognized names or ordinal aliases.
    names = list(dict.fromkeys(model for model, _ in cells))
    labels = {name: name if name in MODELS else f'model-{i}' for i, name in enumerate(names, 1)}
    return frozen, {(labels[model], level): rows for (model, level), rows in cells.items()}, references


def _mean(values):
    return fmean(values) if values else None


def _panel(ids, left, right, reference, clusters):
    ids = [iid for iid in ids if iid in reference]
    left_errors = [abs(left[i] - reference[i]) for i in ids]
    right_errors = [abs(right[i] - reference[i]) for i in ids]
    changes = [b - a for a, b in zip(left_errors, right_errors)]
    groups = {}
    for iid, change in zip(ids, changes):
        group = groups.setdefault(clusters[iid], [0, 0])
        group[0] += 1
        group[1] += change
    interval = None
    if len(groups) >= _MIN_CLUSTERS:
        data = np.asarray(list(groups.values()))
        interval = _intervals(data[:, 0], data[:, 1:])[0]
    return dict(image_count=len(ids), cluster_count=len(groups), reference_count=len(reference),
                left_mae=_mean(left_errors), right_mae=_mean(right_errors), delta_mae=_mean(changes), ci95=interval)


def _indicator(key, cells, clusters, references):
    scores, conditions, pairs = {}, [], []
    for label, rows in cells.items():
        valid = {iid: row[key] for iid, row in rows.items() if row is not None}
        numeric = {iid: value for iid, value in valid.items() if value is not None}
        scores[label] = numeric
        conditions.append(dict(model=label[0], level=label[1], completed=len(valid), judgeable=len(numeric),
                               missing=len(clusters)-len(valid), invalid=len(rows)-len(valid),
                               unjudgeable=len(valid)-len(numeric), mean_score=_mean(list(numeric.values()))))
    for a, b in combinations(cells, 2):
        left, right = scores[a], scores[b]
        ids = sorted(left.keys() & right.keys())
        delta = [right[i]-left[i] for i in ids]
        pairs.append(dict(left=list(a), right=list(b), image_count=len(ids),
                          cluster_count=len({clusters[i] for i in ids}),
                          left_mean=_mean([left[i] for i in ids]), right_mean=_mean([right[i] for i in ids]),
                          delta_score=_mean(delta), mean_gap=_mean(list(map(abs, delta))),
                          panels={g: _panel(ids, left, right, refs[key], clusters) for g, refs in references.items()}))
    return dict(conditions=conditions, pairs=pairs)


def compare(kind, reports, extras=()):
    """Use one intersection per pair and one independent reference per panel."""
    _require(kind in ('commons', 'validation') and reports and (not extras or kind == 'validation'),
             'Choose a single protocol.')
    try:
        frozen, cells, references = _commons(reports) if kind == 'commons' else _validation(reports, extras)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('Malformed comparison input.') from exc
    clusters = _clusters(frozen)
    return dict(schema=SCHEMA, technical_only=kind == 'commons', image_count=len(frozen),
                cluster_count=len(set(clusters.values())), models=list(dict.fromkeys(m for m, _ in cells)),
                levels=list(PROMPT_LEVELS), bootstrap=dict(draws=_DRAWS, seed=_SEED, minimum_clusters=_MIN_CLUSTERS),
                indicators={key: _indicator(key, cells, clusters, references) for key in KEYS})


def extend(bundle, names, output):
    """Re-declare additional models on the original validation images for the existing local scorer."""
    _models(names)
    with ZipFile(bundle) as source:
        raw = source.read(MANIFEST)
        manifest = _read(raw)
        frozen = _manifest(manifest)
        _require(_canonical(manifest) == raw and not set(names).intersection(manifest['models'])
                 and len(source.namelist()) == len(set(source.namelist())), 'Expected a frozen ZIP and new models.')
        # Never extract arbitrary paths or copy unrelated files into another bundle.
        stream = output.open('xb')
        try:
            with stream, ZipFile(stream, 'w') as out:
                for row in frozen.values():
                    data = source.read(row['path'])
                    _require(digest(data) == row['sha256'], 'Frozen image digest mismatch.')
                    out.writestr(row['path'], data)
                out.writestr(MANIFEST, _canonical(dict(manifest, models=names)))
        except Exception:
            output.unlink()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='kind', required=True)
    for kind in ('commons', 'validation', 'extend'):
        sub = actions.add_parser(kind)
        sub.add_argument('--output', required=True, type=Path)
        if kind == 'extend':
            sub.add_argument('bundle', type=Path)
            sub.add_argument('--model', required=True, action='append')
        else:
            sub.add_argument('reports', nargs='+', type=Path)
            if kind == 'validation':
                sub.add_argument('--extra', type=Path, action='append', default=[])
    args = parser.parse_args()
    if args.kind == 'extend':
        extend(args.bundle, args.model, args.output)
        return
    reports = [_read(path.read_bytes()) for path in args.reports]
    extras = [_read(path.read_bytes()) for path in getattr(args, 'extra', ())]
    result = compare(args.kind, reports, extras)
    with args.output.open('x', encoding='utf-8') as target:
        json.dump(result, target, indent=2, allow_nan=False)
        target.write('\n')


if __name__ == '__main__':
    main()
