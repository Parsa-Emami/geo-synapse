# SPDX-License-Identifier: MIT
"""Validate the 20 pinned open-pair reports and compare scores on matched photos."""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from scripts import commons_probe as probe
from scripts import open_pair
from scripts import prepare_commons as resources


DATA = open_pair.MANIFEST.parent
MANIFEST_SHA = 'd24145ab14220948d74cd89c7560ff964cc42c1a0e796f4e892e5f4fb4ab1f3b'
BASELINE_SHA = {
    '2b': '3e5d78ee5cf68c3135f026093d7e10a128d224e2ff967ceafcb68e90e73c4f38',
    '8b': 'f05d15a725c93dce11b29cf2aa34f9f3d03f825da08c92dbdebd78924d6a11eb',
}
SIZES = tuple(BASELINE_SHA)
LEVELS = ('BASE', 'GUIDED', 'EXPERT')
INDICATORS = (*probe.INDICES_METADATA, 'overall_quality')
COUNTS = {'tehran': 8, 'historical': 2}
RUN_KEYS = ('source', 'index', 'id', 'repeat', 'size')
CELL_KEYS = {'view', 'level', 'finish', 'response_sha256', 'protocol_valid',
             'persian_screen', 'scores', 'tokens'}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), 'Duplicate JSON key.')
    return result


