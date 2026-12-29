# SPDX-License-Identifier: MIT
"""Recover a small dated OSM screening baseline without publishing the source map."""
import argparse
import json
import tempfile
from pathlib import Path

from scripts.tehran_map import ROOT, boundaries, extract, finalize, write


def baseline(pbf, output):
    city, districts = boundaries(pbf)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        folder = work / "publish"
        folder.mkdir()
        info = extract(pbf, city, districts, folder, work)
        finalize(pbf, districts, folder, work, info)
        index = json.loads((folder / "index.json").read_bytes())
    # Scores from today's model are not historical evidence.
    for point in index["candidates"]:
        point.pop("priority")
        point.pop("linkScore", None)
    write(output, {k: index[k] for k in ("timestamp", "sha256", "attribution", "candidates")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf", type=Path, help="Archived Geofabrik Iran .osm.pbf")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/open-data/tehran-baseline.json")
    args = parser.parse_args()
    baseline(args.pbf, args.output)
