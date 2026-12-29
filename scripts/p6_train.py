# SPDX-License-Identifier: MIT
"""Train a compact CPU encoder-decoder on public pavement masks and Tehran point labels."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

from scripts.p6_data import EDGE, prepare
from scripts.route_evidence import digest

SEED = 72026
PRETRAIN = 10
ADAPT = 20


class Block(nn.Sequential):
    """Depthwise-separable two-layer stage with a stride-2 or same-size output."""

    def __init__(self, cin, cout, stride=1):
        super().__init__(
            nn.Conv2d(cin, cin, 3, stride, 1, groups=cin, bias=False), nn.BatchNorm2d(cin),
            nn.Conv2d(cin, cout, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(),
            nn.Conv2d(cout, cout, 3, 1, 1, groups=cout, bias=False), nn.BatchNorm2d(cout),
            nn.Conv2d(cout, cout, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(),
        )


class Sidewalk(nn.Module):
    def __init__(self):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv2d(3, 12, 5, 2, 2, bias=False), nn.BatchNorm2d(12))
        # Compact positional prior. The learned gain varies between channels.
        self.register_buffer("height", torch.linspace(-1, 1, EDGE // 2).reshape(1, 1, EDGE // 2, 1))
        self.gain = nn.Parameter(torch.linspace(-.4, .4, 12).reshape(1, 12, 1, 1))
        self.enc = nn.ModuleList([Block(12, 20, 2), Block(20, 28, 2), Block(28, 40, 2), Block(40, 48, 2)])
        self.dec = nn.ModuleList([Block(88, 32), Block(60, 24), Block(44, 16), Block(28, 12)])
        self.seg = nn.Conv2d(12, 1, 1)

    def logits(self, rgb):
        x = F.relu(self.stem(rgb * 2 - 1) + self.height * self.gain)
        skip = []
        for layer in self.enc:
            skip.append(x)
            x = layer(x)
        for layer, saved in zip(self.dec, reversed(skip), strict=True):
            x = layer(torch.cat((F.interpolate(x, scale_factor=2, mode="nearest"), saved), dim=1))
        return F.interpolate(self.seg(x), scale_factor=2, mode="bilinear", align_corners=False)

    def forward(self, rgb):
        return self.logits(rgb).sigmoid()


def tensors(samples):
    _, jpgs, labels = zip(*samples, strict=True)
    rgb = torch.from_numpy(np.stack(jpgs)).float() / 255
    return rgb, torch.from_numpy(np.stack(labels)).float().unsqueeze(1)


def draw(batch, ids):
    rgb, truth = (a[ids] for a in batch)
    n = len(ids)
    flip = torch.rand(n, 1, 1, 1) < .5
    rgb = torch.where(flip, rgb.flip(3), rgb)
    truth = torch.where(flip, truth.flip(3), truth)
    contrast = .8 + torch.rand(n, 1, 1, 1) * .4
    light = torch.rand(n, 1, 1, 1) * .28 - .14
    hue = torch.rand(n, 3, 1, 1) * .08 - .04
    return ((rgb - .5) * contrast + .5 + light + hue).clamp(0, 1), truth


def loss(logits, label):
    valid = label != 255
    goal = label == 1
    pixel = F.binary_cross_entropy_with_logits(logits, goal.float(), reduction="none", pos_weight=torch.tensor(2.))
    weight = valid / valid.sum(dim=(2, 3), keepdim=True).clamp_min(1)
    # Per-frame means give sparse photographs a contribution independent of point count.
    return (pixel * weight).sum() / len(logits)


@torch.no_grad()
def validation(net, batch):
    rgb, truth = batch
    outputs = torch.cat([net(chunk) for chunk in rgb.split(4)])
    valid = truth != 255
    return outputs[valid], truth[valid] == 1


def f1(pair, threshold):
    score, y = pair
    pred = score >= threshold
    return (2 * (pred & y).sum() / (pred.sum() + y.sum()).clamp_min(1)).item()


def fit(groups, out, *, reviewed_sha=None):
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    torch.use_deterministic_algorithms(True)
    net = Sidewalk().to(memory_format=torch.channels_last)
    coco, local = (tensors(groups["train"][key]) for key in ("coco", "tehran"))
    tune = [tensors(groups["tune"][key]) for key in ("coco", "tehran")]
    optimizer = torch.optim.AdamW(net.parameters(), lr=.003, weight_decay=.005)
    history = []
    best, best_net = None, None
    frames_needed = 3 * ((len(coco[0]) + 8) // 9)
    shuffles = (frames_needed + len(local[0]) - 1) // len(local[0])
    for epoch in range(1, PRETRAIN + ADAPT + 1):
        adapting = epoch > PRETRAIN
        lr = .003 if not adapting else (.0015 if epoch <= PRETRAIN + 12 else .0005)
        optimizer.param_groups[0]["lr"] = lr
        net.train()
        losses = []
        # Cycle enough independent shuffles, including for a small reviewed subset.
        local_order = torch.cat([torch.randperm(len(local[0])) for _ in range(shuffles)])
        for i, ids in enumerate(torch.randperm(len(coco[0])).split(9)):
            rgb, y = draw(coco, ids)
            n = len(ids)
            if adapting:
                frames, sparse = draw(local, local_order[3*i:3*i + 3])
                rgb, y = torch.cat([rgb, frames]), torch.cat([y, sparse])
            logits = net.logits(rgb.contiguous(memory_format=torch.channels_last))
            objective = loss(logits[:n], y[:n])
            if adapting:
                objective = objective + .75 * loss(logits[n:], y[n:])
            optimizer.zero_grad(set_to_none=True)
            objective.backward()
            optimizer.step()
            losses.append(objective.item())
        net.eval()
        external, tehran = [validation(net, batch) for batch in tune]
        candidates = []
        for step in range(20, 81, 5):
            threshold = step / 100.
            a, b = f1(external, threshold), f1(tehran, threshold)
            # Equal task weights. Favor local F1 and then cutoffs closer to 0.5 on ties.
            candidates.append(((a+b)/2, b, -abs(threshold-.5), a, threshold))
        key = max(candidates)
        mean, b, _, a, threshold = key
        history.append(dict(epoch=epoch, phase="adapt" if adapting else "pretrain",
                            trainLoss=round(float(np.mean(losses)), 6), lr=lr, threshold=threshold,
                            tuneCOCO=round(a, 6), tuneTehran=round(b, 6), criterion=round(mean, 6)))
        print(history[-1], flush=True)
        if adapting and (best is None or key[:3] > best[:3]):
            best, best_net, chosen = key, deepcopy(net.state_dict()), history[-1]
    net.load_state_dict(best_net)
    net.eval()
    onnx = out / "tehran-sidewalk.onnx"
    torch.onnx.export(net, torch.zeros((1, 3, EDGE, EDGE)), onnx, input_names=["rgb"],
                      output_names=["walk"], opset_version=17, dynamo=False)
    # Compare deployment scores with the PyTorch reference on independent validation photos.
    import onnxruntime as ort
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    runtime = ort.InferenceSession(onnx.read_bytes(), sess_options=options, providers=["CPUExecutionProvider"])
    deviation = 0.
    with torch.no_grad():
        for (frames, _) in tune:
            for frame in frames.split(1):
                score = runtime.run(["walk"], {"rgb": frame.numpy()})[0]
                deviation = max(deviation, float(np.abs(score - net(frame).numpy()).max()))
    if not np.isfinite(deviation) or deviation > 1e-4:
        raise ValueError("ONNX parity failure")
    record = dict(seed=SEED, torch=torch.__version__, numpy=np.__version__, ort=ort.__version__,
                  parameters=sum(p.numel() for p in net.parameters()), selected=chosen, history=history,
                  sha256=digest(onnx.read_bytes()), maxValidationDrift=deviation)
    if reviewed_sha is not None:
        record["reviewedManifestSha256"] = reviewed_sha
    (out / "training.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="Local COCO cache prepared with scripts.p6_data")
    cli.add_argument("output", type=Path, help="New directory for checkpoint and log")
    cli.add_argument("--reviewed", type=Path, help="Replace sparse Tehran training and tuning with reviewed masks")
    args = cli.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    data = prepare(args.directory)
    reviewed_sha = None
    if args.reviewed:
        from scripts.p6_masks import reviewed
        masks, reviewed_sha = reviewed(args.reviewed)
        for split in ("train", "tune"):
            data[split]["tehran"] = masks[split]
    # Do not provide test samples to the training procedure.
    fit({s: data[s] for s in ("train", "tune")}, args.output, reviewed_sha=reviewed_sha)
