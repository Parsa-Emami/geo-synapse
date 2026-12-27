# SPDX-License-Identifier: MIT
"""Offline tests of survey marginals and privacy boundaries."""
from io import StringIO
import json
import unittest

from scripts import london_context as london


HEADER = "response_id,image_num,item,rating,rating_n,demographic\n"


def ratings(person, photo, score):
    return "".join(f"{person},{photo},{item},{london.LABELS[score - 1]},{score},sensitive\n"
                   for item in london.ITEMS)


class LondonTests(unittest.TestCase):
    def test_distribution_weights_answers_without_retaining_individual_data(self):
        raw = HEADER + ratings("alice", "park", 1) + ratings("bob", "street", 5) + ratings("carol", "park", 3)
        output = london.summarize(StringIO(raw))
        self.assertEqual((output["respondents"], output["photo_count"], output["pairs"]), (3, 2, 3))
        self.assertEqual(output["respondents_per_photo_range"], [1, 2])
        self.assertEqual(output["items"]["safety"], dict(n=3, counts=[1, 0, 1, 0, 1], mean=3, median=3))
        for private in ("alice", "bob", "park", "street", "sensitive", "demographic", "response_id"):
            self.assertNotIn(private, json.dumps(output))

    def test_repeated_missing_or_inconsistent_items_fail(self):
        group = ratings("a", "p", 2)
        for bad in ("", group + group, group.split("\n", 1)[1], group.replace("safety", "other"),
                    group.replace("Disagree", "Agree"), group.replace(",2,", ",8,"),
                    group + ratings("b", "p", 1) + ratings("a", "q", 1)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                london.summarize(StringIO(HEADER + bad))
        with self.assertRaisesRegex(ValueError, "fields"):
            london.summarize(StringIO(HEADER.replace("image_num", "item")))
        with self.assertRaisesRegex(ValueError, "1.0.0"):
            london.build((HEADER + group).encode())

    def test_published_summary_uses_the_pinned_release_and_equal_item_denominators(self):
        data = json.loads(london.OUTPUT.read_bytes())
        self.assertEqual(data["schema"], "london-context-v1")
        self.assertEqual(data["ratings_sha256"], london.RATINGS_SHA256)
        self.assertEqual(data["license"], "CC-BY-SA-4.0")
        self.assertEqual(data["scale"], [1, 5])
        self.assertEqual((data["respondents"], data["photo_count"], data["ratings"]), (1440, 495, 86400))
        self.assertEqual(data["pairs"], data["respondents"] * data["photos_per_respondent"])
        self.assertEqual(data["respondents_per_photo_range"], [27, 64])
        self.assertEqual(tuple(data["items"]), london.ITEMS)
        self.assertEqual(data["items"]["safety"]["counts"], [938, 4155, 5881, 8928, 1698])
        for item in data["items"].values():
            self.assertEqual(set(item), {"counts", "mean", "median", "n"})
            counts = item["counts"]
            self.assertEqual(len(counts), 5)
            self.assertEqual(sum(counts), item["n"])
            self.assertEqual(item["n"], data["pairs"])
            self.assertEqual(item["mean"], sum(i * n for i, n in enumerate(counts, 1)) / data["pairs"])
            middle = int(item["median"])
            self.assertLess(sum(counts[:middle - 1]), item["n"] / 2)
            self.assertGreater(sum(counts[:middle]), item["n"] / 2)
