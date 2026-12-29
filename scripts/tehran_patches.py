# SPDX-License-Identifier: MIT
"""Export the exact blind trial PNGs and the separately cropped reference masks."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.route_evidence import encode_rows
from scripts.tehran_calibrate import verify
from scripts.tehran_cases import CASES, ROOT, digest, inputs, masks

REPORT = CASES.parent / 'tehran-vlm/2b-crack.json'
IMAGES = Path('web/public/trials')
OVERLAYS = Path('docs/open-data/tehran-patches.json')
EDGE = 160


def reference(row, mask):
    """The case origin is x,y in the resized RGB frame. Arrays use y,x."""
    x, y = row['xy']
    if not (0 <= x <= mask.shape[1] - EDGE and 0 <= y <= mask.shape[0] - EDGE):
        raise ValueError('Patch outside reference frame')
    region = mask[y:y+EDGE, x:x+EDGE]
    count = int(region.sum())
    if count != row['annotated'] or (count < 96 if row['label'] else count != 0):
        raise ValueError('Reference patch differs from trial annotation')
    return encode_rows(region)


def build(archive):
    payload = CASES.read_bytes()
    cases = json.loads(payload)
    report = json.loads(REPORT.read_bytes())
    if digest(payload) != report['manifest']:
        raise ValueError('Trial manifest changed')
    expected = verify(report, '2b', 'crack', cases)
    # inputs checks the archive hash before opening the ZIP, then the RGB of
    # every patch. Check its encoded bytes too, before writing any public file.
    files = {}
    for (row, png), sha in zip(inputs('crack', cases, archive), expected, strict=True):
        if digest(png) != sha:
            raise ValueError('PNG differs from trial input for ' + row['id'])
        files[IMAGES / (row['id'] + '.png')] = png
    if set(files) != {IMAGES / f'c{i}.png' for i in range(70)}:
        raise ValueError('Unexpected trial IDs')

    overlays = {}
    with ZipFile(archive) as data:
        for row in cases['crack']:
            image, flat = masks.decode_pair(data, row['image'])
            overlays[row['id']] = reference(row, flat.reshape(image.height, image.width))
    files[OVERLAYS] = (json.dumps(overlays, separators=(',', ':')) + '\n').encode()
    return files


def export(archive, root=ROOT, *, check=False):
    files = build(archive)
    missing = []
    for rel, payload in files.items():
        path = root / rel
        if path.exists():
            if path.read_bytes() != payload:
                raise ValueError(f'Existing output differs: {rel}')
        else:
            missing.append(rel)
    if missing and check:
        raise ValueError(f'Missing output: {missing[0]}')
    for rel in missing:
        path = root / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open('xb') as target:
            target.write(files[rel])
    print(f'Verified {len(files)-1} trial PNGs and reference masks. Created {len(missing)} files.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='Pinned Supervisely ZIP archive')
    parser.add_argument('--out', type=Path, default=ROOT, help='Output root, defaults to the repository')
    parser.add_argument('--check', action='store_true', help='Compare every byte without writing')
    args = parser.parse_args()
    export(args.archive, args.out, check=args.check)
