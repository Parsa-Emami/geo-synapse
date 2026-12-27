# SPDX-License-Identifier: MIT
"""Quantify visible vegetation in the pinned public frames. No pixels leave the machine."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from app.services.mask_validation import pp_mobileseg_spec, GREEN
from app.services.segment_masks import ModelSpec, _predict, _session

OPEN = Path(__file__).resolve().parents[1] / 'docs/open-data'


def calculate(directory, model):
    spec = ModelSpec.model_validate(pp_mobileseg_spec())
    weights = model.read_bytes()
    if sha256(weights).hexdigest() != spec.sha256:
        raise ValueError('Model checksum mismatch.')
    session, runtime = _session(weights)
    result = dict(schema='public-green-v1', model=spec.name, model_sha256=spec.sha256, runtime=runtime,
                  vegetation_ids=sorted(GREEN), images=[])
    for row in json.loads((OPEN / 'paired-inputs.json').read_bytes()):
        if row['source'] != 'tehran':
            continue
        raw = (directory / (str(int(row['id'].removeprefix('commons-'))) + '.jpg')).read_bytes()
        if sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('Source image mismatch.')
        with Image.open(BytesIO(raw), formats=['JPEG']) as image:
            if image.getexif().get(274) not in (None, 0, 1):
                raise ValueError('Check image orientation before scoring.')
            mask = np.asarray(_predict(session, spec, image))
            histogram = np.bincount(mask.ravel(), minlength=len(spec.labels))
            pixels = int(sum(histogram[i] for i in GREEN))
            print(row['id'], pixels, mask.size, flush=True)
            result['images'].append(dict(id=row['id'], sha256=row['sha256'], width=image.width,
                                         height=image.height, green_pixels=pixels,
                                         classes={key: int(histogram[i]) for i, key in GREEN.items()}))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('model', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    value = calculate(args.directory, args.model)
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write('\n')
