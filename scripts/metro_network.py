# SPDX-License-Identifier: MIT
"""Extract reviewed Tehran Metro stop sequences and tracks from a Geofabrik Iran PBF."""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from math import hypot
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CREDIT = '© OpenStreetMap contributors · ODbL 1.0 · https://www.openstreetmap.org/copyright'

# Forward and reverse route relations, plus the reviewed number of stop positions.
# Line 5 includes the Golshahr–Hashtgerd service in the same pair of relations.
ROUTES = {
    '1': (19967673, 7735255, 29),
    '2': (2431321, 7832324, 22),
    '3': (5366249, 7770933, 25),
    '4': (7705668, 443307, 20),
    '5': (7735261, 443301, 13),
    '6': (5697303, 9468295, 26),
    '7': (7429356, 7705643, 22),
    '1P': (6151834, 7832313, 4),
    '4A': (7683584, 7726963, 3),
}
BRANCHES = {'1P': 'فرودگاه امام و پرند', '4A': 'فرودگاه مهرآباد', '5H': 'هشتگرد'}
COLORS = ['#ff5047', '#548aff', '#20c8f4', '#ffda28', '#26c879', '#ff71aa', '#b381ff']
STOP_ROLES = {'stop', 'stop_entry_only', 'stop_exit_only'}


def active(tags):
    return not any(tags.get(key, 'no') != 'no' for key in
                   ('construction', 'proposed', 'disused', 'abandoned', 'inactive'))


def members(line, tags, items):
    mode = 'train' if line == '5' else 'subway'
    if (tags.get('network') != 'متروی تهران' or tags.get('type') != 'route'
            or tags.get('route') != mode or tags.get('ref') != line[0] or not active(tags)):
        raise ValueError(f'Review route for {line}')
    stops = [ref for kind, role, ref in items if kind == 'n' and role in STOP_ROLES]
    tracks = [ref for kind, role, ref in items if kind == 'w' and role == '']
    if len(stops) != ROUTES[line][2] or len(set(stops)) != len(stops) or not tracks:
        raise ValueError(f'Review changed stop pattern for {line}')
    return stops, tracks


def chain(parts, stops):
    """Join only shared OSM end nodes, then trim sidings beyond the passenger terminals."""
    edges = defaultdict(list)
    for i, part in enumerate(parts):
        if len(part) < 2 or part[0] == part[-1]:
            raise ValueError('Degenerate track')
        edges[part[0]].append(i)
        edges[part[-1]].append(i)
    ends = [n for n, ids in edges.items() if len(ids) == 1]
    if len(ends) != 2 or any(len(ids) > 2 for ids in edges.values()):
        raise ValueError('Branched or disconnected track')
    path, used = [ends[0]], set()
    while path[-1] != ends[1]:
        edge = next(i for i in edges[path[-1]] if i not in used)
        used.add(edge)
        part = parts[edge]
        path.extend(part[1:] if path[-1] == part[0] else part[-2::-1])
    if len(used) != len(parts) or len(set(path)) != len(path):
        raise ValueError('Disconnected or self-intersecting track')
    indices = {n: i for i, n in enumerate(path)}
    if not all(n in indices for n in stops):
        raise ValueError('Stop missing from track')
    order = [indices[n] for n in stops]
    if order == sorted(order, reverse=True):
        return path[order[-1]:order[0]+1][::-1]
    if order != sorted(order):
        raise ValueError('Stop order disagrees with geometry')
    return path[order[0]:order[-1]+1]


