"""Measure cold/warm large-ASN reuse against installed real snapshots (no network)."""

import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from ipglobe import __version__
from ipglobe.asn import cache_info, clear_cache
from ipglobe.contract import load_schema
from ipglobe.manager import Manager, default_data_dir
from ipglobe.progress import Reporter
from ipglobe.service import SearchService


def memory():
    # Linux process-local counters; getrusage can inherit a parent's high-water mark.
    return {
        key.rstrip(":"): int(value.split()[0]) * 1024
        for line in Path("/proc/self/status").read_text().splitlines()
        if (parts := line.split(":", 1)) and parts[0] in {"VmRSS", "VmHWM"}
        for key, value in [parts]
    }


def main():
    validator = Draft202012Validator(load_schema(), format_checker=FormatChecker())
    with Reporter(quiet=True) as reporter:
        manager = Manager(default_data_dir(), reporter)
        networks = manager.snapshots(kind=("network",))
        assert len(networks) == 5, "Install all five ASN datasets first."
        service = SearchService(manager)
        clear_cache()
        before = memory()
        measurements, results = [], []
        for name in ("cold", "warm", "warm-repeat"):
            started = time.perf_counter()
            result = service.near(
                -33.4489,
                -70.6693,
                25,
                asn=13335,
                limit=20,
                include_map=True,
                bounds=(-70.7, -33.5, -70.65, -33.4),
            )
            elapsed = time.perf_counter() - started
            validator.validate(json.loads(json.dumps(result)))
            results.append(result)
            measurements.append(
                {"case": name, "seconds": round(elapsed, 4), "memory_bytes": memory(), "cache": cache_info()}
            )
        assert results[0] == results[1] == results[2]
        info = cache_info()
        assert info["entries"] == 1 and info["intervals"] > 250000
        assert info["hits"] == 2 and info["misses"] == 1
        assert info["bytes"] <= info["max_bytes"] == 64 * 1024 * 1024
        unfiltered = service.near(-33.4489, -70.6693, 25, limit=5)
        validator.validate(json.loads(json.dumps(unfiltered)))
        assert unfiltered["asn_filter"] is None
        print(
            json.dumps(
                {
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "ipglobe_version": __version__,
                    "python": platform.python_version(),
                    "network_access": False,
                    "memory_before_bytes": before,
                    "query": results[0]["query"],
                    "matched_segments": results[0]["total_observations"],
                    "geographic_observations": results[0]["total_geographic_observations"],
                    "equal_results": True,
                    "schema_validation": True,
                    "measurements": measurements,
                    "asn_snapshots": [
                        {"id": source.id, "version": state["version"], "fingerprint": state["fingerprint"]}
                        for source, _, state in networks
                    ],
                    "scope": "Single-host cold/warm timings, not a general performance guarantee. Cache accounting is distinct from total process memory.",
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
