import gzip
import io
import zipfile
from contextlib import closing

import pytest

from ipglobe.catalog import SOURCES
from ipglobe.importers import records
from ipglobe.models import Artifact, IPGlobeError
from ipglobe.query import resolve_place
from ipglobe.storage import build_database, readonly


@pytest.mark.parametrize(
    "headers",
    [
        "startIp,endIp,countryCode,city,latitude,longitude",
        "start_ip,end_ip,country_code,city,latitude,longitude",
    ],
)
def test_both_published_ipapi_schemas(headers):
    row = list(records(SOURCES["ipapi"], io.StringIO(headers + "\n8.0.0.0,8.0.0.255,CL,Santiago,-33,-70\n")))[
        0
    ]
    assert row.start == "8.0.0.0" and row.city == "Santiago"


def test_place_ambiguity_is_explicit(tmp_path, reporter):
    cities = tmp_path / "cities.zip"
    lines = []
    for identifier, lat in [(1, -33), (2, -35)]:
        fields = [
            str(identifier),
            "Santiago",
            "Santiago",
            "Santiago de Chile",
            str(lat),
            "-70",
            "P",
            "PPL",
            "CL",
            "",
            "",
            "",
            "",
            "",
            "1000",
            "",
            "",
            "America/Santiago",
            "2026-12-02",
        ]
        lines.append("\t".join(fields))
    with zipfile.ZipFile(cities, "w") as z:
        z.writestr("cities500.txt", "\n".join(lines) + "\n")
    countries = tmp_path / "countryInfo.txt"
    countries.write_text("# header\nCL\tCHL\t152\tCI\tChile\n")
    artifacts = [
        (Artifact("cities500.zip", "https://example.test/cities", "zip"), cities, {}),
        (Artifact("countryInfo.txt", "https://example.test/countries", "text"), countries, {}),
    ]
    database = tmp_path / "places.sqlite3"
    build_database(database, SOURCES["geonames"], artifacts, reporter)
    with pytest.raises(IPGlobeError, match="Ambiguous"):
        resolve_place(database, "Santiago, Chile")
    assert resolve_place(database, "", place_id=2)["latitude"] == -35


def test_corrupt_archive_and_invalid_interval_fail_cleanly(tmp_path, reporter):
    data = tmp_path / "bad.zip"
    data.write_bytes(b"broken ZIP")
    with pytest.raises(IPGlobeError, match="Cannot import"):
        build_database(
            tmp_path / "bad.sqlite3",
            SOURCES["ipapi"],
            [(Artifact("bad.zip", "https://example.test/bad", "zip"), data, {})],
            reporter,
        )
    data = tmp_path / "bad.gz"
    data.write_bytes(gzip.compress(b"9.0.0.255,9.0.0.0,SA,CL,RM,Santiago,-33,-70\n"))
    with pytest.raises(IPGlobeError, match="interval"):
        build_database(
            tmp_path / "bad2.sqlite3",
            SOURCES["dbip-city"],
            [(Artifact("bad.gz", "https://example.test/bad", "gz"), data, {})],
            reporter,
        )


def test_invalid_coordinates_are_reported_without_inventing_a_location(snapshot):
    source, database, state = snapshot(
        "8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33,-70\n9.0.0.0,9.0.0.255,SA,CL,RM,Invalid,999,-70\n"
    )
    assert state["stats"]["invalid_coordinates"] == 1
    with closing(readonly(database)) as connection:
        assert connection.execute("SELECT count(*) FROM spatial").fetchone()[0] == 1


def test_canonical_city_name_precedes_an_alias(tmp_path):
    import sqlite3

    database = tmp_path / "places.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE countries (code TEXT, normalized TEXT);
            INSERT INTO countries VALUES ('GB','united kingdom');
            CREATE TABLE places (id INTEGER, name TEXT, country TEXT, latitude REAL, longitude REAL, population INTEGER);
            INSERT INTO places VALUES (1,'London','GB',51.5,-0.1,100);
            INSERT INTO places VALUES (2,'City of London','GB',51.5,-0.09,1000);
            CREATE TABLE place_names (name TEXT,place_id INTEGER);
            INSERT INTO place_names VALUES ('london',1),('london',2);
        """)
    assert resolve_place(database, "London, GB")["id"] == 1
    from ipglobe.query import place_candidates

    candidates = place_candidates(database, "Lond, GB", prefix=True)
    assert candidates and all(row["country"] == "GB" for row in candidates)
