"""Read-only integration audit of fully imported publisher datasets.

Run: python scripts/validate_real_data.py > docs/validation/real-data.json
No downloading, scanning, or requests to IP addresses are performed here.
"""

import json
import math
import time
from contextlib import closing
from datetime import datetime, timezone

from ipglobe.manager import Manager, default_data_dir
from ipglobe.progress import Reporter
from ipglobe.query import enrich, resolve_place, search
from ipglobe.storage import readonly


def reference_distance(lat1, lon1, lat2, lon2):
    # Independent spherical law of cosines, rather than production Haversine.
    a, b = math.radians(lat1), math.radians(lat2)
    c = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(math.radians(lon2 - lon1))
    return 6371.0088 * math.acos(max(-1, min(1, c)))


def main():
    with Reporter(quiet=True) as reporter:
        manager = Manager(default_data_dir(), reporter)
        states = manager.status()
        missing = [r["id"] for r in states if r["enabled"] and (r["status"] != "ready" or r["last_error"])]
        assert not missing, f"All default sources must be ready: {missing}"
        snapshots = manager.snapshots(kind=("geographic",))
        audits = []
        cases = [
            ("Santiago", -33.4489, -70.6693, 25),
            ("London", 51.5074, -0.1278, 35),
            ("Antimeridian", 0, 179.9, 250),
            ("North Pole", 89.9, 40, 250),
        ]
        for source, path, state in snapshots:
            with closing(readonly(path)) as connection:
                counts = dict(
                    connection.execute(
                        "SELECT location_id,count(*) FROM ranges WHERE location_id IS NOT NULL GROUP BY location_id"
                    )
                )
                locations = [dict(r) for r in connection.execute("SELECT * FROM locations")]
            for name, lat, lon, radius in cases:
                started = time.perf_counter()
                result = search([(source, path, state)], lat, lon, radius, limit=10)
                duration = time.perf_counter() - started
                expected = sum(
                    counts[loc["id"]]
                    for loc in locations
                    if reference_distance(lat, lon, loc["latitude"], loc["longitude"]) <= radius
                )
                assert result["total_observations"] == expected, (
                    source.id,
                    name,
                    expected,
                    result["total_observations"],
                )
                assert all(r["distance_km"] <= radius + 1e-6 for r in result["results"])
                audits.append(
                    {
                        "source": source.id,
                        "case": name,
                        "matched_observations": expected,
                        "indexed_query_seconds": round(duration, 4),
                        "matches_independent_full_location_scan": True,
                    }
                )
        santiago = search(snapshots, -33.4489, -70.6693, 25, limit=5)
        enrich(santiago, manager.snapshots(kind=("network", "country")))
        assert santiago["results"] and any(r.get("start_ip_context") for r in santiago["results"])
        ipv6 = search(snapshots, -33.4489, -70.6693, 100, family="ipv6", limit=5)
        assert ipv6["results"] and all(r["family"] == 6 for r in ipv6["results"])
        gazetteer = manager.snapshots(kind=("places",))[0]
        place = resolve_place(gazetteer[1], "London, GB")
        assert place["country"] == "GB"
        report = {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "network_access": False,
            "all_default_sources_ready": True,
            "sources": [],
            "spatial_audits": audits,
            "santiago_observations": santiago["total_observations"],
            "santiago_ipv6_observations": ipv6["total_observations"],
            "network_enrichment_verified": True,
            "offline_place_resolution_verified": True,
            "scope": "Data import and query correctness, not independent verification of providers' physical geolocation accuracy.",
        }
        for source, _, state in manager.snapshots():
            report["sources"].append(
                {
                    "id": source.id,
                    "version": state["version"],
                    "fingerprint": state["fingerprint"],
                    "stats": state["stats"],
                    "license": source.license,
                    "artifacts": [
                        {"name": a["name"], "bytes": a["bytes"], "sha256": a["sha256"]}
                        for a in state["artifacts"]
                    ],
                }
            )
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
