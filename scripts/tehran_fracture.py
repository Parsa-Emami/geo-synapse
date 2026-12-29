# SPDX-License-Identifier: MIT
"""Reproduce the lightweight surface-crack segmenter. No network or model downloads."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

NJ_SOURCE = 'https://zenodo.org/records/6526409'
NJ_SHA = '24b272c1cb07bb3f50f463bdb9e6eadf2e8ed434c9a93a4ac4da081ddd398945'
SEED = 20261229
EDGE = 256
GRID = np.arange(1, 20) / 20


def sha(path):
    with path.open('rb') as data:
        return hashlib.file_digest(data, 'sha256').hexdigest()


def part(i):
    if not 0 <= i < 156:
        raise ValueError('Unknown frame')
    return 'train' if i < 101 else 'validation' if i < 120 else 'test'


def tiles(im):
    # Each frame contributes exactly four disjoint tiles to a single partition.
    return im.reshape(2, EDGE, 2, EDGE).transpose(0, 2, 1, 3).reshape(4, 1, EDGE, EDGE)


def counts(prob, labels, grid):
    if prob.shape != labels.shape or not np.isfinite(prob).all() or prob.min() < 0 or prob.max() > 1:
        raise ValueError('Invalid probabilities')
    # Bucket once, then accumulate true and false positives at all thresholds.
    idx = np.searchsorted(grid, prob.ravel(), side='right')
    pos = labels.ravel().astype(bool)
    def total(where):
        return np.bincount(idx[where], minlength=len(grid)+1)[::-1].cumsum()[::-1][1:]
    tp, fp = total(pos), total(~pos)
    return np.stack([tp, fp, pos.sum()-tp], axis=-1)


def metrics(row):
    tp, fp, fn = map(int, row)
    def ratio(n, d):
        return round(n/d, 6) if d else None
    return dict(tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                f1=ratio(2*tp, 2*tp+fp+fn))


def read_nj(path):
    import libarchive
    if sha(path) != NJ_SHA:
        raise ValueError('Wrong archive')
    images, masks = {}, {}
    original = {}
    hashes = set()
    groups = {}
    with libarchive.file_reader(str(path)) as data:
        for row in data:
            name = row.pathname.replace('\\', '/')
            match = re.fullmatch(r'CrackNJ156_(Img|GT)/([A-Za-z0-9_-]+)\.png', name)
            if not match:
                continue
            group, number = match.groups()
            # The archive renumbers images but retains original mask stems in order.
            i = int(number) if group == 'Img' else len(masks)
            if group == 'GT' and groups.setdefault(number.rsplit('_',1)[0], part(i)) != part(i):
                raise ValueError('Source scene crosses partitions')
            part(i)
            target = images if group == 'Img' else masks
            if i in target or not 0 < row.size < 20_000_000:
                raise ValueError('Duplicate member or unexpected size')
            raw = b''.join(row.get_blocks())
            with Image.open(BytesIO(raw), formats=['PNG']) as image:
                if original.setdefault(i, image.size) != image.size:
                    raise ValueError('Image and mask must be aligned')
                if target is images:
                    fingerprint = hashlib.sha256(image.convert('RGB').tobytes()).digest()
                    if fingerprint in hashes:
                        raise ValueError('Duplicate pixels')
                    hashes.add(fingerprint)
                    img = image.convert('L').resize((512,512), Image.Resampling.BILINEAR)
                    target[i] = tiles(np.array(img))
                else:
                    mono = image.convert('L')
                    if mono.getextrema()[0] >= 128:
                        raise ValueError('Unexpected mask levels')
                    resized = mono.resize((512,512), Image.Resampling.NEAREST)
                    target[i] = tiles((np.asarray(resized)>=128).astype(np.uint8))
    if images.keys() != set(range(156)) or images.keys() != masks.keys():
        raise ValueError('Expected 156 complete pairs')
    return {s: tuple(np.concatenate([d[i] for i in range(156) if part(i)==s]) for d in (images,masks))
            for s in ('train','validation','test')}


def network():
    import torch
    from torch import nn

    def block(a, b):
        return nn.Sequential(nn.Conv2d(a, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(),
                             nn.Conv2d(b, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU())

    class SurfaceNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.a = block(1, 8)
            self.b = block(8, 16)
            self.c = block(16, 24)
            self.pool = nn.MaxPool2d(2)
            self.up = nn.Upsample(scale_factor=2, mode='nearest')
            self.d = block(40, 12)
            self.e = block(20, 8)
            self.out = nn.Conv2d(8, 1, 1)

        def forward(self, x):
            a = self.a(x)
            b = self.b(self.pool(a))
            c = self.c(self.pool(b))
            d = self.d(torch.cat([self.up(c), b], 1))
            return self.out(self.e(torch.cat([self.up(d), a], 1)))
    return SurfaceNet()


def score(dataset, run, grid):
    x, y = dataset
    total = np.zeros((len(grid), 3), dtype=np.int64)
    for j in range(0,len(x),4):
        p = run(x[j:j+4].astype(np.float32)/255)
        total += counts(p, y[j:j+4], grid)
    return total


def train(data, output, epochs):
    import torch
    from torch.nn import functional as F
    from copy import deepcopy

    torch.manual_seed(SEED)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(3)
    net = network().to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=.0025)
    x, y = [torch.from_numpy(k) for k in data['train']]
    best, state, threshold, epoch = -1., None, None, None
    pos_weight = torch.tensor(6.)
    history = []
    for e in range(epochs):
        net.train()
        for batch in torch.randperm(len(x)).split(10):
            inputs = x[batch].float()/255
            target = y[batch].float()
            # Identical rotation and reflection for the image and its human label.
            k = int(torch.randint(0,4,(1,)))
            inputs, target = [a.rot90(k, (2,3)) for a in (inputs,target)]
            if torch.rand(()) < .5:
                inputs, target = inputs.flip(3), target.flip(3)
            inputs = (inputs * (.8+.4*torch.rand(())) + .15*torch.rand(())-.075).clamp(0,1)
            logits = net(inputs.contiguous(memory_format=torch.channels_last))
            prob = torch.sigmoid(logits)
            dice = 1-(2*(prob*target).sum()+1)/(prob.sum()+target.sum()+1)
            loss = F.binary_cross_entropy_with_logits(logits,target,pos_weight=pos_weight)+dice
            opt.zero_grad()
            loss.backward()
            opt.step()
        net.eval()
        with torch.inference_mode():
            result = score(data['validation'],lambda x:torch.sigmoid(net(torch.from_numpy(x))).numpy(),GRID)
        options = [metrics(r) for r in result]
        i = max(range(len(GRID)), key=lambda i:options[i]['f1'])
        history.append(dict(epoch=e+1, threshold=float(GRID[i]), **options[i]))
        print(history[-1],flush=True)
        if options[i]['f1'] > best:
            best, epoch, threshold, state = options[i]['f1'], e+1, float(GRID[i]), deepcopy(net.state_dict())
    net.load_state_dict(state)
    graph = torch.nn.Sequential(net,torch.nn.Sigmoid()).eval()
    torch.onnx.export(graph, torch.zeros(1,1,EDGE,EDGE), str(output), opset_version=17,
                      input_names=['gray'], output_names=['crack'], dynamo=False)
    return dict(threshold=threshold, selected_epoch=epoch, validation_history=history,
                parameters=sum(p.numel() for p in net.parameters()))


def runner(path):
    import onnxruntime as ort
    ort.disable_telemetry_events()
    cfg = ort.SessionOptions()
    cfg.intra_op_num_threads = 2
    session = ort.InferenceSession(str(path),cfg,providers=['CPUExecutionProvider'])
    return lambda x: np.concatenate([session.run(['crack'],{'gray':a[None]})[0] for a in x])


def evaluate(data, model, threshold):
    run = runner(model)
    return {s:dict(frames=len(x)//4, positive_pixels=int(y.sum()),
                   **metrics(score((x,y),run,[threshold])[0])) for s,(x,y) in data.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--epochs',type=int,default=12,choices=range(1,51))
    args = parser.parse_args()
    args.directory.mkdir(parents=True,exist_ok=False)
    model = args.directory/'fracture.onnx'
    print('Verifying the public image-mask pairs',flush=True)
    data = read_nj(args.archive)
    print({s:(x.shape,int(y.sum())) for s,(x,y) in data.items()},flush=True)
    fit = train(data,model,args.epochs)
    report = dict(schema='surface-mask-v1',source=NJ_SOURCE,archive=NJ_SHA,seed=SEED,sha256=sha(model),
                  splits=evaluate(data,model,fit['threshold']),**fit)
    (args.directory/'fracture.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(report['splits'],flush=True)


if __name__=='__main__':
    main()
