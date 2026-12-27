# SPDX-License-Identifier: MIT
"""Run three fixed CPU prompts on one pinned, public photo. No raw responses are retained."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import platform
import re
import tempfile
from time import monotonic
from urllib.parse import urlsplit

from PIL import Image
import requests

from scripts import commons_probe as probe
from scripts import prepare_commons as resources


MANIFEST = resources.ROOT / 'docs/open-data/paired-inputs.json'
OUTPUT_DIR = resources.ROOT / 'artifacts'
IMAGE_HOSTS = frozenset({'upload.wikimedia.org', 'raw.githubusercontent.com'})
LABEL = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}')
MAX_BYTES = 32 * 1024**2
MAX_PIXELS = 40_000_000
# Byte sizes from the official Q4_K_M layers (model then projector) in
# https://registry.ollama.ai/v2/library/qwen3-vl/manifests/2b-instruct
MODEL_SIZES = {'2b': (1_108_016_576, 822_540_352), '8b': tuple(s.size for s in resources.SOURCES[-2:])}


def _label(value):
    return isinstance(value, str) and LABEL.fullmatch(value) is not None


def select(rows, source, index):
    """Index is relative to the source, even if multiple sources are interleaved."""
    if not _label(source) or type(index) is not int or index < 0:
        raise ValueError('Expected a safe source label and a nonnegative index.')
    if not isinstance(rows, list) or not all(isinstance(r, dict) and _label(r.get('source')) for r in rows):
        raise ValueError('Malformed or unlabelled input manifest.')
    matching = [row for row in rows if row['source'] == source]
    if index >= len(matching):
        raise ValueError('Source or index unavailable in the pinned manifest.')
    ids, digests = set(), set()
    for record in matching:
        name, digest = record.get('id'), record.get('sha256')
        size, url = record.get('bytes'), record.get('url')
        if (not _label(name) or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
                or type(size) is not int or not 0 < size <= MAX_BYTES or not isinstance(url, str)):
            raise ValueError('Missing or invalid photo identity, digest, byte size or URL.')
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.netloc not in IMAGE_HOSTS or not parsed.path
                or parsed.query or parsed.fragment or any(c.isspace() or ord(c) < 32 for c in url)):
            raise ValueError('Expected a direct public HTTPS photo URL on an approved host.')
        if name in ids or digest in digests:
            raise ValueError('Repeated photo ID or content within a source.')
        ids.add(name)
        digests.add(digest)
    row = matching[index]
    return row['id'], resources.Source(row['url'], 'view', row['bytes'], row['sha256'])


def model_files(size):
    if size not in MODEL_SIZES:
        raise ValueError('Unknown model size.')
    return tuple(resources.Source(resources.BLOB_BASE + digest, filename, count, digest)
                 for filename, count, digest in zip(('model.gguf', 'vision.gguf'), MODEL_SIZES[size],
                                                    probe.WEIGHTS[size], strict=True))


def image_bytes(path, expected):
    raw = path.read_bytes()
    if len(raw) != expected.size or hashlib.sha256(raw).hexdigest() != expected.sha256:
        raise ValueError('The downloaded image no longer matches the manifest.')
    with Image.open(io.BytesIO(raw), formats=('JPEG', 'PNG')) as photo:
        if photo.width * photo.height > MAX_PIXELS or getattr(photo, 'is_animated', False):
            raise ValueError('Expected a single still image of at most 40 megapixels.')
        mime = Image.MIME[photo.format]
        photo.load()
    return raw, mime


def evaluate(client, endpoint, raw, mime):
    rows = []
    for level in probe.PROMPTS:
        request = probe.request_body(raw, level)
        image = request['messages'][0]['content'][0]['image_url']
        image['url'] = image['url'].replace('data:image/jpeg;', f'data:{mime};', 1)
        print(f'Evaluating {level}', flush=True)
        start = monotonic()
        response = client.post(endpoint + '/v1/chat/completions', json=request,
                               timeout=(10, 1800), allow_redirects=False)
        elapsed = round(monotonic() - start, 4)
        if response.status_code != 200:
            raise RuntimeError(f'Unexpected local HTTP status {response.status_code}.')
        result = resources.measurement(response.json())
        rows.append(dict(view=1, level=level, elapsed_seconds=elapsed, **result))
    return rows


def run(size, source, index, *, repeat=False):
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise RuntimeError('The pinned CPU runtime requires Linux x86-64.')
    manifest = MANIFEST.read_bytes()
    identifier, photo = select(json.loads(manifest), source, index)
    model, vision = model_files(size)
    output = OUTPUT_DIR / f'probe-{source}-{index}-{size}.json'
    if output.exists():
        raise FileExistsError('Save the previous result before starting another run.')
    OUTPUT_DIR.mkdir(exist_ok=True)
    inputs = (photo, resources.ARCHIVE, model, vision)
    resources.require_space(OUTPUT_DIR, sum(s.size for s in inputs) + resources.UNPACK_LIMIT)
    with tempfile.TemporaryDirectory(dir=OUTPUT_DIR, prefix='.open-pair-') as tmp:
        directory = Path(tmp)
        deadline = monotonic() + 1800
        with requests.Session() as client:
            client.trust_env = False
            client.headers.update({'User-Agent': 'GeoSynapse-Research/1.0 (https://github.com/Parsa-Emami/geo-synapse)',
                                   'Accept-Encoding': 'identity'})
            for item in inputs:
                print(f'Checking {item.filename} ({item.size} bytes)', flush=True)
                try:
                    resources.download(client, item, directory, deadline,
                                       hosts=IMAGE_HOSTS if item == photo else resources.HOSTS)
                except requests.RequestException:
                    raise RuntimeError(f'Network error for {item.filename}.') from None
                if item == photo:
                    raw, mime = image_bytes(directory / item.filename, photo)
                elif item == resources.ARCHIVE:
                    server = resources.unpack(directory)
                    report = resources.verify_protocol(server, size=size)
        with probe.serve(server, directory / model.filename, directory / vision.filename,
                         18325, private_home=directory) as (local, endpoint):
            results = evaluate(local, endpoint, raw, mime)
        report.update(protocol='open-pair-v1', model=f'qwen3-vl:{size}-instruct', images=[photo.sha256],
                      source=source, index=index, id=identifier, repeat=2 if repeat else 1,
                      image_bytes=photo.size, image_type=mime, manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                      runtime_archive_sha256=resources.ARCHIVE.sha256,
                      timing_basis='local_http_wall_seconds_excluding_model_startup',
                      results=results, run_date=datetime.now(timezone.utc).date().isoformat())
        with output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, allow_nan=False, ensure_ascii=False, indent=2)
            stream.write('\n')
    print('Valid responses:', sum(r['protocol_valid'] for r in results))
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--size', required=True, choices=MODEL_SIZES)
    parser.add_argument('--source', required=True)
    parser.add_argument('--index', type=int, required=True, help='Zero-based row within this source')
    parser.add_argument('--repeat', action='store_true', help='Label a second pass on a fresh runner')
    args = parser.parse_args()
    run(args.size, args.source, args.index, repeat=args.repeat)
