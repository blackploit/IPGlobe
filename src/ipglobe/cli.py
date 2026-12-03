"""English CLI; diagnostics and setup progress never contaminate stdout."""

import argparse
import csv
import ipaddress
import json
import math
import re
import shutil
import sqlite3
import sys

from rich.console import Console
from rich.table import Table

from . import __version__
from .manager import Manager, default_data_dir
from .models import IPGlobeError
from .progress import Reporter
from .service import SearchService
from .viewport import Bounds


def viewport_bounds(value):
    try:
        coordinates = tuple(float(part) for part in value.split(","))
        if len(coordinates) != 4:
            raise ValueError
        return Bounds(*coordinates)
    except (ValueError, IPGlobeError) as exc:
        raise argparse.ArgumentTypeError(
            "Use valid viewport bounds: west,south,east,north (west > east crosses the dateline)."
        ) from exc


def radius_km(value):
    match = re.fullmatch(r"\s*(\d+(?:\.\d*)?|\.\d+)\s*(km|m|mi)?\s*", value.lower())
    if not match:
        raise argparse.ArgumentTypeError("Use a distance such as 25km, 500m or 10mi.")
    number = float(match[1]) * {None: 1, "km": 1, "m": 0.001, "mi": 1.609344}[match[2]]
    if not math.isfinite(number) or not 0 < number <= 20015.114443:
        raise argparse.ArgumentTypeError("Radius must be positive and at most 20015 km.")
    return number


def parser():
    root = argparse.ArgumentParser(
        prog="ipglobe",
        description="Explore IP ranges by geographic location. Coordinates are estimates, not verified device locations.",
    )
    root.add_argument("--version", action="version", version=f"IPGlobe {__version__}")
    root.add_argument("--data-dir", default=None, help="Data directory (or set IPGLOBE_DATA_DIR).")
    root.add_argument(
        "--offline", action="store_true", help="Use installed data without any network requests."
    )
    root.add_argument(
        "--quiet", action="store_true", help="Suppress setup progress and informational diagnostics."
    )
    commands = root.add_subparsers(dest="command", required=True)
    near = commands.add_parser("near", help="Find IP range observations around coordinates or a city.")
    near.add_argument(
        "place", nargs="?", help="City name, optionally followed by a country, e.g. 'Santiago, Chile'."
    )
    near.add_argument("--lat", type=float)
    near.add_argument("--lon", type=float)
    near.add_argument("--place-id", type=int, help="Unambiguous GeoNames place ID.")
    near.add_argument("--country", help="Country name or two-letter ISO code for place search.")
    near.add_argument(
        "--radius", type=radius_km, default=25.0, help="Search radius: 25km (default), 500m, 10mi."
    )
    near.add_argument("--family", choices=("ipv4", "ipv6", "both"), default="both")
    near.add_argument(
        "--bounds",
        type=viewport_bounds,
        help="Restrict the radius search to a viewport: --bounds=west,south,east,north.",
    )
    near.add_argument("--source", action="append", help="Geographic source ID; repeat to select several.")
    near.add_argument(
        "--asn",
        type=int,
        help="Intersect geographic ranges with downloaded ASN datasets, returning only matching address segments.",
    )
    near.add_argument(
        "--asn-source",
        action="append",
        help="ASN dataset ID; repeat to select several. Default: all ready enabled ASN datasets.",
    )
    near.add_argument("--limit", type=int, default=100, help="Maximum observations returned (1..100000).")
    near.add_argument("--format", choices=("table", "json", "csv", "cidr", "geojson"), default="table")
    map_command = commands.add_parser(
        "map", help="Open the interactive local map using the same query engine."
    )
    map_command.add_argument("--port", type=int, default=8765, help="Local server port (default: 8765).")
    map_command.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening a browser."
    )
    sources = commands.add_parser(
        "sources", help="Inspect and manage data sources without implicit downloads."
    )
    source_commands = sources.add_subparsers(dest="source_command", required=True)
    for name in ("list", "status"):
        listing = source_commands.add_parser(name)
        listing.add_argument("--format", choices=("table", "json"), default="table")
    update = source_commands.add_parser("update", help="Check and update all enabled sources.")
    update.add_argument("--source", action="append")
    update.add_argument(
        "--force", action="store_true", help="Rebuild snapshots even if their content is unchanged."
    )
    for name in ("enable", "disable"):
        command = source_commands.add_parser(name)
        command.add_argument("source")
    commands.add_parser("doctor", help="Check local SQLite support, disk space and installed sources.")
    return root


