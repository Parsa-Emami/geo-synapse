# SPDX-License-Identifier: MIT
"""Check the screened historical Commons views. Network access is opt-in."""
import argparse
import csv
from datetime import date
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image
import requests

from app.services.sampling_service import haversine_distance
from scripts.city_context import ORIGIN

DATA = Path(__file__).resolve().parents[1] / 'docs/open-data'
MANIFEST = DATA / 'tehran-views.json'
API = 'https://commons.wikimedia.org/w/api.php'
HEADERS = {'User-Agent': 'GeoSynapse/1.0 (https://github.com/Parsa-Emami/geo-synapse; Tehran photo checks)'}
LICENSES = {
    'CC BY 3.0': 'licenses/by/3.0/',
    'CC BY 4.0': 'licenses/by/4.0/',
    'CC BY-SA 3.0': 'licenses/by-sa/3.0/',
    'CC BY-SA 4.0': 'licenses/by-sa/4.0/',
    'CC0': 'publicdomain/zero/1.0/',
}
COMMON = {'id', 'station', 'lat', 'lon', 'distance_m', 'page', 'license', 'sha256'}
USABLE = COMMON | {'url', 'bytes', 'source', 'credit', 'date', 'license_url', 'width', 'height',
                   'gps_in_original', 'scene_fa'}


def stations():
    with (DATA / 'stops/selected.csv').open(encoding='utf-8-sig', newline='') as source:
        return {'teatr': ORIGIN[::-1], **{r['candidate_id']: (float(r['lat']), float(r['lon']))
                                      for r in csv.DictReader(source) if r['status'] == 'selected'}}


def validate(data):
    centers = stations()
    if (set(data) != {'schema', 'technical_only', 'observed_on', 'radius_m', 'search', 'usable', 'rejected'}
            or data['schema'] != 'tehran-commons-screen-v1' or data['technical_only'] is not True
            or data['radius_m'] != 300 or not data['usable'] or not data['rejected']):
        raise ValueError('Expected a technical screen of 300 m around each station.')
    observed = date.fromisoformat(data['observed_on'])
    if [s['station'] for s in data['search']] != list(centers):
        raise ValueError('Require the pilot and all selected stations once, in source order.')
    seen, hashes = set(), set()
    for group in ('usable', 'rejected'):
        for r in data[group]:
            if set(r) != (USABLE if group == 'usable' else COMMON | {'reason_fa'}):
                raise ValueError('Unexpected fields in public evidence.')
            if (not re.fullmatch('commons-[1-9][0-9]*', r['id']) or r['id'] in seen
                    or not re.fullmatch('[a-f0-9]{64}', r['sha256']) or r['sha256'] in hashes
                    or not re.fullmatch(r'https://commons\.wikimedia\.org/w/index\.php\?oldid=[0-9]+', r['page'])
                    or r['license'] not in LICENSES):
                raise ValueError('Missing, duplicate or unlicensed Commons evidence.')
            seen.add(r['id'])
            hashes.add(r['sha256'])
            distance = haversine_distance(r['lat'], r['lon'], *centers[r['station']])
            if (not -90 <= r['lat'] <= 90 or not -180 <= r['lon'] <= 180
                    or distance > data['radius_m'] or round(distance, 1) != r['distance_m']):
                raise ValueError('Camera position does not match the recorded distance.')
            if group == 'rejected':
                if not r['reason_fa'].strip():
                    raise ValueError('Give a reason for each exclusion.')
                continue
            if (r['source'] != 'tehran' or not r['credit'].strip() or not r['scene_fa'].strip()
                    or r['license_url'] != 'https://creativecommons.org/' + LICENSES[r['license']]
                    or type(r['gps_in_original']) is not bool or date.fromisoformat(r['date']) > observed
                    or not 0 < r['bytes'] <= 10_000_000 or min(r['width'], r['height']) <= 0
                    or r['width'] * r['height'] > 25_000_000
                    or not re.fullmatch(r'https://upload\.wikimedia\.org/wikipedia/commons/'
                                        r'[a-f0-9]/[a-f0-9]{2}/[\w%~.()-]+\.jpg', r['url'])):
                raise ValueError('Invalid photo source, credit, license, date or dimensions.')
    for s in data['search']:
        screened = [r for r in data['usable'] + data['rejected'] if r['station'] == s['station']]
        if (set(s) != {'station', 'hits', 'within_100m'} or not 0 <= s['within_100m'] <= s['hits']
                or s['hits'] < len(screened) or s['within_100m'] < sum(r['distance_m'] <= 100 for r in screened)):
            raise ValueError('Inconsistent screening counts.')


