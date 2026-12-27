# SPDX-License-Identifier: MIT
"""Check frozen Mumbai inference files and compare the two models on identical photo IDs."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import statistics as stats
from sys import float_info

import numpy as np
from scipy.stats import rankdata

from scripts import mumbai_cpu as cpu
from scripts.mumbai_sources import MANIFEST_SHA256, RATINGS_SHA256, ATTRIBUTES, DOI

OPEN = Path(__file__).resolve().parents[1] / "docs/open-data"
SIZES = ("2b", "8b")
DRAWS, SEED = 2000, 42
HUMAN_SHA256 = '1f2f2fbce39f8dae9d087e64db348f92faf3b6beb6ed54793853e09479f33b72'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), 'Repeated field')
    return d


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def human_reference():
    # The raw CSV digest alone does not authenticate an edited median or audit table.
    raw = (OPEN / 'mumbai-human.json').read_bytes().replace(b'\r\n', b'\n')
    check(sha256(raw).hexdigest() == HUMAN_SHA256, 'Unreviewed human reference')
    return json.loads(raw, object_pairs_hook=unique)


def compact(data):
    return json.dumps(data, allow_nan=False, separators=(',', ':')) + '\n'


def protocol(size):
    base = read(OPEN / 'commons-2b.json')
    return dict(protocol='mumbai-cpu-v1', dataset=DOI, size=size, model=f'qwen3-vl:{size}-instruct',
                weight_digests=list(cpu.probe.WEIGHTS[size]), server_sha256=base['server_sha256'],
                server_version=base['server_version'], runtime_archive_sha256=cpu.resources.ARCHIVE.sha256,
                server_options=list(cpu.OPTIONS), generation=dict(cpu.PARAMS), manifest_sha256=MANIFEST_SHA256,
                prompt_sha256=cpu.sha(cpu.PROMPT.encode()),
                schema_sha256=cpu.sha(json.dumps(cpu.SCHEMA, sort_keys=True).encode()),
                timing_basis='local_http_wall_seconds_excluding_model_startup', shards=cpu.SHARDS)


def check_protocol(data, expected, extra):
    check(isinstance(data, dict) and data.keys() == expected.keys() | extra, 'Unexpected protocol fields')
    # JSON booleans are not interchangeable with 0 and 1 in inference settings.
    actual = {k: data[k] for k in expected}
    check(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
          'Protocol changed')


def check_date(value):
    check(isinstance(value, str) and date.fromisoformat(value).isoformat() == value, 'Invalid run date')


def check_measurement(row):
    """Apply the same score, privacy and failure rules before and after compaction."""
    fields = {'id', 'status', 'scores', 'seconds', 'response_sha256', 'tokens'}
    check(isinstance(row, dict) and row.keys() == fields, 'Unexpected measurement fields')
    status, digest, tokens = row['status'], row['response_sha256'], row['tokens']
    check(status in ('ok', 'download_error', 'inference_error', 'invalid'), 'Unknown status')
    good = status == 'ok'
    duration = row['seconds']
    check((type(duration) in (int, float) and 0 <= duration <= float_info.max)
          or (not good and duration is None), 'Invalid elapsed time')
    check((isinstance(digest, str) and cpu.DIGEST.fullmatch(digest))
          or (not good and digest is None), 'Missing response digest')
    check((cpu._tokens(tokens) and tokens['completion_tokens'] <= cpu.PARAMS['max_tokens'])
          or (not good and tokens is None), 'Invalid usage')
    check(cpu._ratings(row['scores']) if good else row['scores'] is None, 'Invalid model score')
    if status in ('download_error', 'inference_error'):
        check(tokens is None and digest is None, 'Failed request cannot have a model response')
    if status == 'download_error':
        check(duration is None, 'Missing image cannot have an inference time')
    if digest is not None or tokens is not None:
        check(digest is not None and duration is not None, 'Missing response metadata')


def verify(records, size):
    """Never import paths, participant data, traces or model text from a CI job."""
    check(size in SIZES and tuple(ATTRIBUTES) == cpu.KEYS, 'Unsupported model or questionnaire')
    source = (OPEN / 'mumbai-inputs.json').read_bytes().replace(b'\r\n', b'\n')
    check(sha256(source).hexdigest() == MANIFEST_SHA256, 'Unreviewed manifest')
    expected = protocol(size)
    records = list(records)
    check(len(records) == cpu.SHARDS, 'Expected all shards')
    result = {}
    for shard, raw in enumerate(records):
        check_protocol(raw, expected, {'shard', 'complete', 'results', 'run_date'})
        check_date(raw['run_date'])
        check(raw['complete'] is True and type(raw['shard']) is int and raw['shard'] == shard,
              'Incomplete or duplicate shard')
        items = cpu.photos(source, shard)
        check(isinstance(raw['results'], list) and len(raw['results']) == len(items), 'Incomplete shard')
        for row in raw['results']:
            i = row.get('index') if isinstance(row, dict) else None
            check(type(i) is int and i in items and i not in result, 'Wrong or repeated photo')
            check(row.keys() == cpu.missing(i, items[i], 'pending').keys(), 'Unexpected output field')
            check(row['id'] == str(i) and row['image_sha256'] == items[i].sha256, 'Unmatched photo')
            finish = row['finish']
            check((finish is None and row['tokens'] is None) or
                  (finish in ('stop', 'length') and row['tokens'] is not None), 'Invalid finish metadata')
            check(row['status'] != 'ok' or finish == 'stop', 'Truncated response')
            result[i] = dict(id=i, status=row['status'], scores=row['scores'], seconds=row['elapsed_seconds'],
                             response_sha256=row['response_sha256'], tokens=row['tokens'])
            check_measurement(result[i])
    check(sorted(result) == list(range(200)), 'Missing images')
    return dict(**expected, dates=sorted({r['run_date'] for r in records}),
                rows=[result[i] for i in range(200)])


def collect(folder, size):
    return verify([read(folder / f'mumbai-{s}-{size}.json') for s in range(cpu.SHARDS)], size)


def error_metrics(samples):
    """Compute all model errors on the same intersection, before rounding."""
    n = len(samples)
    if not n:
        return dict(shared=0, small_mae=None, large_mae=None, small_rmse=None, large_rmse=None,
                    delta=None, ci95=None, midpoint_mae=None, wins=None)
    errors = [[abs(v-ref) for v in (small, large, 4)] for small, large, ref in samples]
    a, b, midpoint = np.array(errors, dtype=float).T
    difference = b - a
    interval = None
    if n >= 5:
        rng = np.random.default_rng(SEED)
        boot = rng.choice(difference, size=(DRAWS, n), replace=True).mean(axis=1)
        interval = np.quantile(boot, [.025, .975]).tolist()
    return dict(shared=n, small_mae=float(a.mean()), large_mae=float(b.mean()),
                small_rmse=float(np.sqrt(np.mean(a*a))), large_rmse=float(np.sqrt(np.mean(b*b))),
                midpoint_mae=float(midpoint.mean()), delta=float(difference.mean()), ci95=interval,
                wins=[int((a < b).sum()), int((a == b).sum()), int((b < a).sum())])


def diagnostics(samples):
    # Descriptive only. Average tied ranks and leave a constant series undefined.
    reference = [r[2] for r in samples]
    result = {}
    for index, key in enumerate(('small', 'large')):
        values = [r[index] for r in samples]
        result[key+'_bias'] = stats.fmean(a-b for a, b in zip(values, reference)) if samples else None
        result[key+'_rho'] = (float(np.corrcoef(rankdata(values), rankdata(reference))[0, 1])
                              if len(set(values)) > 1 and len(set(reference)) > 1 else None)
    return result


def timing(outputs):
    # Report end-to-end response times only when both requests for a photo were valid.
    pairs = [(a['seconds'], b['seconds']) for a, b in zip(outputs['2b']['rows'], outputs['8b']['rows'], strict=True)
             if a['status'] == b['status'] == 'ok']
    return dict(shared=len(pairs), median_seconds={
        size: stats.median(pair[i] for pair in pairs) if pairs else None for i, size in enumerate(SIZES)})


def sensitivity(rows):
    """Exploratory diagnostics, retaining the preregistered complete-pair estimate."""
    n = len(rows)
    scores = np.full((n, len(ATTRIBUTES)), np.nan)
    bounds = np.zeros((len(ATTRIBUTES), 2))
    missing = 0
    for i, row in enumerate(rows):
        for j, key in enumerate(ATTRIBUTES):
            ref = row['reference'][key]['median']
            if ref is None:
                return dict(ci95=None, full_delta_bounds=None, missing_cells=None)
            a, b = ((row[m] or {}).get(key) for m in ('small', 'large'))
            if a is not None and b is not None:
                scores[i,j] = abs(b-ref) - abs(a-ref)
                bounds[j] += scores[i,j]
            else:
                missing += 1
                # Bound every unanswered score by the possible integer scale. Never fill the source table.
                ea = [abs(x-ref) for x in (range(1,8) if a is None else [a])]
                eb = [abs(x-ref) for x in (range(1,8) if b is None else [b])]
                bounds[j] += [min(eb)-max(ea), max(eb)-min(ea)]
    interval = None
    if np.min(np.isfinite(scores).sum(axis=0)) >= 5:
        # Resample photo ids once per draw across all attributes. Keep distinct denominators.
        ids = np.random.default_rng(SEED).integers(0, n, size=(DRAWS,n))
        sample = scores[ids]
        if np.all(np.isfinite(sample).any(axis=1)):
            means = np.nanmean(sample, axis=1).mean(axis=1)
            interval = np.quantile(means, [.025,.975]).tolist()
    return dict(ci95=interval, full_delta_bounds=(bounds.mean(axis=0)/n).tolist(), missing_cells=missing)


def analyze(human, outputs):
    check(isinstance(human, dict) and human.get('attributes') == list(ATTRIBUTES)
          and human.get('scale') == [1, 7] and human.get('doi') == DOI
          and human.get('manifest_sha256') == MANIFEST_SHA256 and human.get('ratings_sha256') == RATINGS_SHA256
          and isinstance(human.get('images'), list) and len(human['images']) == 200, 'Unmatched human reference')
    audit = human.get('audit')
    counters = {'input_rows', 'raters', 'distinct_photo_rater_pairs', 'repeated_photo_rater_pairs',
                'photos_with_repeats'}
    check(isinstance(audit, dict) and audit.keys() <= counters | {'discarded_out_of_scale'}
          and all(type(audit[k]) is int and audit[k] >= 0 for k in audit.keys() & counters),
          'Invalid human audit counters')
    excluded = audit.get('discarded_out_of_scale', {})
    check(isinstance(excluded, dict) and excluded.keys() <= set(ATTRIBUTES)
          and all(type(n) is int and n >= 0 for n in excluded.values()), 'Invalid exclusions')
    check(isinstance(outputs, dict) and set(outputs) == set(SIZES), 'Expected both models')
    for size in SIZES:
        d = outputs[size]
        check_protocol(d, protocol(size), {'dates', 'rows'})
        check(isinstance(d['dates'], list) and 1 <= len(d['dates']) <= cpu.SHARDS, 'Missing run dates')
        for value in d['dates']:
            check_date(value)
        check(d['dates'] == sorted(set(d['dates'])), 'Noncanonical dates')
        check(isinstance(d['rows'], list) and len(d['rows']) == 200, 'Wrong photo count')
        for i, r in enumerate(d['rows']):
            check_measurement(r)
            check(type(r['id']) is int and r['id'] == i, 'Invalid model photo order')
    rows = []
    for i, image in enumerate(human['images']):
        check(isinstance(image, dict) and image.get('id') == str(i)
              and isinstance(image.get('attributes'), dict) and image['attributes'].keys() == set(ATTRIBUTES),
              'Unmatched human photo or attribute')
        ref = {}
        for k in ATTRIBUTES:
            a = image['attributes'][k]
            check(isinstance(a, dict) and type(a.get('n')) is int and a['n'] >= 0
                  and a['n'] <= audit.get('raters', a['n']) and type(a.get('median')) in (int, float)
                  and 1 <= a['median'] <= 7, 'Invalid human reference')
            ref[k] = dict(n=a['n'], median=a['median'] if a['n'] >= 3 else None)
        rows.append(dict(id=i, reference=ref, small=outputs['2b']['rows'][i]['scores'],
                         large=outputs['8b']['rows'][i]['scores']))
    metrics = {}
    for k in ATTRIBUTES:
        selected = []
        counts = [0, 0]
        for row in rows:
            ref = row['reference'][k]['median']
            a, b = ((row[model] or {}).get(k) for model in ('small', 'large'))
            counts[0] += a is not None
            counts[1] += b is not None
            if None not in (a, b, ref):
                selected.append((a, b, ref))
        metrics[k] = dict(small=counts[0], large=counts[1], **error_metrics(selected), **diagnostics(selected))
    macro = {k: stats.fmean(row[k] for row in metrics.values()) if all(row['shared'] for row in metrics.values())
             else None for k in ('small_mae', 'large_mae', 'midpoint_mae', 'delta')}
    valid = {size: sum(row['status']=='ok' for row in outputs[size]['rows']) for size in SIZES}
    return dict(doi=DOI, attributes=list(ATTRIBUTES), audit=human['audit'], rows=rows, metrics=metrics, macro=macro,
                valid=valid, timing=timing(outputs), sensitivity=sensitivity(rows),
                bootstrap=dict(draws=DRAWS, seed=SEED, unit='image'))


def summary():
    return analyze(human_reference(), {k: read(OPEN / f'mumbai-{k}.json') for k in SIZES})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, help='Directory with 16 numeric CPU JSON outputs')
    parser.add_argument('output', type=Path, help='New destination directory for compact records')
    args = parser.parse_args()
    models = {k: collect(args.folder, k) for k in SIZES}
    audit = analyze(human_reference(), models)
    args.output.mkdir(exist_ok=False)
    for name, data in models.items():
        (args.output / f'mumbai-{name}.json').write_text(compact(data), encoding='utf-8')
    print(audit['valid'], audit['macro'])