def render_sources(rows, format):
    if format == "json":
        print(json.dumps(rows, indent=2))
        return
    table = Table(title="IPGlobe sources")
    for heading in ("Source", "Kind", "Status", "Version", "Records", "License"):
        table.add_column(heading)
    for row in rows:
        table.add_row(
            row["id"],
            row["kind"],
            row["status"] + (" / update failed" if row["last_error"] else ""),
            row["version"] or "—",
            f"{row['records']:,}",
            row["license"],
        )
    Console().print(table)
    for row in rows:
        if row["reason"] or row["last_error"]:
            print(f"{row['id']}: {row['reason'] or row['last_error']}")


def _attributions(rows):
    sources = [entry for row in rows for entry in [row, *row.get("asn_matches", [])]]
    return sorted({entry["attribution"] + " (" + entry["license"] + ")" for entry in sources})


def render_results(result, format, reporter):
    rows = result["results"]
    if format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif format == "geojson":
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [r["longitude"], r["latitude"]]},
                "properties": r,
            }
            for r in rows
        ]
        print(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "metadata": {k: v for k, v in result.items() if k != "results"},
                    "features": features,
                },
                ensure_ascii=False,
            )
        )
    elif format == "csv":
        writer = csv.writer(sys.stdout)
        fields = [
            "source",
            "source_version",
            "snapshot",
            "family",
            "start_ip",
            "end_ip",
            "distance_km",
            "country",
            "region",
            "city",
            "latitude",
            "longitude",
            "accuracy_radius_km",
            "provider_accuracy",
            "asn",
            "organization",
            "native_asn",
            "native_organization",
            "asn_basis",
            "geographic_start_ip",
            "geographic_end_ip",
            "geographic_observation_id",
            "asn_matches",
            "asn_organizations",
            "license",
            "attribution",
            "start_ip_context",
        ]
        writer.writerow(fields)
        for row in rows:
            writer.writerow(
                [
                    json.dumps(row.get(f, []))
                    if f in ("start_ip_context", "asn_matches", "asn_organizations")
                    else row.get(f)
                    for f in fields
                ]
            )
    elif format == "cidr":
        emitted = set()
        for row in rows:
            for network in ipaddress.summarize_address_range(
                ipaddress.ip_address(row["start_ip"]), ipaddress.ip_address(row["end_ip"])
            ):
                if str(network) not in emitted:
                    print(network)
                    emitted.add(str(network))
        reporter.message(
            "CIDR output describes returned observations only; ranges may overlap. Use JSON/CSV for provenance and license notices."
        )
        for attribution in _attributions(rows):
            reporter.console.print(attribution, markup=False)
    else:
        table = Table(title="IPGlobe — reported locations")
        for heading in ("Range", "Distance km", "City", "Country", "ASN", "Source"):
            table.add_column(heading)
        for row in rows:
            table.add_row(
                f"{row['start_ip']} – {row['end_ip']}",
                f"{row['distance_km']:.2f}",
                row["city"],
                row["country"],
                str(row["asn"] or "—"),
                row["source"],
            )
        Console().print(table)
        reporter.message(result["meaning"])
        for attribution in _attributions(rows):
            reporter.console.print(attribution, markup=False)
    reporter.message(
        f"Returned {len(rows):,} of {result['total_observations']:,} {result['count_unit']}"
        + (" (limited; increase --limit)." if result["truncated"] else ".")
    )


