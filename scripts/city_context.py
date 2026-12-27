# SPDX-License-Identifier: MIT
"""Build the public, display-only Teatr-e Shahr geometry from a pinned OSM extract."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

ORIGIN = 51.4052694, 35.7012551
HALF = 375
SOURCE = 'https://api.openstreetmap.org/api/0.6/map?bbox=51.40095,35.6976,51.4098,35.7049'
RAW_SHA = '8497fac4aa2d507bc051856a4e73b05dfdb102df4c5916287a09aefad40f370b'
ROAD_CLASSES = ('primary', 'secondary', 'tertiary', 'residential', 'service', 'busway', 'footway')


def project(lon, lat):
    unit = math.pi * 6371000 / 180
    return ((lon - ORIGIN[0]) * unit * math.cos(math.radians(ORIGIN[1])), (lat - ORIGIN[1]) * unit)


def height(tags, area):
    """Prefer recorded metres, then recorded floors. Remaining values are illustrative."""
    if 'height' in tags:
        return float(tags['height']), 'height'
    if 'building:levels' in tags:
        return round(float(tags['building:levels']) * 3.2, 1), 'levels'
    use = tags['building']
    if use in ('transportation', 'roof') or area < 80:
        return 3, 'illustrative'
    if use in ('apartments', 'office', 'commercial'):
        return 15 if area > 200 else 12, 'illustrative'
    if use in ('hospital', 'college', 'university'):
        return 13, 'illustrative'
    return 6 if area < 160 else 9 if area < 450 else 12, 'illustrative'


def coordinates(coords):
    points = []
    for x, y in coords:
        pt = [round(x, 1), round(y, 1)]
        if not points or points[-1] != pt:
            points.append(pt)
    return points


def polygons(geom):
    """Emit open, counter-clockwise rings on a 10 cm grid."""
    from shapely import get_parts, set_precision
    from shapely.geometry.polygon import orient

    for shape in get_parts(set_precision(geom, 0.1)):
        if shape.geom_type == 'Polygon' and shape.area >= 1:
            if shape.interiors:
                raise ValueError('Review polygon holes before exporting this snapshot.')
            yield coordinates(orient(shape, sign=1).exterior.coords[:-1])


def build(snapshot):
    raw = snapshot.read_bytes()
    if sha256(raw).hexdigest() != RAW_SHA:
        raise ValueError('This generator targets the reviewed 2026-12-27 OSM snapshot.')
    # Optional, generation-only dependency. No dependency in the browser or API.
    from shapely.geometry import LineString, Polygon, box
    from shapely.ops import polygonize, unary_union
    from shapely import get_parts

    root = ET.fromstring(raw)
    nodes = {n.get('id'): project(float(n.get('lon')), float(n.get('lat'))) for n in root.findall('node')}
    frame = box(-HALF, -HALF, HALF, HALF)
    result = dict(version=1, origin=list(ORIGIN), halfExtent=HALF,
                  attribution='© OpenStreetMap contributors', copyright='https://www.openstreetmap.org/copyright',
                  license='ODbL-1.0', retrieved='2026-12-27', source=SOURCE, sha256=RAW_SHA,
                  buildings=[], roads=[], parks=[], water=[], treeRows=[], plazas=[], blocks=[])
    streets = [frame.boundary]
    for way in sorted(root.findall('way'), key=lambda w: int(w.get('id'))):
        t = {tag.get('k'): tag.get('v') for tag in way.findall('tag')}
        points = [nodes[n.get('ref')] for n in way.findall('nd')]
        if t.get('tunnel') == 'yes' or '-' in t.get('layer', '') or t.get('indoor') == 'yes':
            continue
        if t.get('area') == 'yes' or t.get('building') or t.get('natural') == 'water' or (
                t.get('leisure') == 'park' or t.get('landuse') == 'forest'):
            layer = None
            if t.get('building'):
                layer = 'buildings'
            elif t.get('natural') == 'water':
                layer = 'water'
            elif t.get('highway') == 'pedestrian':
                layer = 'plazas'
            elif t.get('leisure') == 'park' or t.get('landuse') == 'forest':
                layer = 'parks'
            if not layer or points[0] != points[-1]:
                continue
            polygon = Polygon(points)
            if not polygon.is_valid:
                raise ValueError('Review invalid area geometry.')
            for ring in polygons(polygon.intersection(frame)):
                if layer == 'buildings':
                    h, source = height(t, polygon.area)
                    result[layer].append(dict(p=ring, h=h, s=source))
                else:
                    result[layer].append(ring)
            continue
        road = t.get('highway')
        kind = {'primary_link': 'primary', 'steps': 'footway'}.get(road, road)
        trees = t.get('natural') == 'tree_row'
        if not trees and (kind not in ROAD_CLASSES or t.get('access') == 'private'):
            continue
        for line in get_parts(LineString(points).intersection(frame)):
            if line.geom_type != 'LineString' or line.length < 0.5:
                continue
            path = coordinates(line.coords)
            if trees:
                result['treeRows'].append(path)
            else:
                result['roads'].append(dict(kind=kind, p=path))
                if kind not in ('busway', 'footway'):
                    streets.append(line)

    # Derived faces provide a subtle ground tint, not cadastral boundaries.
    # Trim edges so adjoining ground patches leave space for the road strokes.
    for face in polygonize(unary_union(streets)):
        if face.area > 350:
            for ring in polygons(face.buffer(-2, join_style='mitre').simplify(0.4)):
                result['blocks'].append(ring)
    result['blocks'].sort()
    return result


def serialize(city):
    return (json.dumps(city, separators=(',', ':'), ensure_ascii=False, allow_nan=False) + '\n').encode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    data = serialize(build(args.snapshot))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as handle:
        handle.write(data)
