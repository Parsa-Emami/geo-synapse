# SPDX-License-Identifier: MIT
"""Blind CPU inference on disjoint JPEG shards from doi:10.17632/3hrb6gsgyn.2."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import tempfile
from time import monotonic, sleep

from PIL import Image
import requests

from scripts import commons_probe as probe
from scripts import prepare_commons as resources
from scripts.open_pair import OUTPUT_DIR, MAX_BYTES, image_bytes, model_files


MANIFEST = resources.ROOT / 'docs/open-data/mumbai-inputs.json'
ASSETS = MANIFEST.with_name('mumbai-assets.json')
ASSET_SHA256 = 'f4a09c53422d9e956a6bc284b4b9b374fce3dcdd014fb8359ff7806f0bbedfd6'
ASSET_HOST = 'prod-dcd-datasets-public-files-eu-west-1.s3.eu-west-1.amazonaws.com'
SHARDS = 8
HOSTS = frozenset({ASSET_HOST})
URL = re.compile(r'https://data\.mendeley\.com/public-files/datasets/3hrb6gsgyn/files/'
                 r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/file_downloaded')
KEYS = ('safe', 'lively', 'beautiful', 'wealthy', 'depressing', 'boring')
PROMPT = (
    'Rate the pictured street environment as a whole, not any person. How safe, lively, beautiful, '
    'wealthy, depressing and boring does this street scene look? Use only visible features of the '
    "built and natural environment. Do not infer an individual's income or identity. Rate each attribute "
    'independently with an integer from 1 (not at all) to 7 (very much), or null if the image does not '
    'support a judgment. Return only one JSON object with keys safe, lively, beautiful, wealthy, depressing, boring.'
)
SCHEMA = dict(type='object', additionalProperties=False, required=list(KEYS), properties={
    key: dict(anyOf=[dict(type='integer', minimum=1, maximum=7), dict(type='null')]) for key in KEYS})
OPTIONS = list(probe.OPTIONS)
OPTIONS[OPTIONS.index('--image-min-tokens')+1] = '256'
OPTIONS[OPTIONS.index('--image-max-tokens')+1] = '384'
PARAMS = dict(probe.PARAMS, max_tokens=130)
DIGEST = re.compile(r'[a-f0-9]{64}')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def photos(manifest, shard):
    records = json.loads(manifest)
    if type(shard) is not int or not 0 <= shard < SHARDS:
        raise ValueError('Expected shard 0 to 7.')
    if not isinstance(records, list) or len(records) != 200:
        raise ValueError('Expected exactly 200 image records.')
    result, digests, urls = {}, set(), set()
    for i, row in enumerate(records):
        if (not isinstance(row, dict) or set(row) != {'source', 'url', 'id', 'bytes', 'sha256'}
                or row['source'] != 'mumbai' or row['id'] != str(i)
                or type(row['bytes']) is not int or not 0 < row['bytes'] <= MAX_BYTES
                or not isinstance(row['url'], str) or not URL.fullmatch(row['url']) or row['url'] in urls
                or not isinstance(row['sha256'], str) or not DIGEST.fullmatch(row['sha256'])
                or row['sha256'] in digests):
            raise ValueError(f'Invalid or duplicate photo at index {i}. No labels allowed.')
        digests.add(row['sha256'])
        urls.add(row['url'])
        if i % SHARDS == shard:
            result[i] = resources.Source(row['url'], f'{i}.jpg', row['bytes'], row['sha256'])
    return result


def published_assets(items):
    """Resolve the reviewed public file redirects without a second request to the catalog."""
    raw = ASSETS.read_bytes().replace(b'\r\n', b'\n')
    if sha(raw) != ASSET_SHA256:
        raise ValueError('Unreviewed public asset list.')
    assets = json.loads(raw)
    if (len(assets) != 200 or len(set(assets)) != 200
            or not all(re.fullmatch(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', a) for a in assets)):
        raise ValueError('Expected 200 unique public file identifiers.')
    return {i: resources.Source(f'https://{ASSET_HOST}/{assets[i]}', item.filename, item.size, item.sha256)
            for i, item in items.items()}


def protocol(server, size, shard, manifest):
    config = resources.verify_protocol(server, size=size)
    return dict(protocol='mumbai-cpu-v1', dataset='10.17632/3hrb6gsgyn.2', size=size,
                model=f'qwen3-vl:{size}-instruct', weight_digests=config['weight_digests'],
                server_sha256=config['server_sha256'], server_version=config['server_version'],
                runtime_archive_sha256=resources.ARCHIVE.sha256, server_options=OPTIONS, generation=PARAMS,
                manifest_sha256=sha(manifest), prompt_sha256=sha(PROMPT.encode()),
                schema_sha256=sha(json.dumps(SCHEMA, sort_keys=True).encode()),
                timing_basis='local_http_wall_seconds_excluding_model_startup', shard=shard, shards=SHARDS)


def request(raw):
    image = 'data:image/jpeg;base64,' + base64.b64encode(raw).decode('ascii')
    return dict(model='qwen-test', messages=[dict(role='user', content=[
        dict(type='image_url', image_url=dict(url=image)), dict(type='text', text=PROMPT)])],
        response_format=dict(type='json_schema', json_schema=dict(name='perceptions', strict=True, schema=SCHEMA)),
        **PARAMS)


def _no_duplicates(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Repeated field.')
    return result


def _ratings(scores):
    return (isinstance(scores, dict) and set(scores) == set(KEYS)
            and all(x is None or (type(x) is int and 1 <= x <= 7) for x in scores.values()))


def _tokens(counts):
    return (isinstance(counts, dict) and set(counts) == {'prompt_tokens', 'completion_tokens'}
            and all(type(x) is int and 0 <= x <= 6144 for x in counts.values()))


def missing(index, item, status):
    return dict(index=index, id=str(index), image_sha256=item.sha256, status=status, scores=None,
                elapsed_seconds=None, tokens=None, finish=None, response_sha256=None)


def predict(client, endpoint, index, item, raw):
    result = missing(index, item, 'inference_error')
    payload = request(raw)
    start = monotonic()
    try:
        response = client.post(endpoint+'/v1/chat/completions', json=payload, timeout=(10, 600), allow_redirects=False)
        result['elapsed_seconds'] = round(monotonic()-start, 4)
        if response.status_code != 200:
            return result
        result['status'] = 'invalid'
        body = response.json()
        choice = body['choices'][0]
        text = choice['message']['content']
        if not isinstance(text, str):
            return result
        result['response_sha256'] = sha(text.encode())
        counts = {k: body['usage'][k] for k in ('prompt_tokens', 'completion_tokens')}
        if not _tokens(counts) or choice['finish_reason'] not in ('stop', 'length'):
            return result
        result.update(tokens=counts, finish=choice['finish_reason'])
        if result['finish'] == 'stop':
            ratings = json.loads(text, object_pairs_hook=_no_duplicates)
            if _ratings(ratings):
                result.update(status='ok', scores=ratings)
    except (requests.RequestException, ValueError, TypeError, IndexError, KeyError, RecursionError):
        pass
    return result


def resume(output, header, items):
    """Reuse only exact, valid numerical rows. Discard failures so they can be retried."""
    if not output.exists():
        return {}
    saved = json.loads(output.read_bytes(), object_pairs_hook=_no_duplicates)
    if any(saved.get(key) != value for key, value in header.items()):
        raise ValueError('Resume requires the same manifest, model, prompts, settings and shard.')
    results, seen = {}, set()
    for row in saved['results']:
        index = row['index']
        if (type(index) is not int or index not in items or index in seen or row['id'] != str(index)
                or row['image_sha256'] != items[index].sha256):
            raise ValueError('Unexpected checkpoint identity.')
        seen.add(index)
        if row['status'] != 'ok':
            continue
        duration = row.get('elapsed_seconds')
        if (set(row) != set(missing(index, items[index], 'ok')) or not _ratings(row['scores'])
                or not _tokens(row['tokens']) or row['finish'] != 'stop' or type(duration) not in (int, float)
                or not math.isfinite(duration) or duration < 0 or not isinstance(row['response_sha256'], str)
                or not DIGEST.fullmatch(row['response_sha256'])):
            raise ValueError('Invalid checkpoint measurement.')
        results[index] = row
    return results


def save(output, header, rows):
    snapshot = dict(header, results=[rows[i] for i in sorted(rows)], complete=len(rows) == 200//SHARDS,
                    run_date=datetime.now(timezone.utc).date().isoformat())
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=output.parent, delete=False) as stream:
        tmp = Path(stream.name)
        json.dump(snapshot, stream, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(output)


def fetch_photo(client, item, directory, deadline):
    for attempt in range(3):
        try:
            resources.download(client, item, directory, deadline, hosts=HOSTS)
            _, mime = image_bytes(directory / item.filename, item)
            if mime != 'image/jpeg':
                raise ValueError('Expected a JPEG.')
            return True
        except (requests.RequestException, RuntimeError, ValueError, OSError, Image.DecompressionBombError) as exc:
            (directory/item.filename).unlink(missing_ok=True)
            transient = isinstance(exc, (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError))
            if not transient and not re.search(r'HTTP 50[0234]\.', str(exc)):
                return False
            if attempt < 2:
                sleep(2**attempt)
    return False


def run(size, shard):
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise RuntimeError('Linux x86-64 CPU required.')
    manifest = MANIFEST.read_bytes()
    items = published_assets(photos(manifest, shard))
    model, vision = model_files(size)
    output = OUTPUT_DIR/f'mumbai-{shard}-{size}.json'
    OUTPUT_DIR.mkdir(exist_ok=True)
    sources = (resources.ARCHIVE, model, vision, *items.values())
    resources.require_space(OUTPUT_DIR, sum(source.size for source in sources) + resources.UNPACK_LIMIT)
    with tempfile.TemporaryDirectory(dir=OUTPUT_DIR, prefix='.mumbai-') as tmp:
        directory = Path(tmp)
        deadline = monotonic()+1800
        with requests.Session() as client:
            client.trust_env = False
            client.headers.update({'User-Agent': 'GeoSynapse Research on Public Data', 'Accept-Encoding': 'identity'})
            resources.download(client, resources.ARCHIVE, directory, deadline)
            server = resources.unpack(directory)
            header = protocol(server, size, shard, manifest)
            rows = resume(output, header, items)
            if len(rows) == len(items):
                print('Already complete.')
                return output
            failed = 0
            available = {}
            for index, item in items.items():
                if index in rows:
                    continue
                if fetch_photo(client, item, directory, deadline):
                    failed = 0
                    available[index] = item
                else:
                    rows[index] = missing(index, item, 'download_error')
                    save(output, header, rows)
                    failed += 1
                    if failed >= 3:
                        raise RuntimeError('Three consecutive public images unavailable. Check the publisher.')
            for layer in (model, vision):
                print(f'Checking {layer.filename}', flush=True)
                resources.download(client, layer, directory, deadline)
        with probe.serve(server, directory/model.filename, directory/vision.filename,
                         18325, private_home=directory, options=OPTIONS) as (local, endpoint):
            for index, item in available.items():
                raw = (directory/item.filename).read_bytes()
                if sha(raw) != item.sha256:
                    raise ValueError('Photo changed after download.')
                rows[index] = predict(local, endpoint, index, item, raw)
                save(output, header, rows)
                print(f"Photo {index}  {rows[index]['status']}", flush=True)
        if not any(row['status'] == 'ok' for row in rows.values()):
            raise RuntimeError('No valid response received.')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--size', choices=probe.WEIGHTS, required=True)
    parser.add_argument('--shard', type=int, choices=range(SHARDS), required=True)
    args = parser.parse_args()
    try:
        run(args.size, args.shard)
    except requests.RequestException:
        raise SystemExit('Runtime or model download failed. Check pinned providers.') from None
