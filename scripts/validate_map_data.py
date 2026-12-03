"""Compare the running map API with the installed CLI using real snapshots."""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def fetch(base, parameters):
    url = base + "/api/search?" + urllib.parse.urlencode(parameters, doseq=True)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == 4:
                raise
            time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8766")
    args = parser.parse_args()
    first = fetch(args.url, {"lat": -33.4489, "lon": -70.6693, "source": "ipgeo-community", "limit": 5})
    native_asn = next(r["asn"] for r in first["results"] if r["asn"])
    cases = [
        ("Santiago / all sources", {"lat": -33.4489, "lon": -70.6693, "radius_km": 25}),
        ("Santiago / IPv6", {"lat": -33.4489, "lon": -70.6693, "radius_km": 25, "family": "ipv6"}),
        (
            "London / IPv4 / DB-IP",
            {"lat": 51.5074, "lon": -0.1278, "radius_km": 25, "family": "ipv4", "source": ["dbip-city"]},
        ),
        (
            "Santiago / native ASN",
            {
                "lat": -33.4489,
                "lon": -70.6693,
                "radius_km": 25,
                "source": ["ipgeo-community"],
                "asn": native_asn,
            },
        ),
        ("London / larger radius", {"lat": 51.5074, "lon": -0.1278, "radius_km": 100}),
        ("Antimeridian", {"lat": 0, "lon": 179.9, "radius_km": 250}),
    ]
    checks = []
    for name, parameters in cases:
        parameters["limit"] = 5
        started = time.perf_counter()
        result = fetch(args.url, parameters)
        elapsed = time.perf_counter() - started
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
        ]
        for key in ("family", "asn"):
            if key in parameters:
                command.extend([f"--{key}", str(parameters[key])])
        for source in parameters.get("source", []):
            command.extend(["--source", source])
        cli = json.loads(subprocess.check_output(command, text=True))
        assert result["query"] == cli["query"]
        assert result["total_observations"] == cli["total_observations"]
        assert result["results"] == cli["results"]
        assert (
            sum(f["properties"]["observations"] for f in result["map"]["features"])
            == result["total_observations"]
        )
        assert (
            sum(f["properties"]["locations"] for f in result["map"]["features"])
            == result["map"]["total_locations"]
        )
        checks.append(
            {
                "case": name,
                "query": result["query"],
                "observations": result["total_observations"],
                "source_locations": result["map"]["total_locations"],
                "display_features": result["map"]["display_features"],
                "api_seconds": round(elapsed, 4),
                "matches_cli": True,
                "all_map_weights_preserved": True,
            }
        )
    print(
        json.dumps(
            {
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "cases": checks,
                "native_asn_tested": native_asn,
                "sources": first["sources"],
                "scope": "Real snapshot API/CLI equivalence and map aggregation, not physical geolocation accuracy.",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