def read_pbf(filename):
    import osmium as osm  # Optional, required only for extraction.
    refs = {r: key for key, (a, b, _) in ROUTES.items() for r in (a, b)}
    source = osm.FileProcessor(filename, osm.osm.RELATION)
    timestamp = source.header.get('osmosis_replication_timestamp')
    stamp = datetime.fromisoformat(timestamp)
    if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
        raise ValueError('Invalid OSM replication timestamp')
    routes = {}
    for row in source.with_filter(osm.filter.IdFilter(set(refs))):
        routes[row.id] = members(refs[row.id], dict(row.tags),
                                 [(m.type, m.role, m.ref) for m in row.members])
    if routes.keys() != refs.keys():
        raise ValueError('Missing Tehran Metro route')
    # Resolve just the few thousand vertices from the selected lines.
    tracks = {}
    track_ids = {i for _, ids in routes.values() for i in ids}
    for w in osm.FileProcessor(filename, osm.osm.WAY).with_filter(osm.filter.IdFilter(track_ids)):
        if w.tags.get('railway') not in {'rail', 'subway', 'light_rail'} or not active(w.tags):
            raise ValueError(f'Review inactive track {w.id}')
        tracks[w.id] = [n.ref for n in w.nodes]
    if tracks.keys() != track_ids:
        raise ValueError('Missing track geometry')
    stops = {n for ids, _ in routes.values() for n in ids}
    node_ids = {n for ids in tracks.values() for n in ids} | stops
    positions, labels = {}, {}
    for n in osm.FileProcessor(filename, osm.osm.NODE).with_filter(osm.filter.IdFilter(node_ids)):
        if not (50.5 < n.lon < 51.8 and 35.2 < n.lat < 36.2):
            raise ValueError(f'Out-of-region point {n.id}')
        positions[n.id] = (n.lon, n.lat)
        if n.id in stops:
            name = n.tags.get('name:fa') or n.tags.get('name')
            if not name or n.tags.get('public_transport') != 'stop_position' or not active(n.tags):
                raise ValueError(f'Review stop {n.id}')
            labels[n.id] = name.removeprefix('ایستگاه مترو ').strip()
    if positions.keys() != node_ids:
        raise ValueError('Missing metro node')
    return timestamp, routes, tracks, positions, labels


def line_data(key, stops, paths, positions, labels):
    number = int(key[0])
    name = BRANCHES.get(key, 'خط ' + '۰۱۲۳۴۵۶۷۸۹'[number])
    route = '5' if key == '5H' else key
    stations = [dict(name=labels[n], lon=positions[n][0], lat=positions[n][1]) for n in stops]
    if any(';' in item['name'] for item in stations):
        raise ValueError('Review ambiguous station label')
    geometry = []
    for path in paths:
        vertices = [positions[n] for n in path]
        if vertices not in geometry:
            geometry.append(vertices)
    return dict(id=key, name=name, color=COLORS[number-1], relations=ROUTES[route][:2],
                paths=geometry, stations=stations)


def extract(filename):
    timestamp, routes, tracks, positions, labels = read_pbf(filename)
    lines = {}
    for key, (outbound, inbound, _) in ROUTES.items():
        directions = []
        for rid in (outbound, inbound):
            ids, ways = routes[rid]
            directions.append(chain([tracks[w] for w in ways], ids))
        forward, reverse = routes[outbound][0], routes[inbound][0][::-1]
        directions[1].reverse()
        for a, b in zip(forward, reverse, strict=True):
            x, y = positions[a]
            u, v = positions[b]
            if hypot((x-u)*90_400, (y-v)*111_000) > 150:
                raise ValueError(f'Unmatched platforms in {key}')
        if key == '5':
            split = [i for i, n in enumerate(forward) if labels[n] == 'گلشهر']
            if split != [10] or labels[reverse[10]] != 'گلشهر':
                raise ValueError('Review Golshahr connection')
            cuts = [path.index(ids[10]) for path, ids in zip(directions, (forward, reverse))]
            branch = [path[i:] for path, i in zip(directions, cuts)]
            lines['5H'] = line_data('5H', forward[10:], branch, positions, labels)
            directions = [path[:i+1] for path, i in zip(directions, cuts)]
            forward = forward[:11]
        lines[key] = line_data(key, forward, directions, positions, labels)
    return dict(timestamp=timestamp, attribution=CREDIT, lines=[lines[k] for k in (*ROUTES, '5H')])


def refresh(pbf, reviewed):
    """Require the reviewed service structure before accepting new track geometry."""
    def schema(data):
        return [(line['id'], tuple(st['name'] for st in line['stations'])) for line in data['lines']]
    try:
        current = extract(pbf)
        if (schema(current) != schema(reviewed) or
                datetime.fromisoformat(current['timestamp']) < datetime.fromisoformat(reviewed['timestamp']) or
                len(json.dumps(current, ensure_ascii=False).encode()) > 250_000):
            raise ValueError('Review changes in Metro services or timestamp')
    except ValueError as exc:
        print('Keeping dated Metro snapshot pending review:', exc, flush=True)
        return reviewed
    return current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/open-data/metro.json')
    args = parser.parse_args()
    data = extract(args.pbf)
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n'
    if len(payload.encode()) > 250_000:
        raise ValueError('Review changed size of metro layer')
    args.output.write_text(payload, encoding='utf-8')
    for line in data['lines']:
        print(line['id'], len(line['stations']), [len(p) for p in line['paths']])


if __name__ == '__main__':
    main()
