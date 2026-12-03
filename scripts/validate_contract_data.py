"""Check the published wire schema against real API responses and CLI exports."""

import argparse
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from jsonschema import Draft202012Validator, FormatChecker

from ipglobe import __version__
from ipglobe.contract import load_schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    args = parser.parse_args()
    validator = Draft202012Validator(load_schema(), format_checker=FormatChecker())
    checks = []
    paths = [
        "/api/status",
        "/api/places?q=Santiago",
        "/api/search?lat=-33.4489&lon=-70.6693&limit=5",
        "/api/search?lat=51.5074&lon=-0.1278&asn=13335&family=ipv6&limit=5",
        "/api/search?lat=-33.4489&lon=-70.6693&asn=13335&west=-70.7&south=-33.5&east=-70.65&north=-33.4&limit=5",
        "/api/search?lat=0&lon=179.9&radius_km=250&limit=5",
    ]
    for path in paths:
        with urllib.request.urlopen(args.url + path, timeout=60) as response:
            result = json.load(response)
        validator.validate(result)
        assert result["ipglobe_version"] == __version__
        checks.append({"path": path, "valid_schema_v1": True})
    command = [
        sys.executable,
        "-m",
        "ipglobe",
        "--offline",
        "--quiet",
        "near",
        "Santiago, Chile",
        "--asn",
        "13335",
        "--limit",
        "5",
        "--format",
    ]
    for format in ("json", "geojson"):
        result = json.loads(subprocess.check_output([*command, format], text=True))
        validator.validate(result)
        checks.append({"cli_export": format, "valid_schema_v1": True})
    sources = json.loads(
        subprocess.check_output(
            [sys.executable, "-m", "ipglobe", "--offline", "sources", "status", "--format", "json"], text=True
        )
    )
    validator.validate(sources)
    assert len(sources) == 10 and all(source["status"] == "ready" for source in sources)
    checks.append({"cli_export": "sources status JSON array", "valid_schema_v1": True})
    print(
        json.dumps(
            {
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "ipglobe_version": __version__,
                "checks": checks,
                "all_default_sources_ready": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
