# SPDX-License-Identifier: MIT
"""Run the reviewed vegetation model against a frozen COCO panoptic streetscape subset."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from statistics import mean
from zipfile import ZipFile
import zlib

import numpy as np
from PIL import Image
import requests

from app.services.mask_validation import GREEN, _metrics, pp_mobileseg_spec
from app.services.segment_masks import ModelSpec, _predict, _session


DATA = Path(__file__).resolve().parents[1] / 'docs/open-data'
MANIFEST_SHA = '3fe2a26362306b3cf63bb05d6472c8c4765f060f19d0c2f313518b6521d9461b'
BASE = 'https://s3.amazonaws.com/images.cocodataset.org/'
ARCHIVE = BASE + 'annotations/panoptic_annotations_trainval2017.zip'
ARCHIVE_BYTES = 860_725_834
# Byte offsets of the two compressed members, excluding ZIP headers and data descriptors.
RANGES = {
    'json': (828_857_251, 1_316_773, '95cb38f11a1f163062eebc93c8803330de88b99e6bca8dce2018d907163494c3'),
    'zip': (795_421_176, 33_435_980, '3fae681851f54e9b66dff0562041863c2d5471f1df0623e8f3184163c9ef99bc'),
}
REFERENCE = {64: 'potted plant', 119: 'flower', 184: 'tree-merged', 193: 'grass-merged'}
COUNTS = ('tp', 'fp', 'fn', 'tn', 'void')


def _checked(raw, expected):
    if sha256(raw).hexdigest() != expected:
        raise ValueError('Unexpected SHA-256 for a pinned benchmark file.')
    return raw


def manifest():
    return json.loads(_checked((DATA / 'coco-inputs.json').read_bytes(), MANIFEST_SHA))


def _file(directory, client, name, size, checksum, *, offset=None):
    path = directory / name
    if path.exists() or client is None:
        with path.open('rb') as stream:
            return _checked(stream.read(size + 1), checksum)
    partial = offset is not None
    span = f'{offset}-{offset + size - 1}' if partial else None
    headers = {'Range': f'bytes={span}'} if partial else {}
    url = ARCHIVE if partial else BASE + 'val2017/' + name
    with client.get(url, headers=headers, allow_redirects=False, stream=True, timeout=(10, 90)) as response:
        if (response.status_code != (206 if partial else 200)
                or int(response.headers.get('Content-Length', '-1')) != size
                or (partial and response.headers.get('Content-Range') != f'bytes {span}/{ARCHIVE_BYTES}')):
            raise ValueError(f'Unexpected download response for {name}.')
        raw = _checked(response.raw.read(size + 1), checksum)
    with path.open('xb') as stream:
        stream.write(raw)
    return raw


def select(document):
    """Filter by recorded license and streetscape context before looking at vegetation."""
    images = {i['id']: i for i in document['images']}
    selected = {}
    for annotation in sorted(document['annotations'], key=lambda a: a['image_id']):
        image = images[annotation['image_id']]
        if image['license'] != 4:
            continue
        areas = Counter()
        for segment in annotation['segments_info']:
            areas[segment['category_id']] += segment['area']
        # At least 1% each of road, pavement, and building (including houses).
        if min(areas[149], areas[191], areas[197] + areas[128]) * 100 >= image['width'] * image['height']:
            selected[image['id']] = image, annotation
    return selected


def reference(png, size, segments):
    """Convert COCO's RGB segment IDs into 0/1 labels, ignoring void and crowd pixels."""
    with Image.open(BytesIO(png), formats=['PNG']) as mask:
        if mask.mode != 'RGB' or mask.size != size or mask.n_frames != 1:
            raise ValueError('Unexpected COCO reference format or size.')
        rgb = np.asarray(mask, dtype=np.uint32)
    ids = rgb[..., 0] + (rgb[..., 1] << 8) + (rgb[..., 2] << 16)
    unique, counts = np.unique(ids, return_counts=True)
    actual = {k: n for k, n in zip(unique, counts, strict=True) if k != 0}
    if len(segments) != len(actual) or actual != {s['id']: s['area'] for s in segments}:
        raise ValueError('Panoptic segment IDs or pixel counts do not match JSON.')
    truth = np.full(ids.shape, 255, dtype=np.uint8)
    for segment in segments:
        if not segment['iscrowd']:
            truth[ids == segment['id']] = int(segment['category_id'] in REFERENCE)
    return truth


