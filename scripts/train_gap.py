# SPDX-License-Identifier: MIT
"""Learn local OSM edge compatibility from withheld Tehran footway segments.

No labels for concrete condition or physical access are implied by OSM adjacency.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
SPLIT = 35.69
MARGIN = .002
PIN = '0633dc3b2c4351cea1558bc074ae10f17d5ea7b15988c9b7e0cb49ba9e4f8896'


def partition(points):
    lat = [p['lat'] for p in points]
    if min(lat) > SPLIT + MARGIN:
        return 'train'
    if max(lat) < SPLIT - MARGIN:
        return 'test'
    return None


def vector(a, b):
    return (b['lon'] - a['lon']) * 90500, (b['lat'] - a['lat']) * 111000


def unit(xy):
    d = math.hypot(*xy)
    if not d:
        return None
    return xy[0] / d, xy[1] / d


def tangent(points, at, step):
    for j in range(at + step, len(points) if step == 1 else -1, step):
        v = vector(points[j], points[at])
        if math.hypot(*v) >= 4 or (j in (0, len(points)-1) and math.hypot(*v) >= 2):
            return unit(v)
    return None


def angle(u, v):
    return math.degrees(math.acos(max(-1, min(1, u[0]*v[0] + u[1]*v[1]))))


def features(a, b, incoming, outgoing):
    delta = vector(a, b)
    d = math.hypot(*delta)
    if not (2 <= d <= 18) or not incoming or not outgoing:
        return None
    u = unit(delta)
    first = angle(incoming, u)
    second = angle(outgoing, (-u[0], -u[1]))
    if max(first, second) > 60:
        return None
    return [d/18, min(first, second)/60, max(first, second)/60,
            angle(incoming, (-outgoing[0], -outgoing[1]))/120]


def samples(ways, split):
    # Only use isolated, unambiguous nodes. Both tangents point toward a
    # potential edge and never include the hidden segment itself.
    counts = Counter(n for w in ways for n in w['nodes'])
    ends = []
    for w in ways:
        p, nodes, t = w['geometry'], w['nodes'], w['tags']
        if (t.get('highway') != 'footway' or t.get('footway','sidewalk') != 'sidewalk'
                or t.get('area','no') != 'no' or nodes[0] == nodes[-1] or partition(p) != split
                or t.get('access','yes') not in ('yes','permissive','designated')
                or t.get('foot','yes') not in ('yes','permissive','designated')
                or any(t.get(k,'no') != 'no' for k in ('indoor','tunnel','bridge','construction'))):
            continue
        for i, pt in enumerate(p):
            if counts[nodes[i]] != 1:
                continue
            tangents = [tangent(p,i,k) for k in (-1,1)]
            if any(tangents):
                ends.append((w['id'], i, pt, tangents))
    pts = [vector({'lat':35.7,'lon':51.4}, row[2]) for row in ends]
    pairs = cKDTree(pts).query_pairs(18, output_type='ndarray')
    rows = []
    for i, j in sorted(map(tuple, pairs)):
        sid, x, a, ta = ends[i]
        tid, y, b, tb = ends[j]
        if sid == tid:
            # Mask one real OSM edge. Never use its direction as an input tangent.
            if y != x + 1:
                continue
            vec = features(a,b,ta[0],tb[1])
        else:
            options = [v for left in ta for right in tb if (v := features(a,b,left,right))]
            vec = min(options, key=lambda f: (f[2],f[1])) if options else None
        if vec:
            rows.append([*vec, int(sid == tid)])
    return np.asarray(rows)


def train(rows):
    # Class-balanced logistic regression. Use fixed regularization and threshold.
    x = np.column_stack((np.ones(len(rows)), rows[:,:-1]))
    y = rows[:,-1]
    weights = len(y) / (2 * np.bincount(y.astype(int))[y.astype(int)])
    def objective(beta):
        logits = x @ beta
        loss = np.dot(weights, np.logaddexp(0, logits) - y*logits)
        return loss + .5*np.sum(beta[1:]**2)
    fit = minimize(objective, np.zeros(x.shape[1]), method='L-BFGS-B')
    if not fit.success:
        raise ValueError(fit.message)
    return fit.x.round(7)


def report(rows, beta):
    pred = rows[:,:-1] @ beta[1:] + beta[0] >= 0
    y = rows[:,-1].astype(bool)
    tp, fp, fn, tn = [int(np.sum(k)) for k in (pred & y,pred & ~y,~pred & y,~pred & ~y)]
    div = lambda a,b: round(a/b,5) if b else None
    return dict(n=len(rows), tp=tp,fp=fp,fn=fn,tn=tn,precision=div(tp,tp+fp),recall=div(tp,tp+fn),
                f1=div(2*tp,2*tp+fn+fp),specificity=div(tn,tn+fp))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf',type=Path)
    parser.add_argument('--cached-network',type=Path,help='Internal full export from the matching pinned extract')
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    with args.pbf.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != PIN:
            raise ValueError('Different map. Review provenance and define a new model version.')
    if args.cached_network:
        network = args.cached_network.read_bytes()
    else:
        from tempfile import TemporaryDirectory
        from scripts.tehran_map import boundaries, extract
        with TemporaryDirectory() as tmp:
            city, districts = boundaries(args.pbf)
            extract(args.pbf,city,districts,Path(tmp),Path(tmp))
            network = (Path(tmp) / 'network.json').read_bytes()
    if hashlib.sha256(network).hexdigest() != 'd59f4cf2605f020ac16febff0f659082502a33c282812b2520601b411c3fe6b9':
        raise ValueError('Network does not match pinned extract')
    ways = json.loads(network)
    train_set = samples(ways,'train')
    test_set = samples(ways,'test')
    beta = train(train_set)
    result = dict(version='tehran-link-v1',source=PIN,network=hashlib.sha256(network).hexdigest(),
                  split=SPLIT,margin=MARGIN,weights=beta.tolist(), train=report(train_set,beta),
                  test=report(test_set,beta))
    with args.out.open('x',encoding='utf-8') as output:
        output.write('// SPDX-License-Identifier: MIT\n// Generated by python -m scripts.train_gap\n')
        output.write('export const linkModel = ' + json.dumps(result,indent=2) + ' as const\n')
    print(result)


if __name__ == '__main__':
    main()
