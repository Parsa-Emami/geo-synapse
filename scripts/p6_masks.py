# SPDX-License-Identifier: MIT
"""Create or validate local reviewers' visible-sidewalk annotations on fixed Tehran previews."""
import argparse
from datetime import date
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from scripts import p6_data as data
from scripts.route_evidence import digest

SCHEMA = "tehran-visible-sidewalk-mask-v1"


def template():
    """New rows are explicitly unreviewed. No model output is used as a reference."""
    rows = [dict(id=r["id"], split=part, imageSha256=r["sha256"], maskSha256="",
                 reviewedBy="", reviewedOn="", maskLicense="", humanReviewed=False)
            for part, records in data.local_groups().items() for r in records]
    return dict(schema=SCHEMA, rows=rows)


def read_mask(path, row, expected_hash):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("Expected one bounded local mask PNG")
    raw = path.read_bytes()
    if digest(raw) != expected_hash:
        raise ValueError("Mask hash changed")
    with Image.open(BytesIO(raw), formats=["PNG"]) as mask:
        if (mask.mode != "L" or mask.n_frames != 1 or mask.size != (row["width"], row["height"])
                or mask.getexif().get(274, 1) != 1 or "transparency" in mask.info):
            raise ValueError("Use an upright, grayscale, aligned single-frame PNG")
        if not set(np.unique(mask)) <= {0, 1, 255}:
            raise ValueError("Label the visible sidewalk 1, negatives 0, and unknowns 255")
        target = np.asarray(mask.resize((data.EDGE, data.EDGE), Image.Resampling.NEAREST))
    if np.all(target == 255):
        raise ValueError("No valid pixels at network resolution")
    return target


def reviewed(manifest, *, require=data.SPLITS):
    """The file records a declaration, not independent verification of who made the mask."""
    raw = manifest.read_bytes()
    doc = json.loads(raw)
    if doc.get("schema") != SCHEMA or not isinstance(doc.get("rows"), list):
        raise ValueError("Unknown mask format")
    known = {r["id"]: (part, r) for part, rows in data.local_groups().items() for r in rows}
    result = {s: [] for s in data.SPLITS}
    seen = set()
    for entry in doc["rows"]:
        code = entry["id"]
        if type(code) is not int or code not in known or code in seen:
            raise ValueError("Unknown or duplicate image")
        seen.add(code)
        split, source = known[code]
        if entry["split"] != split or source["sha256"] != entry["imageSha256"]:
            raise ValueError("Incorrect source or split")
        if entry.get("humanReviewed") is not True or any(
                not isinstance(entry.get(k), str) or not entry[k].strip()
                for k in ("reviewedBy", "reviewedOn", "maskLicense", "maskSha256")):
            raise ValueError("Missing review declaration or attribution")
        day = date.fromisoformat(entry["reviewedOn"])
        if entry["reviewedOn"] != day.isoformat():
            raise ValueError("Use a YYYY-MM-DD review date")
        if day > date.today():
            raise ValueError("Review date cannot be in the future")
        labels = read_mask(manifest.parent / f"{code}.png", source, entry["maskSha256"])
        result[split].append((code, data.resize(data.local.preview(source)), labels))
    for split in require:
        classes = {int(v) for _, _, labels in result[split] for v in np.unique(labels)}
        if not {0, 1} <= classes:
            raise ValueError(f"Need positive and negative pixels within the {split} partition")
    return result, digest(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--template", action="store_true", help="Write a fresh manifest for local editing")
    args = parser.parse_args()
    if args.template:
        with args.manifest.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(template(), indent=2) + "\n")
    else:
        masks, checksum = reviewed(args.manifest)
        print(json.dumps(dict(sha256=checksum, images={k: len(v) for k, v in masks.items()})))
