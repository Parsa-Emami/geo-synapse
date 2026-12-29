# SPDX-License-Identifier: MIT
"""Recheck the P5 metro shortlist on two public catalogues. Never import media automatically."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time

import requests

DATA = Path(__file__).resolve().parents[1] / 'docs/open-data'
SOURCES = {'kartaview': 'https://api.kartaview.org/2.0/photo/',
           'panoramax': 'https://api.panoramax.xyz/api/search'}
RADIUS = 300
LIMIT = 100


def params(source, lat, lon):
    if source == 'kartaview':
        return dict(lat=lat, lng=lon, radius=RADIUS, itemsPerPage=LIMIT)
    if source == 'panoramax':
        bbox = f'{lon-.0034:.6f},{lat-.0027:.6f},{lon+.0034:.6f},{lat+.0027:.6f}'
        return dict(bbox=bbox, limit=LIMIT)
    raise ValueError('Unrecognized provider')


def parse(source, response):
    if source == 'kartaview':
        if response['status']['apiCode'] != 600 or response['status']['httpCode'] != 200:
            raise ValueError('No valid response')
        rows = response['result']['data']
        more = response['result']['hasMoreData']
    elif source == 'panoramax':
        rows = response['features']
        more = any(link['rel'] == 'next' for link in response['links'])
    else:
        raise ValueError('Unrecognized provider')
    if not isinstance(rows, list) or type(more) is not bool:
        raise ValueError('Incomplete catalogue response')
    ids = []
    for row in rows:
        code = row['id']
        if type(code) not in (str, int) or not str(code).strip() or len(str(code)) > 150:
            raise ValueError('Invalid catalogue id')
        ids.append(str(code))
    return dict(status='review' if ids or more else 'empty', ids=ids, more=more)


def request(source, line, ordinal, query):
    time.sleep(1)
    with requests.get(SOURCES[source], params=query, timeout=(6, 20), stream=True, allow_redirects=False,
                      headers={'User-Agent': 'GeoSynapse public metro research (+https://github.com/Parsa-Emami/geo-synapse)'}) as response:
        if response.status_code != 200:
            raise ValueError('Provider unavailable')
        raw = bytearray()
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw) > 4_000_000:
                raise ValueError('Oversize catalogue response')
        return json.loads(raw)


def collect(lookup, timestamp):
    targets = json.loads((DATA/'p5-targets.json').read_bytes())
    network = json.loads((DATA/'metro.json').read_bytes())
    lines = {line['id']: line['stations'] for line in network['lines']}
    rows = []
    for target in targets:
        line, ordinal = target['line'], target['ordinal']
        station = lines[line][ordinal-1]
        if station['name'] != target['name'] or ordinal < 1:
            raise ValueError('Changed station order')
        lat, lon = station['lat'], station['lon']
        if not (math.isfinite(lat) and math.isfinite(lon) and 35 < lat < 37 and 50 < lon < 52):
            raise ValueError('Unexpected location')
        results = {}
        for source in SOURCES:
            try:
                results[source] = parse(source, lookup(source, line, ordinal, params(source, lat, lon)))
            except (KeyError, TypeError, ValueError, requests.RequestException) as error:
                results[source] = dict(status='unavailable', error=type(error).__name__)
        rows.append(dict(**target, results=results))
    return dict(checked_utc=timestamp, endpoints=SOURCES, limit=LIMIT, radius_m=RADIUS,
                credit=network['attribution'], rows=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='A new local JSON file for source review')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new file')
    report = collect(request, datetime.now(timezone.utc).isoformat(timespec='seconds'))
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
