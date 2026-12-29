# SPDX-License-Identifier: MIT
"""Generate blind digit logits for two fixed public tasks on a local llama.cpp CPU server."""
import argparse
import base64
import json
import math
from pathlib import Path
import tempfile
from time import monotonic, sleep

import requests

from scripts import commons_probe as server
from scripts import prepare_commons as files
from scripts import train_crack as masks
from scripts.tehran_cases import inputs, digest, PROMPTS, CASES

MANIFEST = '6f627b5ec82ab1431fadd322bfdb9e02b1b7403e972f990ed02f3d7e269f55e5'
HF_HOSTS = files.HOSTS | {'huggingface.co', 'us.aws.cdn.hf.co', 'cdn-lfs.hf.co', 'cdn-lfs-us-1.hf.co',
                          'cas-bridge.xethub.hf.co', 'codeload.github.com'}
ARCHIVE = files.Source('https://codeload.github.com/supervisely-ecosystem/cracks-synthetic-dataset/zip/' +
                       masks.REVISION, 'real.zip', 301302451, masks.ARCHIVE_SHA)
MODELS = {
    '2b': ('Qwen3-VL-2B-Instruct', '', (1108016576, server.WEIGHTS['2b'][0], ''),
           (822540352, server.WEIGHTS['2b'][1], '')),
    '4b': ('Qwen3-VL-4B-Instruct', '',
           (2497888288, '3a859c4dca6883593e389a08987f04762f2a374d475cabc1538360473a72b1da', ''),
           (839325760, '70ac570fd36b65a64fbb99883c34d5196368c1cf8f63d8402802a34a0ed2b363', '')),
    '8b': ('Qwen3-VL-8B-Instruct', '', (5028391520, server.WEIGHTS['8b'][0], ''),
           (1162568672, server.WEIGHTS['8b'][1], '')),
    '12b': ('Pixtral-12B', 'ggml-org/pixtral-12b-GGUF/resolve/cba1ea4420bc2b4f15f50fdec59e30769880a63c/',
            (7477204608, '8c87eb351c62c4f1d2e98d3d4eed7c1674a4f1869bfb8fa6c9afa0dbbca72147',
             'pixtral-12b-Q4_K_M.gguf'),
            (463091616, '5504fe00067629053e6f99abac05f628c653a50394f4929bcc185bc80a10daf4',
             'mmproj-pixtral-12b-Q8_0.gguf')),
    '20b': ('SoAI GPT-OSS-20B Vision V2',
            'SoAIHQ/gpt-oss-20b-VISION-v2-GGUF/resolve/2137d902f7447df33c0a2a53857c4250cbe8a0a5/',
            (13792639904, 'db04640cd6ea5fb5d430f23522806714a173c7a669244f32dfdf6da7847ab47b',
             'gpt-oss-20b-VISION-v2-MXFP4.gguf'),
            (651128000, '03feadb1ee393040325f1d75efe0d6262b6992fd987115b2734c5052028d21a4',
             'mmproj-gpt-oss-20b-VISION-v2-f16.gguf')),
}
OPTIONS = ('-c 2048 -b 512 -ub 256 -np 1 -t 4 -tb 4 -ngl 0 --image-max-tokens 100 '
           '--image-min-tokens 36 --alias qwen-test --no-webui --no-warmup --cache-ram 0 --reasoning off').split()
DECODE = dict(temperature=0, max_tokens=2, seed=42, grammar='root ::= [0-9]', logprobs=True, top_logprobs=10)


# The SoAI V2 template starts in a reasoning channel. This single-user
# benchmark instead supplies a completed Harmony final-answer prefix. Only
# one digit can be emitted, with the same decoding rule as the other models.
FINAL = ("{% for m in messages %}<|start|>{{ m['role'] }}<|message|>"
         "{{ m['content'] }}<|end|>{% endfor %}"
         "{% if add_generation_prompt %}<|start|>assistant<|channel|>final<|message|>{% endif %}")


def options(model):
    return OPTIONS + (['--jinja', '--chat-template', FINAL, '--skip-chat-parsing'] if model == '20b' else [])


def sources(key):
    _, base, *pairs = MODELS[key]
    for (size, sha, path), name in zip(pairs, ['model.gguf', 'vision.gguf'], strict=True):
        url = ('https://huggingface.co/' + base + path) if base else files.BLOB_BASE + sha
        yield files.Source(url, name, size, sha)


