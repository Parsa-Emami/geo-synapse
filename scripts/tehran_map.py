# SPDX-License-Identifier: MIT
"""Produce a self-hosted Tehran basemap and a separate OSM screening layer."""
import argparse
import hashlib
import json
import subprocess
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import osmium as osm
import shapely as geo

from scripts.metro_network import refresh

ROOT = Path(__file__).resolve().parents[1]
CITY = 6663864
DISTRICTS = (6728830, 6728896, 6728897, 6728863, 6729507, 6729037, 6729036,
             6729035, 6729508, 6729501, 6729111, 6729112, 6729034, 6729033,
             6729032, 6729110, 6729502, 6729503, 6729109, 6729031, 6729505, 6729506)
TILE = 3000  # metres in the local equirectangular display projection
WALK = {'footway', 'pedestrian', 'path', 'steps', 'cycleway', 'bridleway'}
ROADS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'living_street',
         'residential', 'unclassified', 'service', 'road', 'track', 'busway'}
CREDIT = '© OpenStreetMap contributors · ODbL 1.0 · https://www.openstreetmap.org/copyright'


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False),
                    encoding='utf-8')


def project(lon, lat):
    return (lon - 51) * 90400, (36 - lat) * 111000


def points(coords):
    return [round(v * 10) for xy in coords for v in project(*xy)]


def boundaries(pbf):
    """Validate the OSM subarea membership and assemble full rings before screening."""
    ids = (CITY, *DISTRICTS)
    segments = {}
    for rel in osm.FileProcessor(pbf, osm.osm.RELATION).with_filter(osm.filter.IdFilter(ids)):
        if rel.id == CITY:
            if set(DISTRICTS) != {m.ref for m in rel.members if m.type == 'r' and m.role == 'subarea'}:
                raise ValueError('Review changed Tehran district membership')
        if any(m.role == 'inner' for m in rel.members):
            raise ValueError('Review changed administrative geometry')
        segments[rel.id] = [m.ref for m in rel.members if m.role == 'outer' and m.type == 'w']
    refs = {ref for group in segments.values() for ref in group}
    ways = {}
    source = osm.FileProcessor(pbf, osm.osm.NODE | osm.osm.WAY).with_locations()
    for w in source.with_filter(osm.filter.EntityFilter(osm.osm.WAY)).with_filter(osm.filter.IdFilter(refs)):
        ways[w.id] = [(n.lon, n.lat) for n in w.nodes]
    shapes = []
    for rel in ids:
        ring = geo.line_merge(geo.MultiLineString([ways[i] for i in segments[rel]]))
        if not geo.is_ring(ring):
            raise ValueError(f'Open or non-simple boundary {rel}')
        shapes.append(geo.Polygon(ring))
    city, *districts = shapes
    merged = geo.union_all(districts)
    if (city.symmetric_difference(merged).area + sum(p.area for p in districts) - merged.area
            > 0.0001 * city.area):
        raise ValueError('District coverage mismatch')
    for shape in shapes:
        geo.prepare(shape)
    return city, districts


def style(tags):
    road = tags.get('highway', '')
    if road in WALK:
        if road in ('cycleway', 'bridleway') and tags.get('foot') not in ('yes', 'designated'):
            return 'minor'
        return 'sidewalk' if tags.get('footway') == 'sidewalk' else 'walk'
    base = road.removesuffix('_link')
    if base in ROADS:
        if base in {'motorway', 'trunk'}:
            return 'express'
        if base in {'primary', 'secondary', 'tertiary'}:
            return 'avenue'
        return 'minor' if base in {'service', 'track'} else 'street'
    if tags.get('natural') == 'water' or tags.get('waterway') in ('river', 'canal', 'stream'):
        return 'water'
    if tags.get('leisure') in ('park', 'garden') or tags.get('landuse') in ('forest', 'grass'):
        return 'park'
    return None


