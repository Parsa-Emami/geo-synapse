# SPDX-License-Identifier: MIT
"""Rebuild the public Mumbai photo manifest and respondent-balanced image summaries."""
import argparse
import csv
from collections import defaultdict
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from statistics import fmean, median


DOI = "10.17632/3hrb6gsgyn.2"
ATTRIBUTES = ("safe", "lively", "beautiful", "wealthy", "depressing", "boring")
RATINGS_SHA256 = "826c25ca7931bcb720333a4331b1cb6cf7cfd14980a592bff39d2b3b4513e805"
MANIFEST_SHA256 = "53e9f1abae273b51d7cef63f7e0389a75fa5c86667602ad5e730150df984b5ff"
OPEN_DATA = Path(__file__).resolve().parents[1] / "docs" / "open-data"


def encode(data):
    return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()


def manifest(metadata):
    """Pin only stable download properties, ignoring dynamic counters and expiry fields."""
    if (metadata["version"] != 2 or metadata["doi"]["id"] != DOI
            or metadata["data_licence"]["short_name"] != "CC BY 4.0"):
        raise ValueError("Expected the CC BY 4.0 Mumbai v2 release.")
    rows = []
    for item in metadata["files"]:
        filename = item["filename"]
        details = item["content_details"]
        if filename.endswith(".jpg"):
            rows.append(dict(source="mumbai", id=filename[:-4], url=details["download_url"],
                             bytes=details["size"], sha256=details["sha256_hash"]))
    rows.sort(key=lambda row: int(row["id"]))
    if (len(rows) != 200 or len({row["sha256"] for row in rows}) != 200
            or [row["id"] for row in rows] != list(map(str, range(200)))):
        raise ValueError("Expected distinct photos 0.jpg through 199.jpg.")
    if sha256(encode(rows)).hexdigest() != MANIFEST_SHA256:
        raise ValueError("Photo manifest changed. Review the upstream release.")
    return rows


def summarize(raw, photo_ids):
    reader = csv.reader(StringIO(raw.decode("utf-8-sig")))
    if next(reader, None) != ["S.no", "Ann_no", "Clip_number", *(a.upper() for a in ATTRIBUTES)]:
        raise ValueError("Unexpected ratings header.")
    photos = {pid: defaultdict(list) for pid in photo_ids}
    invalid = dict.fromkeys(ATTRIBUTES, 0)
    rows = 0
    for rows, row in enumerate(reader, 1):
        if len(row) != 3 + len(ATTRIBUTES) or row[0] != str(rows):
            raise ValueError("Malformed or missing ratings row.")
        _, rater, pid, *ratings = row
        if pid not in photos or not rater.isdecimal():
            raise ValueError("Unknown photo or missing respondent.")
        photos[pid][rater].append(tuple(map(int, ratings)))

    images = []
    for pid, raters in photos.items():
        attributes = {}
        for i, attribute in enumerate(ATTRIBUTES):
            votes = []
            for responses in raters.values():
                # Remove bad cells first. Repeated judgments by one respondent get one vote.
                valid = [r[i] for r in responses if 1 <= r[i] <= 7]
                invalid[attribute] += len(responses) - len(valid)
                if valid:
                    votes.append(fmean(valid))
            if not votes:
                raise ValueError("Missing image or attribute reference.")
            center = median(votes)
            attributes[attribute] = dict(n=len(votes), mean=fmean(votes), median=center,
                                         sum_abs_deviation=sum(abs(v - center) for v in votes))
        images.append(dict(id=pid, attributes=attributes))
    repeats = [sum(len(v) > 1 for v in raters.values()) for raters in photos.values()]
    audit = dict(input_rows=rows, raters=len({r for group in photos.values() for r in group}),
                 distinct_photo_rater_pairs=sum(map(len, photos.values())),
                 repeated_photo_rater_pairs=sum(repeats), photos_with_repeats=sum(n > 0 for n in repeats),
                 discarded_out_of_scale=invalid)
    return audit, images


def build(metadata, raw):
    photos = manifest(metadata)
    if sha256(raw).hexdigest() != RATINGS_SHA256:
        raise ValueError("Expected the unmodified image_perception_inputs.csv v2.")
    audit, images = summarize(raw, [row["id"] for row in photos])
    human = dict(schema="mumbai-human-v1", source="mumbai", doi=DOI,
                 manifest_sha256=MANIFEST_SHA256, ratings_sha256=RATINGS_SHA256,
                 scale=[1, 7], attributes=list(ATTRIBUTES), audit=audit, images=images)
    compact = json.dumps(human, separators=(",", ":"), allow_nan=False) + "\n"
    return {"mumbai-inputs.json": encode(photos), "mumbai-human.json": compact.encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", required=True, type=Path, help="Mendeley dataset JSON including files")
    parser.add_argument("--ratings", required=True, type=Path, help="Original image_perception_inputs.csv")
    parser.add_argument("--output-dir", type=Path, default=OPEN_DATA)
    parser.add_argument("--check", action="store_true", help="Verify existing files without writing")
    args = parser.parse_args()
    outputs = build(json.loads(args.metadata.read_bytes()), args.ratings.read_bytes())
    if not args.check:
        args.output_dir.mkdir(parents=True, exist_ok=True)
    for filename, content in outputs.items():
        path = args.output_dir / filename
        if args.check:
            if path.read_bytes() != content:
                raise ValueError(f"Rebuilt output differs from {filename}.")
        else:
            path.write_bytes(content)
        print(sha256(content).hexdigest(), filename)


if __name__ == "__main__":
    main()
