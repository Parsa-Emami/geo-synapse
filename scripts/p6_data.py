# SPDX-License-Identifier: MIT
"""Retrieve pinned COCO image/mask pairs and validate the Tehran weak point partitions."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile
import zlib

import numpy as np
from PIL import Image
import requests

from scripts import coco_green as coco, tehran_fit as local
from scripts.route_evidence import DATA, digest

MANIFEST = DATA / "p6-coco.json"
EDGE = 192
PAVEMENT = 191  # broad paved surfaces, including some stations and plazas
ROAD = 149
SPLITS = ("train", "tune", "test")


def groups(document):
    """Select CC BY 2.0 images. Keep COCO's positive and road-only strata separate."""
    labels = {r["id"]: r["name"] for r in document["categories"]}
    licenses = {r["id"]: r["url"] for r in document["licenses"]}
    if (labels[PAVEMENT] != "pavement-merged" or labels[ROAD] != "road"
            or licenses[4] != "http://creativecommons.org/licenses/by/2.0/"):
        raise ValueError("COCO categories or licenses changed")
    images = {i["id"]: i for i in document["images"]}
    strata = {"pavement": [], "road": []}
    for ann in document["annotations"]:
        im = images[ann["image_id"]]
        if im["license"] != 4:
            continue
        area = Counter()
        for segment in ann["segments_info"]:
            if not segment["iscrowd"]:
                area[segment["category_id"]] += segment["area"]
        size = im["width"] * im["height"]
        if area[PAVEMENT] * 100 >= size:
            strata["pavement"].append((im, ann))
        elif area[ROAD] * 100 >= size and area[PAVEMENT] == 0:
            strata["road"].append((im, ann))

    for label, pairs in strata.items():
        if len(pairs) != {"pavement": 132, "road": 27}[label]:
            raise ValueError("Unexpected number of source images")
        train, tune = {"pavement": (102, 13), "road": (21, 3)}[label]
        ordered = sorted(pairs, key=lambda p: digest(f"p6-{p[0]['id']}".encode()))
        for i, (im, ann) in enumerate(ordered):
            split = "train" if i < train else ("tune" if i < train + tune else "test")
            yield im, ann, split, label


def reference(png, size, segments):
    """Decode RGB segment IDs. Crowd and void remain 255 and never enter the loss."""
    with Image.open(BytesIO(png), formats=["PNG"]) as mask:
        if mask.mode != "RGB" or mask.size != size or mask.n_frames != 1:
            raise ValueError("Inconsistent annotation dimensions")
        rgb = np.asarray(mask, dtype=np.uint32)
    ids = rgb[..., 0] + (rgb[..., 1] << 8) + (rgb[..., 2] << 16)
    unique, counts = np.unique(ids, return_counts=True)
    actual = {int(k): int(n) for k, n in zip(unique, counts, strict=True) if k != 0}
    if not actual or len(actual) != len(segments) or actual != {s["id"]: s["area"] for s in segments}:
        raise ValueError("COCO RGB masks do not match segment metadata")
    truth = np.full(ids.shape, 255, dtype=np.uint8)
    for segment in segments:
        if not segment["iscrowd"]:
            truth[ids == segment["id"]] = int(segment["category_id"] == PAVEMENT)
    return Image.fromarray(truth)


