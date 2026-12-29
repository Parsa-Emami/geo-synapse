# SPDX-License-Identifier: MIT
"""Build the fixed local training, calibration and held-out image lists."""
import argparse
from collections import Counter
import hashlib
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from scripts import train_crack as masks

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / 'docs/open-data/tehran-cases.json'
TRAIN = {193098094, 157701821, 164557084, 147225934, 147823341, 130305188, 132609947, 132808146,
         132609944, 83261390, 201938493, 193097819, 178052570, 163709630, 164295625}
TUNE = {107722088, 107722058, 138552781, 174992875, 193076872, 181005322, 141580748}
TEST = {105829876, 89205306, 156481062, 145025761, 203148109, 203148111, 203148118,
        203148213, 203148876, 203148885, 203148897, 203148950}
# Visual weak labels fixed before running the benchmark. A useful amount of outdoor
# pedestrian paving is visible in the foreground. This says nothing about damage.
VISIBLE = {193098094, 157701821, 164557084, 147823341, 130305188, 132609947, 132808146, 132609944,
           83261390, 107722058, 107722088, 203148213, 203148876, 203148885, 203148950}
PROMPTS = {
    'pavement': 'Rate the evidence of visible outdoor sidewalk or paved pedestrian approach in the foreground, excluding roadway, train platforms, interior floors and flooded ground. Respond with a single digit from 0 (absent) to 9 (clearly visible).',
    'crack': 'Look for a visible irregular fracture in this surface. Ignore intentional joints, material edges and shadows. Rate the visual evidence of a crack. Respond with a single digit from 0 (absent) to 9 (clearly visible).',
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def raster(image):
    image = image.convert('RGB')
    image.thumbnail((320, 320), Image.Resampling.LANCZOS)
    # No file metadata, paths, labels, or provenance in the model input.
    output = BytesIO()
    Image.frombytes('RGB', image.size, image.tobytes()).save(output, format='PNG')
    return output.getvalue()


def windows(mask, edge=160):
    if min(mask.shape) < edge:
        raise ValueError('Small source')
    integral = np.pad(mask, ((1, 0), (1, 0))).cumsum(0, dtype=np.int64).cumsum(1)
    return (integral[edge:, edge:] - integral[:-edge, edge:] -
            integral[edge:, :-edge] + integral[:-edge, :-edge])


def crack_cases(path):
    """One patch per independent source image, stratified inside the existing group splits."""
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != masks.ARCHIVE_SHA:
            raise ValueError('Unrecognized crack source')
    results = []
    with ZipFile(path) as archive:
        names = sorted(p.split('/')[-1] for p in archive.namelist()
                       if p.startswith(masks.ROOT + 'img/') and p.endswith('.jpg'))
        for split, size in [('train', 40), ('tune', 10), ('test', 20)]:
            subset = [n for n in names if masks.split_for(n) == split]
            if len(subset) != size:
                raise ValueError('Unexpected split size')
            options = []
            for name in subset:
                im, labels = masks.decode_pair(archive, name)
                sums = windows(labels.reshape(im.height, im.width))
                options.append((name, sums.min() == 0))
            # Zero-mask patches selected from a reproducibly shuffled pool. No image
            # contributes both a positive and a negative or crosses a split.
            eligible = sorted((n for n, ok in options if ok), key=lambda n: digest(n.encode()))
            negatives = set(eligible[:size//2])
            if len(negatives) != size//2:
                raise ValueError('Not enough unannotated windows')
            for name in subset:
                im, labels = masks.decode_pair(archive, name)
                sums = windows(labels.reshape(im.height, im.width))
                positive = name not in negatives
                valid = np.flatnonzero(sums >= 96 if positive else sums == 0)
                if not len(valid):
                    raise ValueError('No eligible patch for ' + name)
                pos = valid[int(digest(name.encode()), 16) % len(valid)]
                y, x = np.unravel_index(pos, sums.shape)
                results.append(dict(id='c'+str(names.index(name)), image=name, split=split,
                                    label=int(positive), xy=[int(x),int(y)], annotated=int(sums[y,x]),
                                    pixels=digest(im.crop((x,y,x+160,y+160)).convert('RGB').tobytes())))
    return results


def inputs(task, cases, archive=None):
    def verify(row, im):
        if digest(im.convert('RGB').tobytes()) != row['pixels']:
            raise ValueError('Input has changed: ' + row['id'])
        return row, raster(im)
    if task == 'pavement':
        for row in cases[task]:
            with Image.open(ROOT / 'web/public/evidence' / row['image'], formats=['WEBP']) as im:
                yield verify(row, im)
    else:
        with archive.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != masks.ARCHIVE_SHA:
                raise ValueError('Unexpected archive')
        with ZipFile(archive) as data:
            for row in cases[task]:
                im, _ = masks.decode_pair(data, row['image'])
                x, y = row['xy']
                yield verify(row, im.crop((x,y,x+160,y+160)))


def build(path):
    streets = []
    for split, ids in [('train', TRAIN), ('tune', TUNE), ('test', TEST)]:
        for code in sorted(ids):
            name = f'{code}.webp'
            with Image.open(ROOT/'web/public/evidence'/name) as im:
                streets.append(dict(id='t'+str(code), image=name, split=split, label=int(code in VISIBLE),
                                    pixels=digest(im.convert('RGB').tobytes())))
    return dict(schema='tehran-cases-v1', pavement=streets, crack=crack_cases(path))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    options = parser.parse_args()
    result = build(options.archive)
    with options.output.open('x', encoding='utf-8') as target:
        target.write(json.dumps(result, indent=2) + '\n')
    for task in PROMPTS:
        print(task, Counter((r['split'], r['label']) for r in result[task]))
