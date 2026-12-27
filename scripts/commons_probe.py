# SPDX-License-Identifier: MIT
"""Run a local, isolated smoke test on two public historic views (no study DB)."""
import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import requests
from jsonschema import validate, ValidationError

from app.models.evaluation import EvaluationOutput
from app.prompts.rubrics import INDICES_METADATA
from app.services.response_review import review_response
from app.services.mllm_service import PROMPTS, MODEL_SCHEMA


PHOTOS = ('37281e74d95d3f9713837bb03053381ba0646db10f2056bcb4ec6e7daa0cee51',
          'ff58bd89d3eff38d6e7810e2bf8ab1f546e9a9f03c50d86d162208b8aebbba8a')
# Ollama registry Qwen3-VL instruct, Q4_K_M weights then vision projector.
WEIGHTS = {
    '2b': ('bd2179e37645d5435e0214e5399e5997408a7e9685ba527cbb60726e6a32fd99',
           '4dc7bc5863d7fc3ad784acf677f72f009ab5fd3758855f1996b678b621817190'),
    '8b': ('a0c1f7c1356ebc4135b6d12f726c18487669f1a7099156323d0f7b4ca91aca99',
           '85aa79666ee786bcc4fe69ac343db5ad468b71ad6272c12bfd8dfb29a8bdf18a'),
}
PARAMS = dict(temperature=0, seed=42, max_tokens=2600, repeat_penalty=1.12, stream=False)
OPTIONS = ('-c 6144 -b 512 -ub 256 -np 1 -t 6 -tb 6 -ngl 0 -ctk q8_0 -ctv q8_0 '
           '--image-max-tokens 1152 --image-min-tokens 1024 --alias qwen-test --no-webui '
           '--no-warmup --cache-ram 0').split()


def checksum(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def request_body(image, level):
    data = 'data:image/jpeg;base64,' + base64.b64encode(image).decode('ascii')
    return dict(model='qwen-test', messages=[dict(role='user', content=[
        dict(type='image_url', image_url=dict(url=data)), dict(type='text', text=PROMPTS[level])])],
        response_format=dict(type='json_schema', json_schema=dict(name='scores', strict=True, schema=MODEL_SCHEMA)),
        **PARAMS)


def assess(body):
    """Keep protocol, language screening, and empirical correctness separate."""
    choice = body['choices'][0]
    text = choice['message']['content']
    result = dict(finish=choice['finish_reason'], response_sha256=hashlib.sha256(text.encode()).hexdigest(),
                  protocol_valid=False, persian_screen=None, scores=None)
    result['tokens'] = {key: body.get('usage', {}).get(key) for key in ('prompt_tokens', 'completion_tokens')}
    if result['finish'] != 'stop':
        return result
    try:
        payload = json.loads(text)
        validate(payload, MODEL_SCHEMA)
        record = EvaluationOutput.model_validate(payload)
    except (ValueError, ValidationError):
        return result
    checks = review_response(record.model_dump())
    passed = 'check_language' not in checks['flags']
    scores = {k: getattr(record, k).score for k in INDICES_METADATA}
    scores['overall_quality'] = record.overall_quality
    result.update(protocol_valid=True, persian_screen=passed, scores=scores, quality_checks=checks)
    return result


@contextmanager
def serve(binary, weights, projector, port, *, private_home=None, options=OPTIONS):
    if not 1024 <= port <= 65535:
        raise ValueError('Choose an unprivileged port.')
    url = f'http://127.0.0.1:{port}'
    process = {}
    if private_home is not None:
        process = dict(env={'PATH': os.defpath, 'HOME': str(private_home)},
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with requests.Session() as client:
        client.trust_env = False
        with subprocess.Popen([str(binary.resolve()), '-m', str(weights.resolve()), '--mmproj',
                               str(projector.resolve()), *options, '--host', '127.0.0.1', '--port', str(port)], **process) as proc:
            try:
                for _ in range(180):
                    if proc.poll() is not None:
                        raise RuntimeError('The local server exited early.')
                    time.sleep(1)
                    try:
                        ready = client.get(url+'/health', timeout=2, allow_redirects=False)
                        if ready.status_code == 200 and proc.poll() is None:
                            yield client, url
                            return
                    except requests.RequestException:
                        pass
                raise RuntimeError('The local server did not become ready.')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()


def protocol(server, size):
    version = subprocess.run([str(server.resolve()), '--version'], capture_output=True,
                             text=True, check=True, timeout=30)
    return dict(protocol='commons-smoke-v1', technical_only=True, size=size,
                images=PHOTOS, point_count=1, weight_digests=WEIGHTS[size],
                server_version=(version.stdout+version.stderr).strip(),
                server_sha256=checksum(server), server_options=OPTIONS, generation=PARAMS,
                prompt_sha256={k: hashlib.sha256(v.encode()).hexdigest() for k, v in PROMPTS.items()},
                schema_sha256=hashlib.sha256(json.dumps(MODEL_SCHEMA, sort_keys=True).encode()).hexdigest(),
                results=[])


def run(args):
    if tuple(map(checksum, args.views)) != PHOTOS:
        raise ValueError('Expected the two original Commons views in the documented order.')
    if (checksum(args.weights), checksum(args.projector)) != WEIGHTS[args.size]:
        raise ValueError('The GGUF or projector differs from this protocol.')
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    metadata = protocol(args.server, args.size)
    output = args.output / 'summary.json'

    def save():
        temporary = output.with_suffix('.tmp')
        temporary.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(output)

    save()
    with serve(args.server, args.weights, args.projector, args.port) as (client, url):
        for i, path in enumerate(args.views, 1):
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != PHOTOS[i - 1]:
                raise ValueError('Source changed during execution.')
            for level in PROMPTS:
                print(i, level, flush=True)
                response = client.post(url+'/v1/chat/completions', json=request_body(raw, level),
                                       timeout=(10, 1800), allow_redirects=False)
                if response.status_code != 200:
                    raise RuntimeError(f'Unexpected local HTTP status {response.status_code}.')
                body = response.json()
                (args.output / f'view{i}-{level}.json').write_text(json.dumps(body, ensure_ascii=False), encoding='utf-8')
                metadata['results'].append(dict(view=i, level=level, **assess(body)))
                save()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', required=True, type=Path)
    parser.add_argument('--port', default=18325, type=int)
    parser.add_argument('--size', choices=WEIGHTS, required=True)
    parser.add_argument('--weights', type=Path, required=True)
    parser.add_argument('--projector', type=Path, required=True)
    parser.add_argument('--views', nargs=2, type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