def inputs(directory, *, fetch=False, review=False):
    """Read the two bounded ZIP ranges used by the COCO study. Never extract remote paths."""
    if review and fetch:
        raise ValueError("Inspect local input files when reviewing a new source list")
    expected = {} if review else {r["id"]: r for r in json.loads(MANIFEST.read_bytes())["images"]}
    if not review and len(expected) != 159:
        raise ValueError("Incomplete COCO manifest")
    with requests.Session() as client:
        client.auth = lambda r: r
        client.headers.update({"User-Agent": "GeoSynapse research on public data", "Accept-Encoding": "identity"})
        if fetch:
            directory.mkdir(parents=True, exist_ok=True)
        handle = client if fetch else None

        def member(kind):
            start, size, sha = coco.RANGES[kind]
            name = f"panoptic_val2017.{kind}.deflate"
            return zlib.decompress(coco._file(directory, handle, name, size, sha, offset=start), -15)

        with ZipFile(BytesIO(member("zip"))) as archive:
            for im, ann, split, stratum in groups(json.loads(member("json"))):
                name = f"{im['id']:012d}"
                if im["file_name"] != name + ".jpg" or ann["file_name"] != name + ".png":
                    raise ValueError("Unexpected source name")
                if review:
                    jpeg = (directory / im["file_name"]).read_bytes()
                else:
                    pinned = expected[im["id"]]
                    jpeg = coco._file(directory, handle, im["file_name"], pinned["bytes"], pinned["sha256"])
                png = archive.read("panoptic_val2017/" + ann["file_name"])
                with Image.open(BytesIO(jpeg), formats=["JPEG"]) as raw:
                    if raw.size != (im["width"], im["height"]) or getattr(raw, "n_frames", 1) != 1:
                        raise ValueError("Unexpected photo dimensions")
                    image = raw.convert("RGB")
                mask = reference(png, image.size, ann["segments_info"])
                row = dict(id=im["id"], split=split, stratum=stratum, bytes=len(jpeg), sha256=digest(jpeg),
                           maskSha256=digest(png), source=im["flickr_url"])
                if not review and row != expected[im["id"]]:
                    raise ValueError("COCO image, mask, provenance or split changed")
                yield row, image, mask


def local_groups():
    """Use the rain-augmented split unchanged, including all 29 unseen station photos."""
    original = local.cohort()
    groups = {
        "train": [r for r in original if r["split"] == "train" or r["id"] in local.STREETS],
        "tune": [r for r in original if r["split"] == "tune"],
        "test": local.extra_cohort(original),
    }
    prior = json.loads((DATA / "tehran-extra-fit.json").read_bytes())
    for part, rows in groups.items():
        key = "extra" if part == "test" else part
        if prior["groupIds"][key] != [r["id"] for r in rows]:
            raise ValueError("Local station partitions changed")
    return groups


def point_target(row):
    """One label per sampled pixel, no dilation into unknown areas."""
    labels = np.full((EDGE, EDGE), 255, dtype=np.uint8)
    for tag, pairs in row["tags"].items():
        for x, y in pairs:
            col = int((x + .5) * EDGE / row["width"])
            line = int((y + .5) * EDGE / row["height"])
            if labels[line, col] != 255:
                raise ValueError("Point collision at network resolution")
            labels[line, col] = int(tag == "walk")
    return labels


def prepare(directory):
    result = {s: {"tehran": [], "coco": []} for s in SPLITS}
    for row, image, mask in inputs(directory):
        labels = np.asarray(mask.resize((EDGE, EDGE), Image.Resampling.NEAREST))
        result[row["split"]]["coco"].append((row["id"], resize(image), labels))
    for split, rows in local_groups().items():
        for r in rows:
            result[split]["tehran"].append((r["id"], resize(local.preview(r)), point_target(r)))
    return result


def resize(image):
    return np.asarray(image.resize((EDGE, EDGE), Image.Resampling.BILINEAR)).transpose(2, 0, 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--download", action="store_true")
    action.add_argument("--review", type=Path, help="Build a NEW manifest from local source JPEGs and pinned ZIP ranges")
    args = parser.parse_args()
    records = [r for r, _, _ in inputs(args.directory, fetch=args.download, review=args.review is not None)]
    if args.review:
        metadata = dict(schema="p6-coco-v1", annotationSource=coco.ARCHIVE,
                        annotationLicense="CC BY 4.0", imageLicense="CC BY 2.0", images=records)
        with args.review.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(metadata, indent=2) + "\n")
    print(Counter((r["split"], r["stratum"]) for r in records))
