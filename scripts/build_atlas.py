# SPDX-License-Identifier: MIT
"""Build a public-only, static data export without opening any study database."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import math
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from app.services.teatr_audit import documents, field_sheet, SHA256
from app.services.stop_audit import audit
from app.services.model_comparison import compare, KEYS
from app.prompts.rubrics import INDICES_METADATA
from scripts.strip_stops import COLUMNS, strip
from scripts.study_data import study

ROOT = Path(__file__).resolve().parents[1]
OPEN = ROOT / 'docs/open-data'
PUBLIC = ROOT / 'web/public'
DOCS = 'https://github.com/Parsa-Emami/geo-synapse/blob/main/docs/'


def compact(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def gis_archive(output, files, html, result):
    """Publish the reviewed layers and only the snapshots that produced the stop audit."""
    stops = OPEN / 'stops'
    csv_data = (stops / 'selected.csv').read_bytes()
    snapshot = (OPEN / 'teatr.xml').read_bytes().replace(b'\r\n', b'\n')
    if sha256(csv_data).hexdigest() != result['candidates_sha256'] or sha256(snapshot).hexdigest() != SHA256:
        raise ValueError('Map source changed after the audit.')
    sheet = field_sheet(files['targets.geojson']).encode('utf-8-sig')
    entries = {name: compact(obj) for name, obj in files.items()}
    entries.update({
        'report.html': html,
        'fieldwork.csv': sheet,
        'teatr.xml': snapshot,
        'stop-audit.json': compact(result),
        'selected.csv': csv_data,  # Keep the original download path.
        'stops/selected.csv': csv_data,
        # Keep both ODbL notices and make links outside the archive resolve online.
        'README.md': (OPEN / 'README.md').read_text(encoding='utf-8').replace('](../', '](' + DOCS),
        'stops/README.md': (stops / 'README.md').read_text(encoding='utf-8').replace('](../../', '](' + DOCS),
    })
    for row in result['candidates']:
        name = row['candidate_id'] + '.osm'
        raw = (stops / name).read_bytes()
        if (sha256(raw).hexdigest() != row['snapshot_sha256']
                or strip(raw, row['mode']) != raw.replace(b'\r\n', b'\n')):
            raise ValueError('Only reviewed, stripped OSM snapshots can be published.')
        entries['stops/' + name] = raw
    with ZipFile(output / 'GeoSynapse-GIS.zip', 'w') as archive:
        for name, content in sorted(entries.items()):
            # Avoid including local filesystem timestamps and permissions.
            archive.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)
    (output / 'fieldwork.csv').write_bytes(sheet)


# Hashes pin the reviewed public releases. An incomplete run must never silently replace a model.
MEASUREMENTS = {
    '2b': '3e5d78ee5cf68c3135f026093d7e10a128d224e2ff967ceafcb68e90e73c4f38',
    '8b': 'f05d15a725c93dce11b29cf2aa34f9f3d03f825da08c92dbdebd78924d6a11eb',
}


def measurements():
    reports = []
    for size, expected in MEASUREMENTS.items():
        raw = (OPEN / f'commons-{size}.json').read_bytes().replace(b'\r\n', b'\n')
        if sha256(raw).hexdigest() != expected:
            raise ValueError('Public model measurements changed. Review the new run before publication.')
        reports.append(json.loads(raw))
    return reports


def public_views(reports):
    """Allow only numeric public view scores and recognized review flags onto the site."""
    audit = {}
    for report in reports:
        model = f"qwen3-vl:{report['size']}-instruct"
        rows = []
        for cell in report['results']:
            valid = cell['protocol_valid']
            flags = cell.get('quality_checks', {}).get('flags', [])
            if not isinstance(flags, list) or any(
                f not in ('uniform_all_indices', 'repeated_reason', 'check_language') for f in flags
            ):
                raise ValueError('Unexpected response flags.')
            tokens = cell['tokens']['completion_tokens']
            if type(tokens) is not int or not 0 <= tokens <= 2600:
                raise ValueError('Invalid token count.')
            rows.append(dict(view=cell['view'], level=cell['level'], valid=valid, tokens=tokens,
                             flags=flags if valid else [],
                             scores={k: cell['scores'][k] for k in KEYS} if valid else None))
        audit[model] = rows
    return audit


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    city = json.loads((PUBLIC / 'city.json').read_bytes())
    lon, lat = city['origin']
    meters = math.pi*6371000/180

    def point(pair):
        return [round((pair[0]-lon)*meters*math.cos(math.radians(lat)), 3), round((pair[1]-lat)*meters, 3)]

    files, html = documents()
    # Screen-space geometry belongs only in atlas.json. Preserve the audit summary verbatim.
    scenarios = [dict(row) for row in files['summary.json']['scenarios']]
    gates = [dict(name=f['properties']['name'], included=f['properties']['included'],
                  id=f['properties']['entrance'], pos=point(f['geometry']['coordinates']),
                  coord=f['geometry']['coordinates'],
                  distances=[f['properties'].get(f"walk_{s['radius_m']}m") for s in scenarios])
             for f in files['entrances.geojson']['features']]
    samples = []
    for f in files['targets.geojson']['features']:
        p = f['properties']
        samples.append(dict(id=p['target_id'], segment=p['segment_id'], crossing=p['crossing'],
                            pos=point(f['geometry']['coordinates']), coord=f['geometry']['coordinates'],
                            offset=(p['start_m']+p['end_m'])/2))
    for row in scenarios:
        features = files[f"walk-{row['radius_m']}m.geojson"]['features']
        row['paths'] = [dict(p=list(map(point, f['geometry']['coordinates'])), crossing=f['properties']['crossing'])
                        for f in features]
        row['samples'] = [s for s in samples if any(s['segment']==p['segment_id']
                          and p['start_m']<=s['offset']<=p['end_m'] for p in (f['properties'] for f in features))]
    stops = OPEN / 'stops'
    result = audit(stops / 'selected.csv', stops)
    with (stops/'selected.csv').open(encoding='utf-8-sig') as handle:
        rows = csv.DictReader(handle)
        if rows.fieldnames != list(COLUMNS):
            raise ValueError('Unexpected public station fields.')
        selected = {}
        for row in rows:
            if None in row or row['status'] != 'selected':
                raise ValueError('Only selected public stations can be published.')
            selected[row['candidate_id']] = row
    stations = [dict(name=s['name_fa'], mode=s['mode'], ways=s['walk_ways'],
                     lines=selected[s['candidate_id']]['lines'],
                     lat=float(selected[s['candidate_id']]['lat']), lon=float(selected[s['candidate_id']]['lon']))
                for s in result['candidates']]
    (output/'atlas.json').write_bytes(compact(dict(scenarios=scenarios, gates=gates, stations=stations)))
    reports = measurements()
    comparison = compare('commons', reports)
    (output/'comparison.json').write_bytes(compact(comparison))
    (output/'public-views.json').write_bytes(compact(public_views(reports)))
    names = {k:m['name_fa'] for k,m in INDICES_METADATA.items()}
    names['overall_quality'] = 'کیفیت کلی'
    (output/'names.json').write_bytes(compact(names))
    (output/'study.json').write_bytes(compact(study()))
    gis_archive(output, files, html, result)


if __name__ == '__main__':
    build(PUBLIC/'data')
