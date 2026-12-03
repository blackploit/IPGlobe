"""Compare viewport API/CLI results with independent real-snapshot filtering."""

import argparse
import json
import shlex
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from validate_asn_data import Reference, ip
from validate_map_data import fetch

from ipglobe import __version__
from ipglobe.manager import Manager, default_data_dir
from ipglobe.progress import Reporter
from ipglobe.storage import readonly


def inside(bounds, longitude, latitude):
    west, south, east, north = bounds
    if not south <= latitude <= north:
        return False
    longitudes = [longitude, -longitude] if abs(longitude) == 180 else [longitude]
    return any(west <= lon <= east if west <= east else lon >= west or lon <= east for lon in longitudes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--browser-receipt", type=Path)
    args = parser.parse_args()
    with urllib.request.urlopen(args.url + "/api/status", timeout=10) as response:
        assert json.load(response)["version"] == __version__, "Restart the current map version."
    with Reporter(quiet=True) as reporter:
        manager = Manager(default_data_dir(), reporter)
        reference = Reference(manager)
        sources = [s.id for s, _, _ in manager.snapshots(kind=("geographic",))]
        networks = [s.id for s, _, _ in manager.snapshots(kind=("network",))]
        locations = {}
        cases = [
            ("Santiago / complete fitted radius", (-72, -34, -69, -33), {}),
            ("Santiago / central viewport", (-70.7, -33.5, -70.65, -33.4), {}),
            ("Santiago / narrow DB-IP viewport", (-70.67, -33.45, -70.66, -33.44), {"source": ["dbip-city"]}),
            (
                "Santiago / IPv6 ipgeo viewport",
                (-70.7, -33.5, -70.6, -33.4),
                {"source": ["ipgeo-community"], "family": "ipv6"},
            ),
            ("Santiago / viewport outside radius", (-75, -33.5, -74.9, -33.4), {}),
            (
                "Santiago / DB-IP ASN viewport",
                (-70.7, -33.5, -70.65, -33.4),
                {"asn": 13335, "asn_source": ["dbip-asn"]},
            ),
            (
                "Santiago / ipapi AS7418 viewport",
                (-70.7, -33.5, -70.6, -33.4),
                {"asn": 7418, "source": ["ipapi"]},
            ),
            (
                "London / DB-IP AS13335 viewport",
                (-0.15, 51.49, -0.1, 51.52),
                {"lat": 51.5074, "lon": -0.1278, "asn": 13335, "source": ["dbip-city"]},
            ),
            (
                "London / ipapi IPv6 AS13335 viewport",
                (-0.15, 51.49, -0.1, 51.52),
                {"lat": 51.5074, "lon": -0.1278, "asn": 13335, "source": ["ipapi"], "family": "ipv6"},
            ),
            (
                "Dateline / wrapped viewport",
                (179.8, -1, -179.8, 1),
                {"lat": 0, "lon": 179.9, "radius_km": 250},
            ),
        ]
        audits = []
        for name, bounds, extra in cases:
            parameters = {
                "lat": -33.4489,
                "lon": -70.6693,
                "radius_km": 25,
                "limit": 5,
                **dict(zip(("west", "south", "east", "north"), bounds)),
                **extra,
            }
            selected = parameters.get("source", sources)
            local_rows, visible_locations = {}, {}
            for sid in selected:
                rows = reference.regional_rows(
                    sid, parameters["lat"], parameters["lon"], parameters["radius_km"]
                )
                with closing(readonly(reference.snapshots[sid][1])) as db:
                    for identifier in {row["location_id"] for row in rows}:
                        key = sid, identifier
                        if key not in locations:
                            locations[key] = dict(
                                db.execute("SELECT * FROM locations WHERE id=?", (identifier,)).fetchone()
                            )
                visible_locations[sid] = {
                    identifier
                    for sid_, identifier in locations
                    if sid_ == sid
                    and inside(
                        bounds,
                        locations[(sid_, identifier)]["longitude"],
                        locations[(sid_, identifier)]["latitude"],
                    )
                }
                local_rows[sid] = [
                    row
                    for row in rows
                    if row["location_id"] in visible_locations[sid]
                    and parameters.get("family", "both") in ("both", f"ipv{row['family']}")
                ]
            if parameters.get("asn"):
                original, _ = reference.expected(parameters, selected, parameters.get("asn_source", networks))
                expected = {
                    key: value
                    for key, value in original.items()
                    if value[0]["location_id"] in visible_locations[key[0]]
                }
            else:
                expected = {
                    (sid, row["id"], int.from_bytes(row["start"]), int.from_bytes(row["end"])): (row, None)
                    for sid, rows in local_rows.items()
                    for row in rows
                }
            parents = {(sid, identifier) for sid, identifier, _, _ in expected}
            locs = {(sid, row["location_id"]) for (sid, _, _, _), (row, _) in expected.items()}
            started = time.perf_counter()
            result = fetch(args.url, parameters)
            elapsed = time.perf_counter() - started
            assert result["scope"]["kind"] == "viewport" and result["scope"]["bounds"] == dict(
                zip(("west", "south", "east", "north"), bounds)
            )
            assert result["total_observations"] == len(expected), name
            assert result["total_geographic_observations"] == len(parents), name
            assert result["map"]["total_locations"] == len(locs), name
            assert result["map"]["source_counts"] == dict(Counter(key[0] for key in expected)), name
            assert sum(f["properties"]["observations"] for f in result["map"]["features"]) == len(expected)
            assert sum(f["properties"]["locations"] for f in result["map"]["features"]) == len(locs)
            for row in result["results"]:
                key = (
                    row["source"],
                    int(row["geographic_observation_id"].rsplit(":", 1)[1]),
                    ip(row["start_ip"]),
                    ip(row["end_ip"]),
                )
                original, evidence = expected[key]
                assert inside(bounds, row["longitude"], row["latitude"])
                if evidence is not None:
                    assert {
                        (ip(m["start_ip"]), ip(m["end_ip"]), m["source"], m["organization"])
                        for m in row["asn_matches"]
                    } == evidence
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
                f"{parameters['radius_km']}km",
                "--limit",
                "5",
                "--format",
                "json",
                "--bounds=" + ",".join(map(str, bounds)),
            ]
            for key in ("family", "asn"):
                if key in parameters:
                    command.extend([f"--{key}", str(parameters[key])])
            for key, flag in [("source", "--source"), ("asn_source", "--asn-source")]:
                for sid in parameters.get(key, []):
                    command.extend([flag, sid])
            cli = json.loads(subprocess.check_output(command, text=True))
            assert all(
                cli[key] == result[key]
                for key in (
                    "query",
                    "scope",
                    "results",
                    "total_observations",
                    "total_geographic_observations",
                )
            )
            audits.append(
                {
                    "case": name,
                    "query": result["query"],
                    "observations": len(expected),
                    "source_locations": len(locs),
                    "returned": result["returned"],
                    "api_seconds": round(elapsed, 4),
                    "matches_independent_location_and_boundary_reference": True,
                    "matches_cli": True,
                    "complete_visible_map_weights_preserved": True,
                }
            )
        assert audits[1]["observations"] > 200 and audits[4]["observations"] == 0
        assert audits[6]["observations"] > 0 and audits[8]["observations"] > 0
        copied = None
        if args.browser_receipt:
            receipt = json.loads(args.browser_receipt.read_text())
            command = shlex.split(receipt["copyCommand"])
            assert (
                command[0] == "ipglobe"
                and "--offline" in command
                and any(arg.startswith("--bounds=") for arg in command)
            )
            cli = json.loads(
                subprocess.check_output(
                    [sys.executable, "-m", "ipglobe", *command[1:]], text=True, stderr=subprocess.PIPE
                )
            )
            sample = next(
                s
                for s in receipt["samples"]
                if s["name"] == "IPv6, source and ASN dataset retained after zoom"
            )
            assert cli["query"] == sample["query"] and cli["total_observations"] == sample["observations"]
            copied = {
                "command": receipt["copyCommand"],
                "observations": cli["total_observations"],
                "matches_browser_query_and_count": True,
            }
        print(
            json.dumps(
                {
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "engine_version": __version__,
                    "scope": "Visible-area/radius intersection, exact ASN segments and shared CLI behavior; not physical location verification.",
                    "reference": "Independent full location scans and boundary reference, filtering original coordinates before display aggregation.",
                    "cases": audits,
                    "copied_browser_command": copied,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
