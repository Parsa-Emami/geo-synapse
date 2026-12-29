# SPDX-License-Identifier: MIT
"""Verify public counts, field worksheet geometry and private-free synthetic diagnostics."""
from copy import deepcopy
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from app.prompts.rubrics import INDICES_METADATA
from scripts import tehran_readiness as ready


CHOICE = dict(model=ready.MODELS[0], level="EXPERT", radius=100, coverage_floor=.70)


def seal(network, report):
    raw = json.dumps(report["manifest"], ensure_ascii=False, sort_keys=True).encode()
    network["cohort_id"] = report["cohort_id"] = sha256(raw).hexdigest()
    return raw


def synthetic():
    network = json.loads((ready.DATA.parent / "examples/network.json").read_bytes())
    network.update(dataset_split="main", assignments=[])
    station = network["station_id"]
    images, points = [], {}
    specs = [("A", 0, 55, "p1"), ("A", 20, 80, "p1"), ("A", 80, 120, "p2"),
             ("B", 20, 50, "p3"), ("C", 0, 60, "p4"), ("A", 30, 50, "p5")]
    predictions = {m: {} for m in ready.MODELS}
    for i, (sid, start, end, pid) in enumerate(specs):
        iid = f"private-photo-{i}"
        images.append(dict(image_id=iid, point_id=pid, azimuth_heading=90.0 * (i % 4),
                           sha256=sha256(iid.encode()).hexdigest(), source="FIELD_PHOTO",
                           reviewed_segment_id=sid, panorama_id=""))
        point = points.setdefault(pid, dict(type="Feature", geometry=dict(type="Point", coordinates=[51, 35+i/1e5]),
                                           properties=dict(images=0, station_id=station, point_id=pid,
                                                           dataset_split="main")))
        point["properties"]["images"] += 1
        network["assignments"].append(dict(image_id=iid, segment_id=sid, start_m=start, end_m=end))
        for m in ready.MODELS:
            predictions[m][iid] = {}
            for level in ready.PROMPT_LEVELS:
                score = {k: dict(score=3, is_judgeable=True, reason="private sample") for k in INDICES_METADATA}
                score.update(overall_quality=3, visual_evidence_summary="private sample")
                predictions[m][iid][level] = score
    predictions[ready.MODELS[1]][iid]["BASE"]["overall_quality"] = None
    manifest = dict(version=1, station_id=station, models=list(ready.MODELS), dataset_split="main", images=images,
                    coverage=dict(type="FeatureCollection", features=list(points.values())))
    report = dict(dataset_split="main", identity_check="verified", manifest=manifest, scores=predictions,
                  identities={m: dict(runtime="fixture", digest="test") for m in ready.MODELS},
                  indicators={"overall_quality": dict(common_image_ids=[p["image_id"] for p in images[:-1]])})
    seal(network, report)
    return network, report


class ReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = ready.public_readiness()

    def test_frozen_public_artifact_and_no_promotion_from_technical_evidence(self):
        released = json.loads((ready.DATA / "tehran-readiness.json").read_bytes())
        self.assertEqual(self.public, released)
        self.assertEqual(released["totals"], dict(stations=10, origin_checks=17, stations_with_mapped_origin=2,
                                                  field_verified=0, technical_views=5,
                                                  accepted_main_views=0, independent_units=0))
        for row in released["stations"]:
            self.assertEqual(row["p3"], "BLOCKED")
            self.assertEqual(row["p4"], "BLOCKED")
            self.assertIn("NO_MAIN_COHORT", row["blockers"])
            self.assertEqual(row["spatial"]["status"], "NO_INFERENCE")
            for radius in row["spatial"]["radii"]:
                self.assertIsNone(radius["supported"])
                self.assertEqual(radius["status"], "INSUFFICIENT_DATA")
            for scope in row["scopes"]:
                self.assertIsNone(scope["reviewed_coverage"])
                self.assertEqual(scope["mapped_reachable_m"] is None, not row["mapped_origins"])

    def test_close_and_even_zero_offsets_do_not_add_edges(self):
        stations = {r["name_fa"]: r for r in self.public["stations"]}
        a, b = stations["متروصادقیه"]["origins"]
        self.assertEqual((a["ref"], a["offset_m"], a["mapped_origin"]), ("2107", .8, False))
        self.assertEqual((b["ref"], b["mapped_origin"]), ("2108", True))
        ahang, = stations["آهنگ"]["origins"]
        self.assertEqual((ahang["offset_m"], ahang["shared_node"]), (0, True))
        self.assertFalse(ahang["mapped_origin"])
        self.assertEqual(ahang["check"], "verify_membership")
        self.assertEqual(stations["شهید همت"]["scopes"][1]["mapped_reachable_m"], 322.9)

    def test_projection_within_leg_or_endpoint_and_no_data(self):
        leg = [((35., 51.), (35., 51.01))]
        self.assertEqual(ready.nearest((35.001, 51.003), leg)["line_lon"], 51.003)
        self.assertEqual(ready.nearest((35.001, 51.02), leg)["line_lon"], 51.01)
        self.assertIsNone(ready.nearest((35., 51.), [])["offset_m"])

    def test_sheet_has_no_invented_answers_and_never_overwrites(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "visits.csv"
            ready.write_visits(self.public, path)
            self.assertEqual(path.read_text(encoding="utf-8-sig"),
                             (ready.DATA / "tehran-visits.csv").read_text(encoding="utf-8-sig"))
            with path.open(encoding="utf-8-sig", newline="") as stream:
                visits = list(csv.DictReader(stream))
            self.assertEqual(len(visits), 17)
            for row in visits:
                self.assertTrue(all(not row[k] for k in ("visit_date", "confirmed_origin", "side", "crossing",
                                                         "access", "scope_reviewed")))
            with self.assertRaises(FileExistsError):
                ready.write_visits(self.public, path)

    def test_scope_ignores_disconnected_outside_and_not_judgeable_views(self):
        network, report = synthetic()
        result = ready.main_diagnostics(network, report, **CHOICE)
        self.assertEqual(result["accepted_field_views"], 6)
        self.assertEqual(result["paired_views_in_scope"], 3)
        self.assertEqual(result["points"], 2)
        self.assertEqual(result["independent_units"], 2)
        self.assertEqual(result["rated_m"], 100.)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertNotIn("private", json.dumps(result))
        wide = ready.main_diagnostics(network, report, **dict(CHOICE, radius=300))
        self.assertEqual(wide["paired_views_in_scope"], 4)
        self.assertEqual(wide["rated_m"], 150.)
        self.assertIn("INSUFFICIENT_REVIEWED_COVERAGE", wide["blockers"])

    def test_nonjudgeable_bridge_prevents_false_independence(self):
        network, report = synthetic()
        views = report["manifest"]["images"]
        views[1]["panorama_id"] = views[5]["panorama_id"] = "same"
        views[5]["point_id"] = views[2]["point_id"]
        points = report["manifest"]["coverage"]["features"]
        points[-1]["properties"]["images"] -= 1
        points[1]["properties"]["images"] += 1
        seal(network, report)
        result = ready.main_diagnostics(network, report, **CHOICE)
        self.assertEqual(result["points"], 2)
        self.assertEqual(result["independent_units"], 1)
        self.assertEqual(result["spatial"]["status"], "SHARED_PANORAMA")

    def test_reject_wrong_split_stale_or_unreviewed_manifest(self):
        network, report = synthetic()
        bad = deepcopy(report)
        bad["dataset_split"] = "pilot"
        with self.assertRaisesRegex(ValueError, "main cohort"):
            ready.main_diagnostics(network, bad, **CHOICE)
        report["manifest"]["images"][0]["reviewed_segment_id"] = ""
        with self.assertRaisesRegex(ValueError, "manifest changed"):
            ready.main_diagnostics(network, report, **CHOICE)
        seal(network, report)
        with self.assertRaisesRegex(ValueError, "matching frozen"):
            ready.main_diagnostics(network, report, **CHOICE)

    def test_browser_number_normalization_and_bundle_integrity(self):
        network, report = synthetic()
        raw = seal(network, report)
        report["manifest"]["images"][1]["azimuth_heading"] = 90
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("validation-manifest.json", raw)
            result = ready.main_diagnostics(network, report, bundle=path, **CHOICE)
            self.assertEqual(result["points"], 2)
            report["manifest"]["images"][1]["azimuth_heading"] = 91
            with self.assertRaisesRegex(ValueError, "ZIP differs"):
                ready.main_diagnostics(network, report, bundle=path, **CHOICE)

    def test_geometry_support_and_variation_are_separate_from_count(self):
        points = [(35 + i * .0003, 51.) for i in range(20)]
        result = ready.spatial_status([2] * 20, points, 20)
        self.assertTrue(all(r["status"] == "CONSTANT_VALUES" for r in result["radii"]))
        result = ready.spatial_status([2, 3] * 10, points, 20)
        self.assertEqual(result["status"], "EXPLORATORY")
        self.assertTrue(all(r["supported"] == 20 for r in result["radii"]))
        self.assertNotIn("p_value", str(result))
