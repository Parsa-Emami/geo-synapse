# SPDX-License-Identifier: MIT
"""External frozen-checkpoint evaluation on the 130 SUT-Crack segmentation pairs."""
import argparse
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageOps
from scripts.tehran_fracture import metrics, runner, score, sha, tiles

SUT_SHA = '5aaad26cae6e13e6cdd4c2cba6093b4dcce5f8faff744b7b698a9cab4db7d914'
SUT_SOURCE = 'https://doi.org/10.17632/gsbmknrhkv.6'


def read_sut(path):
    if sha(path) != SUT_SHA:
        raise ValueError('Use the original SUT-Crack.zip, inside the Mendeley archive')
    images, labels = [], []
    with ZipFile(path) as archive:
        for i in range(1, 131):
            with Image.open(BytesIO(archive.read(f'1-Segmentation/Original Image/{i}.jpg'))) as raw:
                # Authors drew the masks against upright frames. Most JPEGs require a 90° rotation.
                frame = ImageOps.exif_transpose(raw).convert('L')
            with Image.open(BytesIO(archive.read(f'1-Segmentation/Ground Truth/{i}.png'))) as mask:
                if mask.size != frame.size or mask.convert('L').getcolors(2) is None:
                    raise ValueError(f'Unaligned or nonbinary mask at {i}')
                labels.append(tiles((np.asarray(mask.convert('L').resize(
                    (512, 512), Image.Resampling.NEAREST)) >= 128).astype(np.uint8)))
            images.append(tiles(np.asarray(frame.resize((512, 512), Image.Resampling.BILINEAR))))
    return np.concatenate(images), np.concatenate(labels)


def evaluate(path, model, fit):
    if sha(model) != fit['sha256']:
        raise ValueError('Unexpected model')
    data = read_sut(path)
    row = score(data, runner(model), [fit['threshold']])[0]
    return dict(schema='surface-transfer-v1', source=SUT_SOURCE, archive=SUT_SHA, sha256=sha(model),
                threshold=fit['threshold'], frames=len(data[0])//4, positive_pixels=int(data[1].sum()),
                **metrics(row))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ['archive', 'model', 'fit', 'report']:
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    result = evaluate(args.archive, args.model, json.loads(args.fit.read_bytes()))
    with args.report.open('x', encoding='utf-8') as out:
        out.write(json.dumps(result, indent=2, allow_nan=False)+'\n')
    print(result)