def tile_keys(coords):
    xs, ys = coords[::2], coords[1::2]
    for x in range(min(xs) // (TILE * 10), max(xs) // (TILE * 10) + 1):
        for y in range(min(ys) // (TILE * 10), max(ys) // (TILE * 10) + 1):
            yield f'{x}-{y}'


def extract(pbf, city, districts, folder, work):
    shapes = defaultdict(list)
    overview, labels, network = [], [], []
    counts = defaultdict(int)
    roads = {}
    extent = city.buffer(.002)
    geo.prepare(extent)
    west, south, east, north = extent.bounds
    data = osm.FileProcessor(pbf, osm.osm.NODE | osm.osm.WAY).with_locations()
    source = data.with_filter(osm.filter.KeyFilter('highway', 'leisure', 'natural', 'waterway',
                                                   'landuse', 'place', 'railway'))
    for feature in source:
        if feature.is_node():
            if not (west <= feature.lon <= east and south <= feature.lat <= north):
                continue
            if not geo.intersects_xy(city, feature.lon, feature.lat):
                continue
            label = feature.tags.get('name:fa') or feature.tags.get('name')
            if not label:
                continue
            if feature.tags.get('place') in ('neighbourhood', 'suburb', 'quarter'):
                kind = 'place'
            elif feature.tags.get('railway') == 'station' and feature.tags.get('station') == 'subway':
                kind = 'metro'
            else:
                continue
            labels.append([kind, label[:80], feature.lon, feature.lat])
            continue
        w = feature
        if len(w.nodes) < 2:
            continue
        first = w.nodes[0]
        if not first.location.valid():
            continue
        if not (west - .1 <= first.lon <= east + .1 and south - .1 <= first.lat <= north + .1) and not any(
                n.location.valid() and west <= n.lon <= east and south <= n.lat <= north for n in w.nodes):
            continue
        tags = dict(w.tags)
        kind = style(tags)
        # Include crossing streets even if they have no sidewalk tags. They
        # can disprove a proposed gap but cannot establish sidewalk absence.
        screen = 'highway' in tags
        if not kind and not screen:
            continue
        path = [(n.lon, n.lat) for n in w.nodes]
        line = geo.LineString(path)
        if not extent.intersects(line):
            continue
        if screen:
            network.append(dict(id=w.id, tags=tags, nodes=[n.ref for n in w.nodes],
                                geometry=[dict(lon=x, lat=y) for x, y in path]))
        if not kind or not city.intersects(line):
            continue
        if kind == 'park' and not line.is_closed:
            continue
        counts[kind] += 1
        name = (tags.get('name:fa') or tags.get('name') or '')[:80]
        coords = points(path)
        if kind == 'water' and line.is_closed:
            kind = 'lake'
        if name and kind in ('express', 'avenue', 'street') and len(name) >= 3:
            # One search anchor per name per grid cell, including long streets.
            lon, lat = path[len(path)//2]
            if geo.intersects_xy(city, lon, lat):
                x, y = project(lon, lat)
                roads.setdefault((name, int(x // TILE), int(y // TILE)), [name, lon, lat])
        item = [kind, name, coords]
        for key in tile_keys(coords):
            shapes[key].append(item)
        if kind in ('avenue', 'express', 'lake', 'park', 'water') and line.length >= .0007:
            overview.append([kind, '', points(line.simplify(.00012).coords)])
    write(work / 'network.json', network)
    print('Ways for topology', len(network), 'layers', dict(counts), 'labels', len(labels), flush=True)
    if len(network) < 1000 or counts['street'] < 10000:
        raise ValueError('Incomplete road network')
    write(folder / 'overview.json', overview)
    write(folder / 'streets.json', list(roads.values()))
    for key, items in shapes.items():
        write(folder / f'{key}.json', items)
    return dict(layers=dict(counts), labels=labels, tiles=sorted(shapes), tileSize=TILE,
                districts=[dict(number=i+1, relation=DISTRICTS[i], ring=points(p.exterior.coords),
                                center=list(p.representative_point().coords[0])) for i, p in enumerate(districts)],
                ring=points(city.exterior.coords), networkWays=len(network))


def finalize(pbf, districts, folder, work, info):
    timestamp = osm.FileProcessor(pbf, osm.osm.RELATION).header.get('osmosis_replication_timestamp')
    as_of = datetime.fromisoformat(timestamp)
    if as_of.tzinfo is None or as_of > datetime.now(timezone.utc):
        raise ValueError('Missing or future OSM timestamp')
    with pbf.open('rb') as handle:
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    output = work / 'candidates.json'
    subprocess.run(['node', '--experimental-strip-types', ROOT / 'web/screen.mjs',
                    work / 'network.json', output], check=True)
    candidates = []
    counts = defaultdict(int)
    for point in json.loads(output.read_bytes()):
        for i, poly in enumerate(districts, 1):
            if geo.intersects_xy(poly, point['lon'], point['lat']):
                candidates.append(dict(point, district=i))
                counts[point['kind']] += 1
                break
    print('Tehran', timestamp, digest, dict(counts), flush=True)
    write(folder / 'index.json', dict(info, timestamp=timestamp, sha256=digest,
                                      attribution=CREDIT, candidates=candidates))


def build(pbf, destination):
    if destination.exists():
        raise FileExistsError('Choose a new map directory')
    city, districts = boundaries(pbf)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        work = Path(tmp)
        folder = work / 'publish'
        folder.mkdir()
        info = extract(pbf, city, districts, folder, work)
        finalize(pbf, districts, folder, work, info)
        reviewed = json.loads((ROOT / 'docs/open-data/metro.json').read_bytes())
        write(folder / 'metro.json', refresh(pbf, reviewed))
        folder.rename(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf', type=Path, help='Geofabrik Iran .osm.pbf')
    parser.add_argument('--output', type=Path, default=ROOT / 'web/public/tehran')
    args = parser.parse_args()
    build(args.pbf, args.output)