def run(args, reporter):
    manager = Manager(args.data_dir or default_data_dir(), reporter)
    if args.command == "sources":
        command = args.source_command
        if command in ("list", "status"):
            render_sources(manager.status(), args.format)
            return 0
        if command in ("enable", "disable"):
            manager.configure(args.source, command == "enable")
            reporter.message(f"{args.source}: {command}d")
            return 0
        if args.offline:
            raise IPGlobeError("Updates require network access; remove --offline.")
        failures = manager.update(args.source, force=args.force)
        return 1 if failures else 0
    if args.command == "doctor":
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE VIRTUAL TABLE test USING rtree(id, a, b)")
        connection.close()
        parent = manager.directory
        while not parent.exists():
            parent = parent.parent
        print(
            f"IPGlobe {__version__}\nSQLite {sqlite3.sqlite_version}: R*Tree available\nData directory: {manager.directory}\nFree disk space: {shutil.disk_usage(parent).free / 1024**3:.1f} GiB"
        )
        render_sources(manager.status(), "table")
        return 0
    if args.command == "map":
        if not 1 <= args.port <= 65535:
            raise IPGlobeError("Port must be between 1 and 65535.")
        manager.ensure(args.offline)
        from .server import serve

        return serve(manager, args.port, args.no_browser, args.offline)
    coordinates = args.lat is not None or args.lon is not None
    if coordinates:
        if args.lat is None or args.lon is None or args.place or args.place_id:
            raise IPGlobeError("Supply both --lat and --lon, or a city / --place-id.")
        if (
            not math.isfinite(args.lat)
            or not math.isfinite(args.lon)
            or not -90 <= args.lat <= 90
            or not -180 <= args.lon <= 180
        ):
            raise IPGlobeError("Latitude must be -90..90 and longitude -180..180.")
    elif not args.place and not args.place_id:
        raise IPGlobeError("Supply a city, --place-id, or both --lat and --lon.")
    if not 1 <= args.limit <= 100000:
        raise IPGlobeError("Limit must be between 1 and 100000.")
    if args.asn is not None and not 1 <= args.asn <= 2**32 - 1:
        raise IPGlobeError("ASN must be between 1 and 4294967295.")
    if args.asn_source and args.asn is None:
        raise IPGlobeError("--asn-source requires --asn.")
    for sid in args.asn_source or []:
        source = manager.source(sid)
        if source.kind != "network" or not manager.enabled(source):
            raise IPGlobeError(f"{sid} is not an enabled ASN dataset.")
    if args.source:
        for sid in args.source:
            if manager.source(sid).kind != "geographic":
                raise IPGlobeError(f"{sid} has no geographic coordinates and cannot drive a radius search.")
            if not manager.enabled(manager.source(sid)):
                raise IPGlobeError(f"Source {sid} is disabled or requires credentials.")
    manager.ensure(args.offline)
    service = SearchService(manager)
    place = None
    if coordinates:
        latitude, longitude = args.lat, args.lon
    else:
        place = service.resolve_place(args.place or "", args.country, args.place_id)
        latitude, longitude = place["latitude"], place["longitude"]
    result = service.near(
        latitude,
        longitude,
        args.radius,
        args.family,
        args.limit,
        args.asn,
        args.source,
        place,
        asn_sources=args.asn_source,
        bounds=args.bounds,
    )
    render_results(result, args.format, reporter)
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        with Reporter(args.quiet) as reporter:
            return run(args, reporter)
    except KeyboardInterrupt:
        print(
            "Setup interrupted. Valid data has been preserved; run the command again to resume.",
            file=sys.stderr,
        )
        return 130
    except (IPGlobeError, OSError, sqlite3.Error) as exc:
        print(f"IPGlobe: {exc}", file=sys.stderr)
        return 2
