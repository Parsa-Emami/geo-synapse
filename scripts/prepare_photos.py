# SPDX-License-Identifier: MIT
"""Verify reviewed open inputs and encode offline WebP previews with ImageMagick."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ('metro-photos', 'tehran-streets', 'metro-extra')


def images():
    for name in MANIFESTS:
        path = ROOT / f'docs/open-data/{name}.json'
        for row in json.loads(path.read_bytes())['photos']:
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs', type=Path, help='Local directory of JPEGs named <photo ID>.jpg')
    parser.add_argument('output', type=Path)
    parser.add_argument('--download', action='store_true', help='Fetch missing sources only')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    args.inputs.mkdir(parents=True, exist_ok=True)
    for row in images():
        code = int(row['id'])
        src = args.inputs / f'{code}.jpg'
        if not src.exists() and args.download:
            url = urlsplit(row['url'])
            allowed = {'Tehran Picture Agency': {'www.tehranpicture.ir'},
                       'Tasnim News Agency': {'newsmedia.tasnimmedia.com'},
                       'Mehr News Agency': {'media.mehrnews.com'},
                       None: {'upload.wikimedia.org', 'thumb.wikimedia.org'}}[row.get('source')]
            if url.scheme != 'https' or url.hostname not in allowed:
                raise ValueError('Review source host')
            response = requests.get(row['url'], timeout=45, headers={
                'User-Agent': 'GeoSynapse/1.0 (https://github.com/Parsa-Emami/geo-synapse)'})
            response.raise_for_status()
            if hashlib.sha256(response.content).hexdigest() != row['sha256']:
                raise ValueError(f'{code}: source changed. Re-review before using it.')
            src.write_bytes(response.content)
        if hashlib.sha256(src.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(f'{code}: unexpected source bytes')
        size, quality = ('640x480>', '70') if 'stops' in row else ('720x540>', '76')
        subprocess.run(['magick', str(src.resolve()), '-auto-orient', '-strip', '-resize', size,
                        '-quality', quality, str(args.output.resolve() / f'{code}.webp')], check=True)


if __name__ == '__main__':
    main()