def _encode(value):
    # Distinguish JSON booleans from integers even though True == 1 in Python.
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def read(path, expected_sha=None):
    """Strict JSON reader for raw, reference and compact measurement files."""
    with Path(path).open('rb') as stream:
        raw = stream.read(128 * 1024 + 1)
    _require(len(raw) <= 128 * 1024, 'Oversized evidence file.')
    if expected_sha:
        _require(hashlib.sha256(raw).hexdigest() == expected_sha, 'Reference file digest mismatch.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)


def _reference():
    manifest = read(open_pair.MANIFEST, MANIFEST_SHA)
    _require(len(manifest) == sum(COUNTS.values()), 'Wrong number of views.')
    photos = []
    for source, count in COUNTS.items():
        for index in range(count):
            name, photo = open_pair.select(manifest, source, index)
            if source == 'historical':
                _require(photo.sha256 == probe.PHOTOS[index], 'Retest image mismatch.')
            photos.append(dict(source=source, index=index, id=name, repeat=2 if source == 'historical' else 1,
                               images=[photo.sha256], image_bytes=photo.size, image_type='image/jpeg'))

    baseline = {s: read(DATA / f'commons-{s}.json', BASELINE_SHA[s]) for s in SIZES}
    common = dict(technical_only=True, point_count=1, server_options=list(probe.OPTIONS), generation=dict(probe.PARAMS),
                  server_version=baseline['2b']['server_version'], server_sha256=baseline['2b']['server_sha256'],
                  runtime_archive_sha256=resources.ARCHIVE.sha256,
                  prompt_sha256={k: hashlib.sha256(probe.PROMPTS[k].encode()).hexdigest() for k in LEVELS},
                  schema_sha256=hashlib.sha256(json.dumps(probe.MODEL_SCHEMA, sort_keys=True).encode()).hexdigest())
    models = {}
    for size in SIZES:
        weights = list(probe.WEIGHTS[size])
        expected = dict(common, protocol='commons-smoke-v1', images=list(probe.PHOTOS), size=size,
                        weight_digests=weights)
        _require(_encode({k: baseline[size].get(k) for k in expected}) == _encode(expected),
                 'Runtime, model, prompts or schema differ from the archived protocol.')
        models[size] = dict(size=size, model=f'qwen3-vl:{size}-instruct', weight_digests=weights)
    common.update(protocol='open-pair-v1', timing_basis='local_http_wall_seconds_excluding_model_startup',
                  manifest_sha256=MANIFEST_SHA)
    header = dict(schema='tehran-measurements-v1', baseline_sha256=dict(BASELINE_SHA),
                  common=common, models=models, photos=photos)
    return header, baseline


def _quality(cell):
    scores, checks = cell['scores'], cell['quality_checks']
    _require(isinstance(scores, dict) and set(scores) == set(INDICATORS)
             and all(v is None or (type(v) is int and 1 <= v <= 5) for v in scores.values()),
             'Expected eleven integer scores in [1, 5] or null.')
    _require(isinstance(checks, dict) and isinstance(checks.get('repeated_indices'), list)
             and type(cell['persian_screen']) is bool, 'Missing review metadata.')
    judged = [k for k in probe.INDICES_METADATA if scores[k] is not None]
    groups = checks['repeated_indices']
    used = set()
    previous = -1
    for group in groups:
        _require(isinstance(group, list) and len(group) >= 3
                 and group == [k for k in judged if k in group and k not in used]
                 and judged.index(group[0]) > previous, 'Invalid repeated reason group.')
        previous = judged.index(group[0])
        used.update(group)
    flags = []
    if len(judged) == len(probe.INDICES_METADATA) and len({scores[k] for k in judged}) == 1:
        flags.append('uniform_all_indices')
    if groups:
        flags.append('repeated_reason')
    if not cell['persian_screen']:
        flags.append('check_language')
    expected = dict(flags=flags, repeated_indices=groups, judgeable_indices=len(judged))
    _require(_encode(checks) == _encode(expected), 'Inconsistent review flags or judgment count.')


def _cells(rows, *, original=False, seen):
    views = (1, 2) if original else (1,)
    _require(isinstance(rows, list) and len(rows) == len(views) * len(LEVELS), 'Incomplete prompt set.')
    for cell, (view, level) in zip(rows, ((v, l) for v in views for l in LEVELS), strict=True):
        _require(isinstance(cell, dict) and type(cell.get('protocol_valid')) is bool, 'Bad response status.')
        keys = CELL_KEYS | ({'quality_checks'} if cell['protocol_valid'] else set())
        if not original:
            elapsed = cell.get('elapsed_seconds')
            _require(type(elapsed) in (float, int) and 0 < elapsed <= 225 * 60 and math.isfinite(elapsed),
                     'Bad response duration.')
            keys.add('elapsed_seconds')
        _require(set(cell) == keys and type(cell['view']) is int and cell['view'] == view
                 and cell['level'] == level and cell['finish'] in ('stop', 'length')
                 and isinstance(cell['response_sha256'], str)
                 and re.fullmatch('[0-9a-f]{64}', cell['response_sha256']), 'Bad cell metadata.')
        tokens = cell['tokens']
        _require(isinstance(tokens, dict) and set(tokens) == {'prompt_tokens', 'completion_tokens'}
                 and all(type(v) is int and 0 <= v <= 6144 for v in tokens.values())
                 and tokens['prompt_tokens'] > 0 and tokens['completion_tokens'] <= probe.PARAMS['max_tokens'],
                 'Bad token counts.')
        if cell['protocol_valid']:
            _require(cell['finish'] == 'stop', 'A truncated response cannot be valid.')
            _quality(cell)
        else:
            _require(cell['scores'] is None and cell['persian_screen'] is None, 'Invalid response leaked scores.')
        # The response hash covers model text only, not timing, usage or the finish flag.
        key = cell['response_sha256'], cell['finish']
        fields = _encode([cell['scores'], cell['persian_screen'], cell.get('quality_checks')])
        _require(seen.setdefault(key, fields) == fields, 'Conflicting measurements for one response digest.')


def _validated(reports, header, baseline, *, compact):
    seen, indexed = {}, {}
    today = datetime.now(timezone.utc).date().isoformat()
    for size in SIZES:
        _cells(baseline[size]['results'], original=True, seen=seen)
    expected = {}
    for photo in header['photos']:
        for size in SIZES:
            full = {**header['common'], **photo, **header['models'][size]}
            identity = {k: full[k] for k in RUN_KEYS}
            expected[_encode(identity)] = identity if compact else full
    for report in reports:
        _require(isinstance(report, dict), 'Expected a report object.')
        identity = {k: report.get(k) for k in RUN_KEYS}
        key = _encode(identity)
        _require(key in expected and key not in indexed, 'Unexpected or duplicate photo/model report.')
        meta = {k: v for k, v in report.items() if k not in ('run_date', 'results')}
        _require(_encode(meta) == _encode(expected[key]), 'Report fields or protocol do not match the pinned inputs.')
        when = report.get('run_date')
        _require(isinstance(when, str) and date.fromisoformat(when).isoformat() == when
                 and baseline[identity['size']]['run_date'] <= when <= today, 'Invalid run date.')
        _cells(report.get('results'), seen=seen)
        indexed[key] = dict(identity, run_date=when, results=report['results'])
    _require(indexed.keys() == expected.keys(), 'Expected both models on all eight photos and two retests.')
    return [indexed[key] for key in expected]


def collect(paths):
    """Validate individual reports and deduplicate fixed protocol, model and input fields."""
    header, baseline = _reference()
    runs = _validated((read(path) for path in paths), header, baseline, compact=False)
    return dict(header, runs=runs)


def _difference(pairs):
    deltas = [b - a for a, b in pairs if a is not None and b is not None]
    return dict(shared=len(deltas), changed=sum(d != 0 for d in deltas),
                mad=sum(map(abs, deltas)) / len(deltas) if deltas else None,
                delta=sum(deltas) / len(deltas) if deltas else None)


def _rating(cell, indicator):
    return cell['scores'][indicator] if cell['protocol_valid'] else None


def _comparison(views, level, indicator):
    pairs = [tuple(_rating(v['models'][s][level], indicator) for s in SIZES) for v in views]
    return dict(n=len(pairs), small=sum(a is not None for a, b in pairs),
                large=sum(b is not None for a, b in pairs), **_difference(pairs))


def _retest(original, current):
    matched = list(zip(original, current, strict=True))
    valid = [(a, b) for a, b in matched if a['protocol_valid'] and b['protocol_valid']]
    points = [(a['scores'][k], b['scores'][k]) for a, b in valid for k in INDICATORS]
    return dict(responses=len(matched), valid_pairs=len(valid),
                hash_matches=sum(a['response_sha256'] == b['response_sha256'] for a, b in matched),
                numeric_matches=sum(a['scores'] == b['scores'] and any(v is not None for v in a['scores'].values())
                                    for a, b in valid),
                **_difference(points))


def summarize(measurements):
    """Revalidate compact evidence and return a small, text-free comparison for the atlas."""
    header, baseline = _reference()
    _require(isinstance(measurements, dict) and isinstance(measurements.get('runs'), list)
             and _encode({k: v for k, v in measurements.items() if k != 'runs'}) == _encode(header),
             'Unexpected compact measurement metadata.')
    runs = _validated(measurements['runs'], header, baseline, compact=True)
    views = []
    repeated = {s: [] for s in SIZES}
    for run in runs:
        size = run['size']
        if run['source'] == 'historical':
            repeated[size].extend(run['results'])
            continue
        if len(views) == run['index']:
            views.append(dict(index=run['index'], id=run['id'], models={}))
        views[run['index']]['models'][size] = {
            row['level']: dict(scores=row['scores'], flags=row.get('quality_checks', {}).get('flags', []),
                               protocol_valid=row['protocol_valid'], persian_screen=row['persian_screen'],
                               elapsed_seconds=row['elapsed_seconds']) for row in run['results']}
    by_level = {level: {k: _comparison(views, level, k) for k in INDICATORS} for level in LEVELS}
    retest = {s: _retest(baseline[s]['results'], repeated[s]) for s in SIZES}
    return dict(schema='tehran-summary-v1', technical_only=True, human_ratings=False,
                unit='score_points_1_to_5', levels=list(LEVELS), indicators=list(INDICATORS), sizes=list(SIZES),
                views=views, by_level=by_level, retest=retest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True, help='Directory containing exactly 20 JSON reports')
    parser.add_argument('--output', type=Path, required=True, help='Destination for compact JSON evidence')
    args = parser.parse_args()
    measurements = collect(sorted(args.input.rglob('*.json')))
    output = _encode(measurements) + '\n'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(output)


if __name__ == '__main__':
    main()
