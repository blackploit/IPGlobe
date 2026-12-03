"""Per-source SQLite snapshots with spatial indexing of distinct locations."""

import csv
import math
import shutil
import sqlite3
import unicodedata
import zipfile

from .importers import pack_ip, records, text_stream
from .models import IPGlobeError

SCHEMA_VERSION = 1


def normalize(value):
    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c)
        ).split()
    )


def readonly(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def build_database(path, source, downloads, reporter):
    connection = sqlite3.connect(path)
    try:
        # This file is disposable until the fully validated snapshot is activated.
        connection.executescript("""
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            PRAGMA temp_store=FILE;
            PRAGMA cache_size=-32768;
            CREATE TABLE ranges (
                family INTEGER NOT NULL, start BLOB NOT NULL, end BLOB NOT NULL,
                location_id INTEGER, country TEXT, asn INTEGER, organization TEXT
            );
            CREATE TABLE locations (
                id INTEGER PRIMARY KEY, country TEXT, region TEXT, city TEXT,
                latitude REAL, longitude REAL, accuracy TEXT
            );
            CREATE VIRTUAL TABLE spatial USING rtree(id, min_lon, max_lon, min_lat, max_lat);
            CREATE TABLE countries (code TEXT PRIMARY KEY, name TEXT, normalized TEXT);
            CREATE TABLE places (
                id INTEGER PRIMARY KEY, name TEXT, country TEXT, latitude REAL,
                longitude REAL, population INTEGER
            );
            CREATE TABLE place_names (name TEXT NOT NULL, place_id INTEGER NOT NULL);
        """)
        if source.kind == "places":
            stats = _places(connection, downloads, reporter)
        else:
            stats = _ranges(connection, path, source, downloads, reporter)
        reporter.message(f"Building indexes for {source.id}…")
        task = reporter.task(f"Indexing {source.name}")
        connection.executescript("""
            CREATE INDEX ranges_location ON ranges(location_id);
            CREATE INDEX ranges_start ON ranges(family, start);
            CREATE INDEX place_names_name ON place_names(name);
        """)
        if source.kind == "network":
            connection.execute("CREATE INDEX ranges_asn ON ranges(asn,family,start)")
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        connection.commit()
        if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise IPGlobeError("SQLite snapshot failed its integrity check.")
        reporter.finish(task)
        return stats
    except (ValueError, KeyError, OSError, EOFError, csv.Error, zipfile.BadZipFile, sqlite3.Error) as exc:
        raise IPGlobeError(f"Cannot import {source.id}: {exc}") from exc
    finally:
        connection.close()


def _ranges(connection, path, source, downloads, reporter):
    locations = {}
    batch = []
    stats = {
        "records": 0,
        "locations": 0,
        "without_coordinates": 0,
        "coarse_locations": 0,
        "invalid_coordinates": 0,
    }
    for artifact, downloaded, _ in downloads:
        with text_stream(downloaded, artifact, reporter) as stream:
            for record in records(source, stream):
                start, end = pack_ip(record.start), pack_ip(record.end)
                if len(start) != len(end) or start > end:
                    raise ValueError("Invalid IP interval")
                country = record.country.upper().strip()
                loc_id = None
                lat, lon = record.latitude, record.longitude
                if lat is not None and lon is not None:
                    if not (
                        math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180
                    ):
                        stats["invalid_coordinates"] += 1
                    elif record.city.strip() in ("", "-", "Unknown"):
                        # Known country/capital fallbacks must not appear as precise city hits.
                        stats["coarse_locations"] += 1
                    else:
                        key = (country, record.region, record.city, lat, lon, record.accuracy)
                        loc_id = locations.get(key)
                        if loc_id is None:
                            loc_id = len(locations) + 1
                            locations[key] = loc_id
                            connection.execute("INSERT INTO locations VALUES (?,?,?,?,?,?,?)", (loc_id, *key))
                            connection.execute(
                                "INSERT INTO spatial VALUES (?,?,?,?,?)", (loc_id, lon, lon, lat, lat)
                            )
                else:
                    stats["without_coordinates"] += 1
                batch.append(
                    (
                        4 if len(start) == 4 else 6,
                        start,
                        end,
                        loc_id,
                        country,
                        record.asn,
                        record.organization,
                    )
                )
                stats["records"] += 1
                if len(batch) >= 10_000:
                    connection.executemany("INSERT INTO ranges VALUES (?,?,?,?,?,?,?)", batch)
                    batch.clear()
                    reporter.importing(source.id, stats["records"])
                    if stats["records"] % 100_000 == 0:
                        connection.commit()
                        if shutil.disk_usage(path.parent).free < 256 * 1024**2:
                            raise IPGlobeError(
                                "Insufficient disk space; the active snapshot has been preserved."
                            )
    if batch:
        connection.executemany("INSERT INTO ranges VALUES (?,?,?,?,?,?,?)", batch)
    if not stats["records"]:
        raise IPGlobeError("Refusing to activate an empty dataset.")
    if source.kind == "geographic" and not locations:
        raise IPGlobeError("Geographic dataset contains no usable city coordinates.")
    stats["locations"] = len(locations)
    return stats


def _places(connection, downloads, reporter):
    count = 0
    for artifact, downloaded, _ in downloads:
        with text_stream(downloaded, artifact, reporter) as stream:
            if artifact.name == "countryInfo.txt":
                for line in stream:
                    if line.startswith("#") or not line.strip():
                        continue
                    fields = line.rstrip("\n").split("\t")
                    if len(fields) < 5:
                        raise ValueError("GeoNames country schema changed")
                    connection.execute(
                        "INSERT INTO countries VALUES (?,?,?)", (fields[0], fields[4], normalize(fields[4]))
                    )
            else:
                places, names = [], []
                for line in stream:
                    fields = line.rstrip("\n").split("\t")
                    if len(fields) != 19:
                        raise ValueError("GeoNames city schema changed")
                    identifier = int(fields[0])
                    lat, lon = float(fields[4]), float(fields[5])
                    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                        raise ValueError("Invalid GeoNames coordinates")
                    places.append((identifier, fields[1], fields[8], lat, lon, int(fields[14])))
                    # Alternate names support common English names and local spellings.
                    aliases = {
                        normalize(name) for name in [fields[1], fields[2], *fields[3].split(",")] if name
                    }
                    names.extend((alias, identifier) for alias in aliases)
                    count += 1
                    if len(places) >= 2000:
                        connection.executemany("INSERT INTO places VALUES (?,?,?,?,?,?)", places)
                        connection.executemany("INSERT INTO place_names VALUES (?,?)", names)
                        places.clear()
                        names.clear()
                        reporter.importing("geonames", count)
                connection.executemany("INSERT INTO places VALUES (?,?,?,?,?,?)", places)
                connection.executemany("INSERT INTO place_names VALUES (?,?)", names)
    if not count or not connection.execute("SELECT count(*) FROM countries").fetchone()[0]:
        raise IPGlobeError("GeoNames cities or countries are empty.")
    return {"records": count, "locations": count}
