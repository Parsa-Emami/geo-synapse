# SPDX-License-Identifier: MIT
"""Convert local GeoSynapse brush drawings to a private review.json and aligned PNGs."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from scripts import p6_masks as masks
from scripts.route_evidence import digest

SCHEMA = "tehran-mask-drawing-v1"
DECLARATION = ("reviewedBy", "reviewedOn", "maskLicense", "humanReviewed")
FIELDS = {"schema", "id", "imageSha256", "width", "height", "runs", *DECLARATION}


def unique_fields(pairs):
    parsed = dict(pairs)
    if len(parsed) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return parsed


def rasterize(runs, width, height):
    """Decode sorted horizontal runs. Untouched areas must remain unlabelled."""
    if not isinstance(runs, list) or not 1 <= len(runs) <= width * height:
        raise ValueError("Missing or excessive drawing runs")
    labels = np.full((height, width), 255, np.uint8)
    previous, end = -1, 0
    for run in runs:
        if not isinstance(run, list) or len(run) != 4 or any(type(n) is not int for n in run):
            raise ValueError("Expected [row, start, length, class] integer runs")
        y, x, length, value = run
        if (not 0 <= y < height or not 0 <= x < width or not 1 <= length <= width - x
                or value not in (0, 1) or y < previous or (y == previous and x < end)):
            raise ValueError("Drawing runs must be ordered, in bounds and nonoverlapping, with labels 0 or 1")
        previous, end = y, x + length
        labels[y, x:end] = value
    return Image.fromarray(labels)


def convert(destination, drawings):
    if destination.is_symlink() or destination.exists():
        raise FileExistsError("Choose a new review directory")
    index = {row["id"]: (part, row) for part, rows in masks.data.local_groups().items() for row in rows}
    if not 1 <= len(drawings) <= len(index):
        raise ValueError("Expected one drawing per selected Tehran preview")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as work:
        folder = Path(work) / "review"
        folder.mkdir(mode=0o700)
        entries = []
        for drawing in drawings:
            if drawing.is_symlink() or not drawing.is_file() or drawing.stat().st_size > 32 * 1024 * 1024:
                raise ValueError("Expected a bounded local drawing file")
            item = json.loads(drawing.read_bytes(), object_pairs_hook=unique_fields)
            if not isinstance(item, dict) or set(item) != FIELDS or item["schema"] != SCHEMA:
                raise ValueError("Unrecognized drawing schema")
            code = item["id"]
            if type(code) is not int or code not in index:
                raise ValueError("Unknown or duplicate drawing ID")
            split, source = index.pop(code)
            if (item["imageSha256"] != source["sha256"] or
                    any(type(item[k]) is not int or item[k] != source[k] for k in ("width", "height"))):
                raise ValueError("Wrong preview hash or dimensions")
            path = folder / f"{code}.png"
            rasterize(item["runs"], source["width"], source["height"]).save(path, format="PNG")
            entries.append(dict(id=code, split=split, imageSha256=source["sha256"], maskSha256=digest(path.read_bytes()),
                                **{key: item[key] for key in DECLARATION}))
        # Sorted IDs make input filenames and shell argument order irrelevant.
        doc = dict(schema=masks.SCHEMA, rows=sorted(entries, key=lambda r: r["id"]))
        manifest = folder / "review.json"
        manifest.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        # Permit incremental collection. Training still requires all three complete partitions.
        masks.reviewed(manifest, require=())
        folder.rename(destination)
    return destination / "review.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New private review directory")
    parser.add_argument("drawings", type=Path, nargs="+", help="JSON drawings exported by the browser")
    args = parser.parse_args()
    print(convert(args.destination, args.drawings))
