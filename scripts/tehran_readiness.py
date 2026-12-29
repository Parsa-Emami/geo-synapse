# SPDX-License-Identifier: MIT
"""Audit the ten open station candidates and optionally preflight one local main cohort."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from math import cos, radians
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from app.models.evaluation import PROMPT_LEVELS
from app.services.benchmark_service import MODELS, common_directions, mixed_segment_points, point_mean
from app.services.network_service import RADII
from app.services.paired_effects import _clusters
from app.services.sampling_service import haversine_distance
from app.services.spatial_service import _MIN_SUPPORTED, _RADII, spatial_sensitivity
from app.services.stop_audit import audit
from app.services.walk_report import analyze_walk
from scripts import station_profiles, tehran_views

DATA = station_profiles.STOPS.parent


def nearest(point, segments):
    """Approximate perpendicular projection within the local box. Never create a link."""
    lat, lon = point
    scale = cos(radians(lat))
    best = None
    for a, b in segments:
        dy, dx = b[0] - a[0], (b[1] - a[1]) * scale
        norm = dx * dx + dy * dy
        if not norm:
            continue
        t = max(0., min(1., ((lat - a[0]) * dy + (lon - a[1]) * scale * dx) / norm))
        target = (a[0] + t * dy, a[1] + t * (b[1] - a[1]))
        candidate = (haversine_distance(*point, *target), *target)
        if best is None or candidate < best:
            best = candidate
    if best is None:
        return dict(offset_m=None, line_lat=None, line_lon=None)
    return dict(offset_m=round(best[0], 1), line_lat=round(best[1], 7), line_lon=round(best[2], 7))


def inspect_origins(record, raw):
    """Reuse the profile's exact, clipped, deduplicated graph and stop matching rules."""
    if sha256(raw).hexdigest() != record["snapshot_sha256"]:
        raise ValueError("The audited snapshot changed")
    root = ET.fromstring(raw)
    bbox = record["bbox"]
    edges, boundary = station_profiles.geometry(root, bbox)
    profile = station_profiles.measure(record["candidate_id"], edges, boundary, station_profiles.anchors(record))
    nodes = {n.get("id"): (float(n.get("lat")), float(n.get("lon"))) for n in root.findall("node")}

    def locate(node):
        if node in nodes:
            return nodes[node]
        # station_profiles.geometry names artificial endpoints cut:u:v:side.
        _, u, v, side = node.split(":")
        a, b = nodes[u], nodes[v]
        t = station_profiles.clip(a, b, bbox)[int(side)]
        return tuple(x + (y - x) * t for x, y in zip(a, b))

    segments = [(locate(u), locate(v)) for u, v, _ in edges]
    if record["mode"] == "metro":
        rows = [(p, "", p["explicit_entrance"]) for p in record["entrances"]]
    else:
        rows = [(p, check["ref"], check["state"] == "corroborated")
                for check in record["platform_checks"] for p in check["platforms"]]
    origins = []
    for p, ref, matched in rows:
        node = p["node_id"]
        lat, lon = nodes[node]
        linked = node in profile["anchor_ids"]
        check = ("verify_membership" if not matched else "verify_crossing_and_side" if linked
                 else "trace_connection")
        origins.append(dict(node=node, ref=ref, lat=lat, lon=lon, membership=matched,
                            shared_node=bool(p["walk_way_ids"]), mapped_origin=linked,
                            check=check, **nearest((lat, lon), segments)))
    return profile, origins


def spatial_status(values, coordinates, units):
    """Export support diagnostics only, without locations, scores or significance tests."""
    if units < len(values):
        return dict(status="SHARED_PANORAMA", radii=[
            dict(radius_m=r, status="SHARED_PANORAMA", supported=None) for r in _RADII])
    result = spatial_sensitivity(values, coordinates)
    radii = [dict(radius_m=r["radius_meters"], status=r["global"]["status"],
                  supported=r["global"]["supported_count"]) for r in result["radii"]]
    return dict(status=result["status"], radii=radii,
                resolution_sufficient=result["local_family"]["resolution_sufficient"])


def fresh_screen():
    raw = (DATA / "tehran-views.json").read_bytes()
    pinned = json.loads((DATA / "study-release.json").read_bytes())["files"]["tehran-views"]
    if sha256(raw).hexdigest() != pinned:
        raise ValueError("The reviewed technical photo screen changed")
    screen = json.loads(raw)
    tehran_views.validate(screen)
    return screen, pinned