def prepare(directory, model, task, fetch):
    model_files = [files.ARCHIVE, *sources(model)]
    if task in ('crack', 'both'):
        model_files.append(ARCHIVE)
    with requests.Session() as client:
        deadline = monotonic() + 2700
        for resource in model_files:
            path = directory / resource.filename
            if not path.exists() and fetch:
                print('Fetching', resource.filename, resource.size, flush=True)
                for trial in range(3):
                    try:
                        files.download(client, resource, directory, deadline, hosts=HF_HOSTS)
                        break
                    except (requests.RequestException, RuntimeError) as ex:
                        if trial >= 2:
                            raise RuntimeError('Download failed for ' + resource.filename) from None
                        print(type(ex).__name__, 'retry', trial + 1, flush=True)
                        path.unlink(missing_ok=True)
                        sleep(10 * (trial + 1))
            if path.stat().st_size != resource.size or server.checksum(path) != resource.sha256:
                raise ValueError('Unexpected file: ' + resource.filename)
    return files.unpack(directory)


def request(image, task):
    return dict(model='qwen-test', messages=[dict(role='user', content=[
        dict(type='image_url', image_url=dict(url='data:image/png;base64,' + base64.b64encode(image).decode())),
        dict(type='text', text=PROMPTS[task])])], **DECODE)


def vector(response):
    """Do not export generated text. Renormalize only the observed numeric tokens."""
    choice = response['choices'][0]
    content = choice['message']['content'].strip()
    if content not in '0123456789' or len(content) != 1:
        raise ValueError('Expected one rating')
    token = next(t for t in choice['logprobs']['content'] if t['token'] == content)
    weights = [0.] * 10
    for top in token['top_logprobs']:
        piece = top['token']
        if len(piece) == 1 and piece in '0123456789' and math.isfinite(top['logprob']):
            weights[int(piece)] += math.exp(top['logprob'])
    scale = sum(weights)
    if not math.isfinite(scale) or scale <= 0 or weights[int(content)] <= 0:
        raise ValueError('Missing digit distribution')
    return int(content), [round(v / scale, 7) for v in weights]


def collect(client, url, model, task, cases, directory):
    records = []
    for case, image in inputs(task, cases, directory / ARCHIVE.filename):
        start = monotonic()
        r = client.post(url+'/v1/chat/completions', json=request(image, task), timeout=240)
        r.raise_for_status()
        body = r.json()
        rating, scores = vector(body)
        row = dict(id=case['id'], digit=rating, scores=scores, sha256=digest(image),
                   tokens=body['usage']['prompt_tokens'], ms=round((monotonic()-start)*1000))
        records.append(row)
        print('TRIAL', task, model, row['id'], row['ms'], flush=True)
    return dict(schema='tehran-vlm-v1', model=model, name=MODELS[model][0], task=task,
                manifest=MANIFEST, runtime=files.ARCHIVE.sha256, digests=[s.sha256 for s in sources(model)],
                options=options(model), decode=DECODE, prompt=digest(PROMPTS[task].encode()), rows=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', choices=MODELS)
    parser.add_argument('task', choices=['both', *PROMPTS])
    parser.add_argument('directory', type=Path, help='Private work directory for pinned files')
    parser.add_argument('--download', action='store_true')
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(exist_ok=True, parents=True)
    if digest(CASES.read_bytes()) != MANIFEST:
        raise ValueError('Unexpected case manifest')
    cases = json.loads(CASES.read_bytes())
    binary = prepare(directory, args.model, args.task, args.download)
    with tempfile.TemporaryDirectory() as private:
        with server.serve(binary, directory/'model.gguf', directory/'vision.gguf', 19324,
                          private_home=Path(private), options=options(args.model)) as (client, url):
            for task in (list(PROMPTS) if args.task == 'both' else [args.task]):
                report = collect(client, url, args.model, task, cases, directory)
                data = json.dumps(report, separators=(',', ':'), allow_nan=False)
                with (directory / f'{args.model}-{task}.json').open('x') as stream:
                    stream.write(data + '\n')
                # Public numeric measurements only. Chunk for GitHub log line limits.
                for i in range(0, len(data), 2000):
                    print('TEHRAN_DIGITS', i, data[i:i+2000], flush=True)
                print('TEHRAN_SHA', digest(data.encode()), flush=True)


if __name__ == '__main__':
    main()
