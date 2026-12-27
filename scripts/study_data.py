# SPDX-License-Identifier: MIT
"""Rebuild the public study from reviewed aggregate and numerical evidence only."""
import csv
from hashlib import sha256
from pathlib import Path

from app.services.mask_validation import pp_mobileseg_spec, GREEN
from scripts import mumbai_report, tehran_results, tehran_views
from scripts.station_profiles import profiles

OPEN = Path(__file__).resolve().parents[1] / 'docs/open-data'
EVIDENCE = ('tehran-views', 'tehran-green', 'tehran-measurements', 'paired-inputs',
            'coco-inputs', 'coco-green', 'mumbai-human', 'mumbai-inputs', 'mumbai-2b', 'mumbai-8b', 'london-summary')


def fingerprints(directory):
    return {key: sha256((directory / f'{key}.json').read_bytes()).hexdigest() for key in EVIDENCE}


def require(valid, problem):
    if not valid:
        raise ValueError(problem)


def stations():
    with (OPEN / 'stops/selected.csv').open(encoding='utf-8-sig', newline='') as f:
        names = {r['candidate_id']: ('مترو ' if r['mode'] == 'metro' else 'BRT ') + r['name_fa']
                 for r in csv.DictReader(f) if r['status'] == 'selected'}
    return [dict(p, name=names[p['station']]) for p in profiles()]


def add_locations(tehran, stops, screen, green):
    tehran_views.validate(screen)
    spec = pp_mobileseg_spec()
    require((green['model'], green['model_sha256'], green['vegetation_ids'])
            == (spec['name'], spec['sha256'], sorted(GREEN)), 'Wrong segmentation protocol')
    lookup = {s['station']: s['name'] for s in stops}
    lookup['teatr'] = 'تئاتر شهر'
    inputs = [r for r in tehran_results.read(OPEN / 'paired-inputs.json') if r['source'] == 'tehran']
    for row, source, meta, mask in zip(tehran['views'], inputs, screen['usable'], green['images'], strict=True):
        require(row['id'] == source['id'] == mask['id'] and all(meta[k] == v for k, v in source.items())
                and all(meta[k] == mask[k] for k in ('sha256', 'width', 'height')), 'Unmatched scene')
        area = mask['width'] * mask['height']
        pixels = mask['green_pixels']
        require(type(pixels) is int and 0 <= pixels <= area and set(mask['classes']) == set(GREEN.values())
                and all(type(v) is int and v >= 0 for v in mask['classes'].values())
                and sum(mask['classes'].values()) == pixels, 'Invalid pixel count')
        row.update({k: meta[k] for k in ('date', 'scene_fa', 'credit', 'license', 'license_url',
                                         'page', 'distance_m', 'gps_in_original')})
        row.update(station=lookup[meta['station']], green_pct=100 * pixels / area)


def external_green():
    result = tehran_results.read(OPEN / 'coco-green.json')
    require(result['model_sha256'] == pp_mobileseg_spec()['sha256']
            and result['manifest_sha256'] == sha256((OPEN / 'coco-inputs.json').read_bytes()).hexdigest(),
            'Unmatched external green reference')
    return {k: result[k] for k in ('source', 'pooled_pixels', 'equal_images')}


def study():
    release = tehran_results.read(OPEN / 'study-release.json')
    require(fingerprints(OPEN) == release['files'], 'Public study inputs changed. Review before publishing.')
    stops = stations()
    tehran = tehran_results.summarize(tehran_results.read(OPEN / 'tehran-measurements.json'))
    add_locations(tehran, stops, tehran_results.read(OPEN / 'tehran-views.json'),
                  tehran_results.read(OPEN / 'tehran-green.json'))
    mumbai = mumbai_report.summary()
    for row, photo in zip(mumbai['rows'], tehran_results.read(OPEN / 'mumbai-inputs.json'), strict=True):
        require(str(row['id']) == photo['id'], 'Unmatched Mumbai image')
        row['source_url'] = photo['url']
    london = tehran_results.read(OPEN / 'london-summary.json')
    tehran['external_segmentation'] = external_green()
    return dict(schema='geo-synapse-study-v1', tehran=tehran, mumbai=mumbai, london=london, stops=stops,
                attribution=release['attribution'])