def public_readiness():
    stops = station_profiles.STOPS
    plan = audit(stops / "selected.csv", stops)
    screen, pinned = fresh_screen()
    stations = []
    for record in plan["candidates"]:
        station = record["candidate_id"]
        profile, origins = inspect_origins(record, (stops / f"{station}.osm").read_bytes())
        views = [p for p in screen["usable"] if p["station"] == station]
        linked = profile["anchor_count"]
        blockers = []
        if not linked:
            blockers.append("NO_MAPPED_ORIGIN")
        if any(not p["membership"] for p in origins):
            blockers.append("UNRESOLVED_MEMBERSHIP")
        if any(p["membership"] and not p["mapped_origin"] for p in origins):
            blockers.append("UNLINKED_ENTRANCE_OR_PLATFORM")
        # The released OSM strips lack access restrictions. No confirmations,
        # accepted main views or reviewed corridor assignments are in this release.
        blockers.extend(["ORIGIN_NOT_FIELD_VERIFIED", "NETWORK_SCOPE_UNREVIEWED",
                         "NO_MAIN_COHORT", "NO_RATED_INTERVALS", "INSUFFICIENT_DATA"])
        scopes = [dict(radius_m=r, mapped_reachable_m=profile[f"reachable_{r}m"],
                       touches_boundary=(f"boundary_within_{r}m" in profile["flags"]) if linked else None,
                       reviewed_coverage=None) for r in (100, 200)]
        stations.append(dict(station=station, name_fa=record["name_fa"], mode=record["mode"],
                             snapshot_sha256=record["snapshot_sha256"], origins=origins,
                             mapped_origins=linked, field_verified=record["field_verified"], scopes=scopes,
                             technical_views=len(views), technical_with_gps=sum(p["gps_in_original"] for p in views),
                             accepted_main_views=0, independent_units=0, spatial=spatial_status([], [], 0),
                             blockers=blockers, p3="BLOCKED", p4="BLOCKED"))
    totals = dict(stations=len(stations), origin_checks=sum(len(s["origins"]) for s in stations),
                  stations_with_mapped_origin=sum(bool(s["mapped_origins"]) for s in stations),
                  field_verified=sum(s["field_verified"] for s in stations),
                  technical_views=sum(s["technical_views"] for s in stations),
                  accepted_main_views=sum(s["accepted_main_views"] for s in stations),
                  independent_units=sum(s["independent_units"] for s in stations))
    return dict(schema="tehran-readiness-v1", scope="public_stop_snapshots_only",
                evidence_date=screen["observed_on"], license=plan["license"], attribution=plan["attribution"],
                station_sources=plan["expected_sources"], candidates_sha256=plan["candidates_sha256"],
                technical_views_sha256=pinned, min_supported_points=_MIN_SUPPORTED,
                totals=totals, stations=stations)


def write_visits(report, path):
    fields = ["station", "mode", "name_fa", "node", "ref", "lat", "lon", "membership", "shared_node",
              "mapped_origin", "check", "offset_m", "line_lat", "line_lon", "visit_date", "confirmed_origin",
              "side", "crossing", "access", "scope_reviewed", "attribution", "license"]
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for stop in report["stations"]:
            for entry in stop["origins"]:
                writer.writerow({k: stop[k] for k in ("station", "mode", "name_fa")} | entry |
                                dict(attribution=report["attribution"], license=report["license"]))