def check_original(row, raw):
    if len(raw) != row['bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
        raise ValueError('Original does not match the pinned file.')
    with Image.open(BytesIO(raw), formats=['JPEG']) as image:
        if image.size != (row['width'], row['height']):
            raise ValueError('Unexpected dimensions.')
        image.load()
        exif = image.getexif()
        captured = exif.get_ifd(34665).get(36867)  # DateTimeOriginal
        if captured and captured[:10].replace(':', '-') != row['date']:
            raise ValueError('Capture date disagrees with Commons.')
        gps = exif.get_ifd(34853)
        if bool(gps) != row['gps_in_original']:
            raise ValueError('Unexpected GPS evidence.')
        if gps:
            lat, lon = [sum(float(v) / 60**i for i, v in enumerate(gps[k])) for k in (2, 4)]
            if (gps[1] != 'N' or gps[3] != 'E'
                    or not haversine_distance(lat, lon, row['lat'], row['lon']) <= 1):
                raise ValueError('EXIF differs from the Commons camera position.')


def check_sources(data):
    """Resolve pinned page revisions, then compare today's published image metadata."""
    rows = data['usable'] + data['rejected']
    params = dict(action='query', revids='|'.join(r['page'].split('=')[-1] for r in rows),
                  prop='imageinfo|revisions', rvprop='ids', iiprop='url|size|extmetadata',
                  iiextmetadatafilter='GPSLatitude|GPSLongitude|LicenseShortName|Artist', format='json')
    reply = requests.get(API, params=params, headers=HEADERS, timeout=45)
    reply.raise_for_status()
    pages = reply.json()['query']['pages']
    for row in rows:
        page = pages[row['id'].split('-')[1]]
        info = page['imageinfo'][0]
        m = {key: obj['value'] for key, obj in info['extmetadata'].items()}
        if (page['revisions'][0]['revid'] != int(row['page'].split('=')[-1])
                or m['LicenseShortName'] != row['license']
                or (float(m['GPSLatitude']), float(m['GPSLongitude'])) != (row['lat'], row['lon'])):
            raise ValueError('Review changed source page, license or camera coordinates.')
        if 'url' in row and (info['url'].split('?')[0] != row['url'] or info['size'] != row['bytes']
                             or re.sub('<[^>]*>', '', m['Artist']).strip() != row['credit']):
            raise ValueError('Review changed original URL, size or published credit.')


def search():
    """Repeat the geographic search. Keep counts only, with no user or image metadata."""
    results = []
    for station, (lat, lon) in stations().items():
        params = dict(action='query', list='geosearch', gscoord=f'{lat}|{lon}', gsradius=300,
                      gsnamespace=6, gslimit=500, format='json')
        reply = requests.get(API, params=params, headers=HEADERS, timeout=30)
        reply.raise_for_status()
        data = reply.json()
        if 'continue' in data or 'error' in data:
            raise ValueError('Incomplete geosearch result.')
        hits = data['query']['geosearch']
        results.append(dict(station=station, hits=len(hits), within_100m=sum(x['dist'] <= 100 for x in hits)))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--originals', type=Path, help='Verify local originals named <numeric Commons ID>.jpg')
    mode.add_argument('--sources', action='store_true', help='Cross-check the Commons page records')
    mode.add_argument('--fetch', action='store_true', help='Verify usable originals in memory')
    mode.add_argument('--search', action='store_true', help='Print fresh counts without editing the archive')
    args = parser.parse_args()
    data = json.loads(MANIFEST.read_text(encoding='utf-8'))
    validate(data)
    if args.search:
        print(json.dumps(search(), indent=2))
        return
    if args.sources:
        check_sources(data)
    if args.originals or args.fetch:
        for r in data['usable']:
            if args.originals:
                raw = (args.originals / (r['id'].split('-')[1] + '.jpg')).read_bytes()
            else:
                with requests.get(r['url'], headers=HEADERS, stream=True, allow_redirects=False, timeout=45) as response:
                    if response.status_code != 200:
                        raise ValueError(f"Non-200 response for {r['id']}.")
                    raw = response.raw.read(r['bytes'] + 1)
            check_original(r, raw)
            print(r['id'], 'verified')
    print(f"Technical archive: {len(data['usable'])} usable, {len(data['rejected'])} excluded.")


if __name__ == '__main__':
    main()
