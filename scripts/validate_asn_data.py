"""Qualify exact ASN intersections against real snapshots and the local API.

The reference uses full location scans, prefix-maximum overlap lookup and explicit
boundary partitions, independently of the production R*Tree/interval-tree sweep.
It never enumerates IP addresses or downloads data.
"""

import argparse
import ipaddress
import json
import subprocess
import sys
import time
import urllib.request
from bisect import bisect_left, bisect_right
from contextlib import closing
from datetime import datetime, timezone
from itertools import accumulate

from validate_map_data import fetch
from validate_real_data import reference_distance

from ipglobe import __version__
from ipglobe.manager import Manager, default_data_dir
from ipglobe.progress import Reporter
from ipglobe.storage import readonly


def ip(value):
    return int(ipaddress.ip_address(value))


class Reference:
    def __init__(self, manager):
        self.manager = manager
        self.geographic = {}
        self.network = {}
        self.snapshots = {s.id: (s, p, state) for s, p, state in manager.snapshots()}

    def regional_rows(self, sid, lat, lon, radius):
        key = sid, lat, lon, radius
        if key not in self.geographic:
            _, path, _ = self.snapshots[sid]
            with closing(readonly(path)) as db:
                locations = [
                    loc["id"]
                    for loc in db.execute("SELECT * FROM locations")
                    if reference_distance(lat, lon, loc["latitude"], loc["longitude"]) <= radius
                ]
                self.geographic[key] = [
                    dict(row)
                    for loc in locations
                    for row in db.execute(
                        "SELECT rowid AS id,* FROM ranges INDEXED BY ranges_location WHERE location_id=?",
                        (loc,),
                    )
                ]
        return self.geographic[key]

    def index(self, asn, selected, family):
        key = asn, tuple(selected), family
        if key not in self.network:
            intervals = []
            for sid in selected:
                _, path, _ = self.snapshots[sid]
                with closing(readonly(path)) as db:
                    for row in db.execute("SELECT * FROM ranges WHERE asn=? AND family=?", (asn, family)):
                        intervals.append(
                            (
                                int.from_bytes(row["start"]),
                                int.from_bytes(row["end"]),
                                sid,
                                row["organization"] or "",
                            )
                        )
            intervals = sorted(set(intervals))
            self.network[key] = (
                intervals,
                [i[0] for i in intervals],
                list(accumulate((i[1] for i in intervals), max)),
            )
        return self.network[key]

    def expected(self, parameters, geographic, selected):
        expected, parents = {}, set()
        for sid in geographic:
            for row in self.regional_rows(sid, parameters["lat"], parameters["lon"], parameters["radius_km"]):
                family = row["family"]
                if parameters.get("family", "both") not in ("both", f"ipv{family}"):
                    continue
                first, last = int.from_bytes(row["start"]), int.from_bytes(row["end"])
                intervals, starts, maximum = self.index(parameters["asn"], selected, family)
                candidates = [
                    i
                    for i in intervals[bisect_left(maximum, first) : bisect_right(starts, last)]
                    if i[1] >= first
                ]
                boundaries = sorted({b for i in candidates for b in (max(first, i[0]), min(last, i[1]) + 1)})
                for low, next_low in zip(boundaries, boundaries[1:]):
                    support = {i for i in candidates if i[0] <= low <= i[1]}
                    if support:
                        expected[(sid, row["id"], low, next_low - 1)] = row, support
                        parents.add((sid, row["id"]))
        return expected, parents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    args = parser.parse_args()
    with urllib.request.urlopen(args.url + "/api/status", timeout=10) as response:
        assert json.load(response)["version"] == __version__, "Restart the map with the current package."
    with Reporter(quiet=True) as reporter:
        manager = Manager(default_data_dir(), reporter)
        reference = Reference(manager)
        geographic = [s.id for s, _, _ in manager.snapshots(kind=("geographic",))]
        network = [s.id for s, _, _ in manager.snapshots(kind=("network",))]
        assert {"dbip-city", "ipapi", "ipgeo-community"} <= set(geographic), (
            "Install all geographic snapshots first."
        )
        assert {"dbip-asn", "iptoasn", "iplocate-asn", "ipscope", "ipinfo"} <= set(network), (
            "Install all account-free ASN snapshots first."
        )
        cases = []
        for place, lat, lon in [("Santiago", -33.4489, -70.6693), ("London", 51.5074, -0.1278)]:
            for sid in geographic:
                cases.append(
                    (f"{place} / {sid} / any ASN dataset", {"lat": lat, "lon": lon, "source": [sid]})
                )
        for sid in network:
            cases.append((f"London / selected {sid}", {"lat": 51.5074, "lon": -0.1278, "asn_source": [sid]}))
        for sid in geographic:
            cases.append(
                (
                    f"London / {sid} / IPv6",
                    {"lat": 51.5074, "lon": -0.1278, "source": [sid], "family": "ipv6"},
                )
            )
        cases.extend(
            [
                (
                    "Santiago / ipapi / AS7418",
                    {"lat": -33.4489, "lon": -70.6693, "source": ["ipapi"], "asn": 7418},
                ),
                ("Santiago / absent ASN", {"lat": -33.4489, "lon": -70.6693, "asn": 4294967295}),
            ]
        )
        checks = []
        for name, parameters in cases:
            parameters = {"radius_km": 25, "asn": 13335, "limit": 5, **parameters}
            expected, parents = reference.expected(
                parameters, parameters.get("source", geographic), parameters.get("asn_source", network)
            )
            started = time.perf_counter()
            result = fetch(args.url, parameters)
            elapsed = time.perf_counter() - started
            assert result["total_observations"] == len(expected), name
            assert result["total_geographic_observations"] == len(parents), name
            assert sum(f["properties"]["observations"] for f in result["map"]["features"]) == len(expected)
            assert sum(f["properties"]["geographic_observations"] for f in result["map"]["features"]) == len(
                parents
            )
            for row in result["results"]:
                sid = row["source"]
                source, _, snapshot = reference.snapshots[sid]
                assert row["snapshot"] == snapshot["fingerprint"]
                prefix, fingerprint, identifier = row["geographic_observation_id"].split(":")
                assert (prefix, fingerprint) == (sid, snapshot["fingerprint"])
                original, support = expected[(sid, int(identifier), ip(row["start_ip"]), ip(row["end_ip"]))]
                assert ip(row["geographic_start_ip"]) == int.from_bytes(original["start"])
                assert ip(row["geographic_end_ip"]) == int.from_bytes(original["end"])
                assert row["native_asn"] == original["asn"] and row["asn"] == parameters["asn"]
                actual_support = {
                    (ip(m["start_ip"]), ip(m["end_ip"]), m["source"], m["organization"])
                    for m in row["asn_matches"]
                }
                assert actual_support == support
                for match in row["asn_matches"]:
                    provider, _, state = reference.snapshots[match["source"]]
                    assert match["snapshot"] == state["fingerprint"] and match["version"] == state["version"]
                    assert (
                        match["license"] == provider.license and match["attribution"] == provider.attribution
                    )
                    assert match["scope"] == "Entire returned interval" and match["asn"] == parameters["asn"]
            command = [
                sys.executable,
                "-m",
                "ipglobe",
                "--offline",
                "--quiet",
                "near",
                "--lat",
                str(parameters["lat"]),
                "--lon",
                str(parameters["lon"]),
                "--radius",
                "25km",
                "--asn",
                str(parameters["asn"]),
                "--limit",
                "5",
                "--format",
                "json",
            ]
            if "family" in parameters:
                command.extend(["--family", parameters["family"]])
            for parameter, option in [("source", "--source"), ("asn_source", "--asn-source")]:
                for sid in parameters.get(parameter, []):
                    command.extend([option, sid])
            cli = json.loads(subprocess.check_output(command, text=True))
            assert all(
                result[key] == cli[key]
                for key in (
                    "query",
                    "total_observations",
                    "total_geographic_observations",
                    "results",
                    "asn_filter",
                )
            )
            checks.append(
                {
                    "engine_version": __version__,
                    "case": name,
                    "query": result["query"],
                    "segments": len(expected),
                    "original_geographic_observations": len(parents),
                    "sample_size": result["returned"],
                    "api_seconds": round(elapsed, 4),
                    "matches_independent_boundary_reference": True,
                    "sample_provenance_matches_snapshots": True,
                    "matches_cli": True,
                    "complete_map_weights_preserved": True,
                }
            )
        # Require positive matches on every geographic provider and every selected
        # ASN dataset; empty results alone cannot qualify the integration.
        assert all(c["segments"] > 0 for c in checks if c["case"].startswith("London / selected "))
        assert all(
            c["segments"] > 0
            for c in checks
            if c["case"].startswith("London /") and c["case"].endswith("any ASN dataset")
        )
        print(
            json.dumps(
                {
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "data_directory": str(manager.directory),
                    "scope": "Exact interval/query/provenance behavior, not physical geolocation accuracy or ASN consensus.",
                    "reference": "Full city-location scan, prefix-maximum overlap lookup, explicit boundary partitions; no production interval or spatial query helper.",
                    "cases": checks,
                    "snapshots": [
                        {
                            "id": s.id,
                            "version": state["version"],
                            "fingerprint": state["fingerprint"],
                            "license": s.license,
                        }
                        for s, _, state in manager.snapshots(kind=("geographic", "network"))
                    ],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
