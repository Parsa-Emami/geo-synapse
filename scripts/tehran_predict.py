# SPDX-License-Identifier: MIT
"""Apply a frozen vision model and its Tehran head locally to a new photo or selected 160px patch."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageOps
from scipy.special import expit

from scripts import tehran_bench as bench
from scripts import tehran_calibrate as cal
from scripts.tehran_cases import PROMPTS, raster, digest


def select_crop(data, task, xy):
    if not 0 < len(data) <= 25_000_000:
        raise ValueError('Photo size out of range')
    with Image.open(BytesIO(data), formats=['JPEG', 'PNG', 'WEBP']) as src:
        if src.width * src.height > 24_000_000 or getattr(src, 'n_frames', 1) != 1:
            raise ValueError('Use a single still image up to 24 MP')
        im = ImageOps.exif_transpose(src)
        if task == 'crack':
            if xy is None:
                raise ValueError('Choose a 160 x 160 patch with --xy X Y')
            x, y = xy
            if not (0 <= x <= im.width - 160 and 0 <= y <= im.height - 160):
                raise ValueError('Patch outside upright image')
            im = im.crop((x, y, x+160, y+160))
        elif xy is not None:
            raise ValueError('Use the entire image for visible paving')
        return raster(im)


def classify(model, task, digit, scores):
    report = json.loads((cal.DATA / 'tehran-models.json').read_bytes())
    head = next(item for item in report['models'] if item['model'] == model)[task]
    probe = (cal.DATA / 'tehran-vlm' / f'{model}-{task}.json').read_bytes()
    if digest(probe) != head['sha256'] or report['manifest'] != bench.MANIFEST:
        raise ValueError('Wrong training run')
    cal.verify(json.loads(probe), model, task, json.loads(cal.CASES.read_bytes()))
    rating = float(expit(cal.design([{'scores': scores}])[0] @ np.array(head['coef'])))
    if not np.isfinite(rating):
        raise ValueError('Invalid score')
    return dict(model=model, task=task, digit=digit, score=round(rating, 6), positive=rating >= .5,
                field_verified=False, requires_review=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', choices=bench.MODELS)
    parser.add_argument('task', choices=PROMPTS)
    parser.add_argument('directory', type=Path, help='Private directory for pinned model and llama.cpp')
    parser.add_argument('image', type=Path)
    parser.add_argument('--xy', nargs=2, type=int, help='Patch top left in upright image')
    parser.add_argument('--download', action='store_true', help='Download missing runtime and weights only')
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    # Inference requires no training archive. Download before reading any input photo.
    binary = bench.prepare(directory, args.model, 'pavement', args.download)
    with args.image.open('rb') as file:
        image = select_crop(file.read(25_000_001), args.task, args.xy)
    with TemporaryDirectory() as home:
        with bench.server.serve(binary, directory/'model.gguf', directory/'vision.gguf', 19324,
                                private_home=Path(home), options=bench.options(args.model)) as (client, url):
            res = client.post(url+'/v1/chat/completions', json=bench.request(image, args.task),
                              allow_redirects=False, timeout=240)
            res.raise_for_status()
            digit, scores = bench.vector(res.json())
    print(json.dumps(classify(args.model, args.task, digit, scores), allow_nan=False))


if __name__ == '__main__':
    main()