def metrics(truth, labels):
    if labels.shape != truth.shape:
        raise ValueError('Prediction and reference sizes differ.')
    green = np.isin(labels, list(GREEN))
    tp = int(np.sum(green & (truth == 1)))
    fp = int(np.sum(green & (truth == 0)))
    fn = int(np.sum(truth == 1)) - tp
    tn = int(np.sum(truth == 0)) - fp
    return _metrics(tp, fp, fn, tn, int(np.sum(truth == 255)))


def summary(rows):
    pooled = _metrics(*(sum(r[k] for r in rows) for k in COUNTS))
    ious = [r['iou'] for r in rows if r['iou'] is not None]
    errors = [r['gvi_error_pp'] for r in rows if r['gvi_error_pp'] is not None]
    equal = dict(images_with_valid_pixels=len(errors), images_with_nonempty_union=len(ious),
                 mean_iou=mean(ious) if ious else None, gvi_mae_pp=mean(map(abs, errors)) if errors else None,
                 gvi_bias_pp=mean(errors) if errors else None)
    return dict(pooled_pixels=pooled, equal_images=equal)


def _inputs(directory, client, items):
    def member(kind):
        start, size, digest = RANGES[kind]
        raw = _file(directory, client, f'panoptic_val2017.{kind}.deflate', size, digest, offset=start)
        return zlib.decompress(raw, -15)

    selected = select(json.loads(member('json')))
    if list(selected) != [item['id'] for item in items]:
        raise ValueError('COCO subset differs from the reviewed selection.')
    with ZipFile(BytesIO(member('zip'))) as archive:
        for item in items:
            photo, ann = selected[item['id']]
            stem = f"{item['id']:012d}"
            size = (photo['width'], photo['height'])
            if photo['file_name'] != stem + '.jpg' or ann['file_name'] != stem + '.png':
                raise ValueError('Mismatched image and annotation names.')
            jpeg = _file(directory, client, stem + '.jpg', item['bytes'], item['sha256'])
            png = _checked(archive.read('panoptic_val2017/' + stem + '.png'), item['mask_sha256'])
            yield item['id'], jpeg, reference(png, size, ann['segments_info'])


def calculate(directory, model, *, fetch=False):
    items = manifest()
    spec = ModelSpec.model_validate(pp_mobileseg_spec())
    weights = _checked(model.read_bytes(), spec.sha256)
    if fetch:
        directory.mkdir(exist_ok=True, parents=True)
    with requests.Session() as client:
        client.auth = lambda request: request  # Keep TLS and proxy settings, skip automatic .netrc auth.
        client.headers.update({'User-Agent': 'GeoSynapse Research on Public Data', 'Accept-Encoding': 'identity'})
        # Verify all 37 pairs before running even the first prediction.
        inputs = list(_inputs(directory, client if fetch else None, items))
    session, runtime = _session(weights)
    rows = []
    for iid, jpeg, truth in inputs:
        with Image.open(BytesIO(jpeg), formats=['JPEG']) as image:
            if image.size != truth.shape[::-1] or image.getexif().get(274) not in (None, 1):
                raise ValueError('Unexpected photo orientation or size.')
            labels = np.asarray(_predict(session, spec, image))
        rows.append(dict(id=iid, prediction_sha256=sha256(labels.tobytes()).hexdigest(), **metrics(truth, labels)))
        print(f'{len(rows)}/{len(inputs)}  COCO {iid}', flush=True)
    return dict(schema='coco-green-v1', model=spec.name, model_sha256=spec.sha256, runtime=runtime,
                manifest_sha256=MANIFEST_SHA, source='COCO panoptic val2017', annotations_license='CC BY 4.0',
                images_license='CC BY 2.0', reference_ids=sorted(REFERENCE), vegetation_ids=sorted(GREEN),
                images=rows, **summary(rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Local cache of two COCO members and 37 JPEGs')
    parser.add_argument('model', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--fetch', action='store_true', help='Fetch missing pinned data from the public COCO bucket')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Preserve the previous result before rerunning.')
    report = calculate(args.directory, args.model, fetch=args.fetch)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
