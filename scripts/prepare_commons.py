# SPDX-License-Identifier: MIT
"""Reproduce the public Commons technical probe on an ephemeral Linux CPU runner."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from time import monotonic
from urllib.parse import urljoin, urlsplit

import requests

from scripts import commons_probe as probe


@dataclass(frozen=True)
class Source:
    url: str
    filename: str
    size: int
    sha256: str


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'docs/open-data/commons-2b.json'
OUTPUT = ROOT / 'artifacts/commons-8b.json'
ARCHIVE = Source(
    'https://github.com/ggml-org/llama.cpp/releases/download/b13728/llama-b13728-bin-ubuntu-x64.tar.gz',
    'llama.tar.gz', 24_831_947, 'c3522f56f9283d598c215741ce1e3ef1fc9f1e04ddd056a886d3e3daa7562e47')
PHOTO_BASE = 'https://upload.wikimedia.org/wikipedia/commons/'
BLOB_BASE = 'https://registry.ollama.ai/v2/library/qwen3-vl/blobs/sha256:'
SOURCES = (
    Source(PHOTO_BASE+'0/09/Valiasr_Intersections_-_panoramio_%281%29.jpg', '1.jpg', 3_768_584, probe.PHOTOS[0]),
    Source(PHOTO_BASE+'8/8f/Valiasr_Intersections_-_panoramio.jpg', '2.jpg', 3_885_331, probe.PHOTOS[1]),
    ARCHIVE,
    Source(BLOB_BASE+probe.WEIGHTS['8b'][0], '8b.gguf', 5_028_391_520, probe.WEIGHTS['8b'][0]),
    Source(BLOB_BASE+probe.WEIGHTS['8b'][1], 'v8b.gguf', 1_162_568_672, probe.WEIGHTS['8b'][1]),
)
HOSTS = {'upload.wikimedia.org', 'github.com', 'release-assets.githubusercontent.com',
         'registry.ollama.ai', 'registry.ollama.com',
         'dd20bb891979d25aebc8bec07b2b3bbc.r2.cloudflarestorage.com'}
RESERVE = 2 * 1024**3
UNPACK_LIMIT = 100 * 1024**2


def require_space(directory, incoming):
    if shutil.disk_usage(directory).free < incoming + RESERVE:
        raise RuntimeError('Insufficient space for verified downloads and the 2 GiB reserve.')


def download(client, source, directory, deadline, *, hosts=HOSTS):
    """Only fixed publishers and their observed HTTPS asset hosts. Never log signed URLs."""
    target = directory / source.filename
    url = source.url
    for _ in range(5):
        link = urlsplit(url)
        if link.scheme != 'https' or link.netloc not in hosts:
            raise RuntimeError('Unexpected download host. Review the publisher redirect.')
        if monotonic() > deadline:
            raise TimeoutError('Download deadline reached.')
        with client.get(url, stream=True, allow_redirects=False, timeout=(15, 90)) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers['Location'])
                continue
            if response.status_code != 200:
                raise RuntimeError(f'{source.filename} returned HTTP {response.status_code}.')
            length = response.headers.get('Content-Length')
            if length is not None and int(length) != source.size:
                raise ValueError('Unexpected source size.')
            digest = hashlib.sha256()
            received = 0
            with target.open('xb') as stream:
                for block in response.iter_content(2**20):
                    if monotonic() > deadline:
                        raise TimeoutError('Download deadline reached.')
                    if received + len(block) > source.size:
                        raise ValueError('Download exceeded the pinned length.')
                    if received % (32 * 2**20) == 0:
                        require_space(directory, source.size - received)
                    received += len(block)
                    digest.update(block)
                    stream.write(block)
            if received != source.size or digest.hexdigest() != source.sha256:
                raise ValueError(f'{source.filename} did not match the pinned file.')
            return
    raise RuntimeError('Too many redirects.')


def unpack(directory):
    archive = directory / ARCHIVE.filename
    if probe.checksum(archive) != ARCHIVE.sha256:
        raise ValueError('Unverified runtime archive.')
    with tarfile.open(archive, 'r:gz') as data:
        if sum(m.size for m in data) > UNPACK_LIMIT:
            raise ValueError('Runtime exceeded the extraction limit.')
        data.extractall(directory, filter='data')
    return directory / 'llama-b13728/llama-server'


def verify_protocol(server, *, size='8b'):
    """Fail before the multi-GB downloads if prompts, schema or the binary drifted."""
    baseline = json.loads(REFERENCE.read_bytes())
    if probe.checksum(server) != baseline['server_sha256']:
        raise ValueError('Unexpected llama-server executable.')
    current = json.loads(json.dumps(probe.protocol(server, size)))
    if any(current[k] != baseline.get(k) for k in current if k not in ('size', 'weight_digests', 'results')):
        raise ValueError('The protocol differs from the pinned 2B run.')
    return current


def measurement(body):
    result = probe.assess(body)
    if result['finish'] not in ('stop', 'length'):
        raise ValueError('Unknown finish reason.')
    if not all(type(n) is int and 0 <= n <= 6144 for n in result['tokens'].values()):
        raise ValueError('Invalid token counts.')
    return result


def publishable(protocol, private):
    # Recompute from six fixed response files. Never copy model text or arbitrary metadata.
    rows = []
    for view in (1, 2):
        for level in probe.PROMPTS:
            body = json.loads((private / f'view{view}-{level}.json').read_bytes())
            rows.append(dict(view=view, level=level, **measurement(body)))
    baseline = json.loads(REFERENCE.read_bytes())
    credits = {k: baseline[k] for k in ('views_license', 'photographer', 'views_date', 'source_pages')}
    return dict(protocol, results=rows, runtime_archive_sha256=ARCHIVE.sha256,
                run_date=datetime.now(timezone.utc).date().isoformat(), **credits)


def main():
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise RuntimeError('This pinned runtime requires Linux x86-64.')
    if OUTPUT.exists():
        raise FileExistsError('Preserve the existing run before starting another.')
    OUTPUT.parent.mkdir(exist_ok=True)
    require_space(OUTPUT.parent, sum(s.size for s in SOURCES) + UNPACK_LIMIT)
    with tempfile.TemporaryDirectory(dir=OUTPUT.parent, prefix='.commons-') as tmp:
        directory = Path(tmp)
        deadline = monotonic() + 1800
        with requests.Session() as client:
            client.trust_env = False
            client.headers.update({'User-Agent': 'GeoSynapse-Research/1.0 (https://github.com/Parsa-Emami/geo-synapse)',
                                   'Accept-Encoding': 'identity'})
            for source in SOURCES:
                print(f'Checking {source.filename} ({source.size} bytes)', flush=True)
                try:
                    download(client, source, directory, deadline)
                except requests.RequestException:
                    raise RuntimeError(f'Network error for {source.filename}.') from None
                if source == ARCHIVE:
                    server = unpack(directory)
                    protocol = verify_protocol(server)
        private = directory / 'responses'
        print('Running six local CPU requests. Only the numerical summary will be retained.', flush=True)
        command = [sys.executable, '-m', 'scripts.commons_probe', '--size', '8b', '--server', server,
                   '--weights', directory / '8b.gguf', '--projector', directory / 'v8b.gguf',
                   '--views', directory / '1.jpg', directory / '2.jpg', '--output', private]
        subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env={'PATH': os.defpath, 'HOME': tmp, 'PYTHON_DOTENV_DISABLED': '1'})
        summary = publishable(protocol, private)
        with OUTPUT.open('x', encoding='utf-8') as output:
            json.dump(summary, output, indent=2, allow_nan=False, ensure_ascii=False)
            output.write('\n')
        print('Six requests complete. Valid responses:', sum(r['protocol_valid'] for r in summary['results']))


if __name__ == '__main__':
    main()
