# SPDX-License-Identifier: MIT
"""Publish only marginal London survey distributions. No images or model joins."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from statistics import median


DOI = "10.5281/zenodo.18619780"
RATINGS_SHA256 = "87a0bce13b949e3ad924bfc66d1525f29a2015beb368d9e3692ce253cbf81871"
OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "open-data" / "london-summary.json"
ITEMS = ("enjoyment", "aesthetics", "safety", "vibrancy")
LABELS = ("Strongly Disagree", "Disagree", "Neutral", "Agree", "Strongly Agree")


def summarize(stream):
    reader = csv.DictReader(stream)
    required = ("response_id", "image_num", "item", "rating", "rating_n")
    if not reader.fieldnames or any(reader.fieldnames.count(k) != 1 for k in required):
        raise ValueError("Missing or duplicate survey fields.")
    seen = defaultdict(set)
    answers = {key: Counter() for key in ITEMS}
    for row in reader:
        respondent, photo, item, label, number = (row[k] for k in required)
        if not respondent or not photo or item not in answers or number not in ("1", "2", "3", "4", "5"):
            raise ValueError("Invalid survey response.")
        score = int(number)
        if label != LABELS[score - 1]:
            raise ValueError("Response label and score disagree.")
        pair = seen[respondent, photo]
        if item in pair:
            raise ValueError("Repeated item for a respondent and photo.")
        pair.add(item)
        answers[item][score] += 1
    if not seen or any(len(items) != len(ITEMS) for items in seen.values()):
        raise ValueError("Missing respondent and photo ratings.")
    by_respondent = Counter(r for r, _ in seen)
    by_photo = Counter(p for _, p in seen)
    if len(set(by_respondent.values())) != 1:
        raise ValueError("Inconsistent number of photos per respondent.")
    items = {}
    for name, frequencies in answers.items():
        counts = [frequencies[i] for i in range(1, 6)]
        n = sum(counts)
        average = sum(i * count for i, count in enumerate(counts, 1)) / n
        items[name] = dict(n=n, counts=counts, mean=average, median=median(frequencies.elements()))
    return dict(respondents=len(by_respondent), photo_count=len(by_photo), ratings=len(seen) * len(ITEMS),
                pairs=len(seen), photos_per_respondent=next(iter(by_respondent.values())),
                respondents_per_photo_range=[min(by_photo.values()), max(by_photo.values())], items=items)


def build(raw):
    if sha256(raw).hexdigest() != RATINGS_SHA256:
        raise ValueError("Expected WarwickCIM ratings.csv from release 1.0.0.")
    stats = summarize(StringIO(raw.decode("utf-8-sig")))
    data = dict(schema="london-context-v1", source="london", doi=DOI, license="CC-BY-SA-4.0",
                ratings_sha256=RATINGS_SHA256, scale=[1, 5], **stats)
    return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ratings", required=True, type=Path, help="Original WarwickCIM ratings.csv")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true", help="Verify the summary without writing")
    args = parser.parse_args()
    content = build(args.ratings.read_bytes())
    if args.check:
        if content != args.output.read_bytes():
            raise ValueError("London summary differs from the rebuilt file.")
    else:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_bytes(content)
    print(sha256(content).hexdigest(), args.output.name)


if __name__ == "__main__":
    main()