def coverage_points(manifest, frozen):
    """Cross-check the main bundle's point layer before consuming coordinates."""
    locations = {}
    counts = Counter(image["point_id"] for image in frozen.values())
    for feature in manifest["coverage"]["features"]:
        p, geometry = feature["properties"], feature["geometry"]
        pid = p["point_id"]
        if (pid in locations or p.get("dataset_split") != "main" or p["station_id"] != manifest["station_id"]
                or geometry["type"] != "Point" or p["images"] != counts[pid]):
            raise ValueError("Mismatched coverage in main cohort")
        lon, lat = geometry["coordinates"]
        if not all(type(x) in (int, float) for x in (lat, lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Invalid point coordinates")
        locations[pid] = (lat, lon)
    if counts.keys() - locations.keys():
        raise ValueError("Missing sampling point in main coverage")
    return locations


def main_diagnostics(network, report, *, model, level, radius, coverage_floor, bundle=None):
    """Optional local-only preflight. It cannot certify the station or promote a public result."""
    manifest = report["manifest"]
    if (radius not in RADII or report.get("dataset_split") != "main" or network.get("dataset_split") != "main"
            or manifest.get("dataset_split") != "main" or report.get("identity_check") != "verified"):
        raise ValueError("Require a main cohort, verified model identity and a supported network radius")
    # Browser JSON export normalizes e.g. 90.0 to 90. Authenticate the original
    # bytes in that case without extracting or reading any image from the ZIP.
    if bundle is None:
        payload = json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    else:
        with ZipFile(bundle) as archive:
            name = "validation-manifest.json"
            if archive.namelist().count(name) != 1:
                raise ValueError("Require exactly one frozen main manifest")
            payload = archive.read(name)
        if json.loads(payload) != manifest:
            raise ValueError("Main ZIP differs from the comparison report")
        manifest = json.loads(payload)
        report = dict(report, manifest=manifest)
    if sha256(payload).hexdigest() != report["cohort_id"]:
        raise ValueError("Frozen main manifest changed. Use --main-zip to verify a browser export.")
    summary, layers = analyze_walk(network, report, model=model, level=level, coverage_floor=coverage_floor)
    scenario = next(s for s in summary["scenarios"] if s["radius_m"] == radius)
    frozen = {v["image_id"]: v for v in manifest["images"]}
    screen, _ = fresh_screen()
    excluded_hashes = {p["sha256"] for key in ("usable", "rejected") for p in screen[key]}
    seen = set()
    for v in frozen.values():
        digest = v["sha256"]
        if (not re.fullmatch("[0-9a-f]{64}", digest) or digest in excluded_hashes or digest in seen
                or not isinstance(v["point_id"], str) or not v["point_id"].strip()):
            raise ValueError("Repeated, technical or unidentified main view")
        seen.add(digest)
    locations = coverage_points(manifest, frozen)
    inside = [f["properties"] for f in layers[radius]["features"] if f["properties"]["score"] is not None]
    common = set(report["indicators"]["overall_quality"]["common_image_ids"])
    eligible = []
    for assignment in network["assignments"]:
        iid, sid = assignment["image_id"], assignment["segment_id"]
        if frozen[iid].get("reviewed_segment_id") != sid:
            raise ValueError("Every assigned view needs the matching frozen segment review")
        if iid in common and any(p["segment_id"] == sid and p["start_m"] < assignment["end_m"]
                                  and assignment["start_m"] < p["end_m"] for p in inside):
            eligible.append(iid)

    # A non-judgeable or off-network view can still connect two otherwise separate points.
    groups = _clusters(frozen)
    excluded = mixed_segment_points(frozen.values())
    directions = common_directions(frozen, sorted(eligible), excluded)
    units = len({groups[i] for i in eligible if frozen[i]["point_id"] in directions})
    values = {i: report["scores"][model][i][level]["overall_quality"] for i in eligible}
    points = sorted(directions)
    scores = [point_mean(directions[p], values) for p in points]
    coords = [locations[p] for p in points]
    stats = spatial_status(scores, coords, units)
    blockers = []
    if scenario["status"] != "reviewable":
        blockers.append("INSUFFICIENT_REVIEWED_COVERAGE")
    if excluded:
        blockers.append("MIXED_SEGMENT_POINTS")
    if units < _MIN_SUPPORTED:
        blockers.append("INSUFFICIENT_INDEPENDENT_UNITS")
    if any(r["status"] != "OK" for r in stats["radii"]):
        blockers.append("SPATIAL_SUPPORT_REVIEW")
    if stats.get("resolution_sufficient") is False:
        blockers.append("RESOLUTION_LIMIT")
    return dict(station=manifest["station_id"], radius_m=radius, coverage_floor=coverage_floor,
                model=model, level=level, accepted_main_views=len(frozen),
                accepted_field_views=sum(v["source"] == "FIELD_PHOTO" for v in frozen.values()),
                paired_views_in_scope=len(eligible), points=len(points), independent_units=units,
                reachable_m=round(scenario["reachable_m"], 2), rated_m=round(scenario["rated_m"], 2),
                coverage=scenario["coverage"], spatial=stats, blockers=blockers,
                status="BLOCKED" if blockers else "REQUIRES_FIELD_AND_DESIGN_REVIEW")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--visits", type=Path, help="New CSV checklist, with blank observation fields")
    parser.add_argument("--main", nargs=2, type=Path, metavar=("NETWORK", "REPORT"))
    parser.add_argument("--main-zip", type=Path, help="Original local bundle for browser JSON exports")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--level", choices=PROMPT_LEVELS)
    parser.add_argument("--radius", type=int, choices=RADII)
    parser.add_argument("--coverage-floor", type=float)
    args = parser.parse_args()
    options = (args.model, args.level, args.radius, args.coverage_floor)
    if (args.main and None in options) or (not args.main and (args.main_zip or any(x is not None for x in options))):
        parser.error("Set --main, --model, --level, --radius and --coverage-floor together")
    if (args.output.exists() or args.output.is_symlink()
            or args.visits and (args.visits.exists() or args.visits.is_symlink()
                                or args.visits.resolve() == args.output.resolve())):
        parser.error("Choose new, distinct output files")
    result = public_readiness()
    if args.main:
        network, report = [json.loads(path.read_bytes()) for path in args.main]
        if network["station_id"] not in {s["station"] for s in result["stations"]}:
            parser.error("Station is outside the ten-candidate plan")
        result["local_main"] = main_diagnostics(network, report, model=args.model, level=args.level,
                                                radius=args.radius, coverage_floor=args.coverage_floor,
                                                bundle=args.main_zip)
    if args.visits:
        write_visits(result, args.visits)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
