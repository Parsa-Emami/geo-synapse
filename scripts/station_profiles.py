# SPDX-License-Identifier: MIT
"""Measure the geometry of audited stop snapshots. Access restrictions were stripped."""
from collections import defaultdict
from hashlib import sha256
from heapq import heappop, heappush
from itertools import pairwise
import json
from math import inf
from pathlib import Path
from xml.etree import ElementTree as ET

from app.services.sampling_service import haversine_distance
from app.services.stop_audit import _tags, audit

STOPS = Path(__file__).resolve().parents[1] / 'docs/open-data/stops'


def clip(a, b, bbox):
    """Parameter interval inside a lon/lat rectangle for an OSM leg given in lat/lon."""
    west, south, east, north = bbox
    start, end = 0., 1.
    for x, y, low, high in zip(a, b, (south, west), (north, east)):
        if x == y:
            if not low <= x <= high:
                return None
            continue
        lo, hi = sorted(((low - x) / (y - x), (high - x) / (y - x)))
        start, end = max(start, lo), min(end, hi)
        if start >= end:
            return None
    return start, end


def geometry(root, bbox):
    west, south, east, north = bbox
    nodes = {n.attrib['id']: (float(n.attrib['lat']), float(n.attrib['lon']))
             for n in root.findall('node') if n.get('visible') != 'false'}
    seen, boundary, edges = set(), set(), []
    for way in root.findall('way'):
        tags = _tags(way)
        refs = [n.attrib['ref'] for n in way.findall('nd')]
        if (tags.get('highway') not in ('footway', 'steps', 'pedestrian') or tags.get('area') == 'yes'
                or way.get('visible') == 'false' or len(refs) < 2 or refs[0] == refs[-1]):
            continue
        for u, v in pairwise(refs):
            pair = tuple(sorted((u, v)))
            if pair in seen:
                continue
            seen.add(pair)
            a, b = nodes[u], nodes[v]
            span = clip(a, b, bbox)
            if span is None or a == b:
                continue
            ids, points = [], []
            for i, (ref, t) in enumerate(zip((u, v), span)):
                # An artificial endpoint belongs only to this leg. Never connect
                # separate clipped legs via a common node outside the rectangle.
                node = ref if t == i else f'cut:{u}:{v}:{i}'
                lat, lon = nodes[ref] if t == i else tuple(x + t * (y - x) for x, y in zip(a, b))
                if t != i or lat in (south, north) or lon in (west, east):
                    boundary.add(node)
                ids.append(node)
                points.append((lat, lon))
            edges.append((*ids, haversine_distance(*points[0], *points[1])))
    return edges, boundary


def anchors(evidence):
    if evidence['mode'] == 'metro':
        return {r['node_id'] for r in evidence['entrances'] if r['explicit_entrance'] and r['walk_way_ids']}
    return {r['platforms'][0]['node_id'] for r in evidence['platform_checks']
            if r['state'] == 'corroborated' and r['platforms'][0]['walk_way_ids']}


def measure(station, edges, boundary, candidates):
    adjacency = defaultdict(list)
    for u, v, length in edges:
        adjacency[u].append((v, length))
        adjacency[v].append((u, length))
    starts = sorted(candidates.intersection(adjacency))
    distances = dict.fromkeys(adjacency, inf)
    queue = []
    for root in starts:
        distances[root] = 0.
        heappush(queue, (0., root))
    while queue:
        current, node = heappop(queue)
        if current != distances[node]:
            continue
        for neighbor, length in adjacency[node]:
            cost = current + length
            if cost < distances[neighbor]:
                distances[neighbor] = cost
                heappush(queue, (cost, neighbor))

    flags = ['clipped_at_bounds'] if boundary else []
    if not starts:
        flags.append('no_linked_anchor')
    result = dict(station=station, mapped_m=round(sum(d for _, _, d in edges), 1),
                  anchor_ids=starts, anchor_count=len(starts), flags=flags)
    for radius in (100, 200):
        # Union the reachable portions from each end. A shared section counts once.
        total = sum(min(d, max(0, radius - distances[u]) + max(0, radius - distances[v]))
                    for u, v, d in edges)
        result[f'reachable_{radius}m'] = round(total, 1) if starts else None
        if any(distances[node] <= radius for node in boundary):
            flags.append(f'boundary_within_{radius}m')
    return result


def profile(row, raw):
    if sha256(raw).hexdigest() != row['snapshot_sha256']:
        raise ValueError('Stop snapshot changed after the source audit.')
    edges, boundary = geometry(ET.fromstring(raw), row['bbox'])
    return measure(row['candidate_id'], edges, boundary, anchors(row))


def profiles(directory=STOPS):
    result = audit(directory / 'selected.csv', directory)
    return [profile(row, (directory / (row['candidate_id'] + '.osm')).read_bytes())
            for row in result['candidates']]


if __name__ == '__main__':
    print(json.dumps(profiles(), indent=2, allow_nan=False))
