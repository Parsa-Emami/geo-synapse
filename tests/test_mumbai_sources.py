# SPDX-License-Identifier: MIT
"""Offline checks for the released aggregate, without packaging any individual responses."""
from hashlib import sha256
import json
import unittest

from scripts import mumbai_sources as source


HEADER = b"S.no,Ann_no,Clip_number,SAFE,LIVELY,BEAUTIFUL,WEALTHY,DEPRESSING,BORING\n"


def metadata():
    inputs = json.loads((source.OPEN_DATA / "mumbai-inputs.json").read_bytes())
    files = [dict(filename=row["id"] + ".jpg",
                  content_details=dict(download_url=row["url"], size=row["bytes"],
                                       sha256_hash=row["sha256"], download_expiry_time="ignored"))
             for row in reversed(inputs)]
    return dict(version=2, doi=dict(id=source.DOI), data_licence=dict(short_name="CC BY 4.0"), files=files)


class MumbaiSourcesTests(unittest.TestCase):
    def test_duplicate_and_invalid_votes_are_handled_per_attribute(self):
        # The two submissions of respondent 42 contribute just one equally weighted vote.
        raw = (HEADER + b"1,42,0,1,8,3,4,5,6\n2,42,0,2,6,3,4,5,6\n"
               b"3,43,0,7,2,3,4,5,6\n4,44,0,0,1,3,4,5,6\n")
        audit, images = source.summarize(raw, ["0"])
        self.assertEqual(audit["distinct_photo_rater_pairs"], 3)
        self.assertEqual(audit["repeated_photo_rater_pairs"], 1)
        self.assertEqual(audit["discarded_out_of_scale"]["safe"], 1)
        self.assertEqual(audit["discarded_out_of_scale"]["lively"], 1)
        first = images[0]["attributes"]
        self.assertEqual(first["safe"], dict(n=2, mean=4.25, median=4.25, sum_abs_deviation=5.5))
        self.assertEqual(first["lively"], dict(n=3, mean=3, median=2, sum_abs_deviation=5))

    def test_malformed_unlinked_or_incomplete_ratings_fail(self):
        valid = b"1,42,0,1,2,3,4,5,6\n"
        for data in (b"", HEADER, HEADER + valid + valid, HEADER + valid.replace(b",0,", b",99,"),
                     HEADER + valid.replace(b",42,", b",,"), HEADER + b"1,42,0,1,2,3,4,5\n",
                     HEADER + b"1,42,0,8,2,3,4,5,6\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                source.summarize(data, ["0"])
        with self.assertRaises(ValueError):
            source.summarize(HEADER + valid, ["0", "1"])

    def test_manifest_is_pinned_and_independent_of_listing_order(self):
        data = metadata()
        photos = source.manifest(data)
        self.assertEqual([r["id"] for r in photos], list(map(str, range(200))))
        self.assertEqual(sum(r["bytes"] for r in photos), 672247688)
        with self.assertRaisesRegex(ValueError, "unmodified"):
            source.build(data, HEADER)
        for field in ("size", "download_url", "sha256_hash"):
            changed = metadata()
            changed["files"][0]["content_details"][field] = "changed"
            with self.subTest(field=field), self.assertRaises(ValueError):
                source.manifest(changed)
        for changed in (dict(data, version=1), dict(data, files=data["files"][:-1]),
                        dict(data, data_licence={"short_name": "unknown"})):
            with self.assertRaises(ValueError):
                source.manifest(changed)

    def test_every_photo_has_only_aggregate_references(self):
        manifest = (source.OPEN_DATA / "mumbai-inputs.json").read_bytes()
        raw = (source.OPEN_DATA / "mumbai-human.json").read_bytes()
        self.assertLess(len(raw), 100_000)
        self.assertEqual(sha256(raw).hexdigest(),
                         "1f2f2fbce39f8dae9d087e64db348f92faf3b6beb6ed54793853e09479f33b72")
        human = json.loads(raw)
        self.assertEqual(sha256(manifest).hexdigest(), human["manifest_sha256"])
        self.assertEqual(human["ratings_sha256"], source.RATINGS_SHA256)
        self.assertEqual(human["audit"], dict(input_rows=1787, raters=73, distinct_photo_rater_pairs=1753,
                         repeated_photo_rater_pairs=34, photos_with_repeats=32,
                         discarded_out_of_scale=dict(dict.fromkeys(source.ATTRIBUTES, 0), safe=1)))
        self.assertEqual([r["id"] for r in json.loads(manifest)], [r["id"] for r in human["images"]])
        counts = dict.fromkeys(source.ATTRIBUTES, 0)
        for image in human["images"]:
            self.assertEqual(set(image), {"id", "attributes"})
            self.assertEqual(tuple(image["attributes"]), source.ATTRIBUTES)
            for key, stat in image["attributes"].items():
                self.assertEqual(set(stat), {"n", "mean", "median", "sum_abs_deviation"})
                self.assertTrue(8 <= stat["n"] <= 14)
                self.assertTrue(1 <= stat["mean"] <= 7 and 1 <= stat["median"] <= 7)
                self.assertTrue(0 <= stat["sum_abs_deviation"] <= 6 * stat["n"])
                counts[key] += stat["n"]
        self.assertEqual(counts, dict(dict.fromkeys(source.ATTRIBUTES, 1753), safe=1752))
