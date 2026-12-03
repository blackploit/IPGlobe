import json

import pytest
from fastapi.testclient import TestClient

from ipglobe.cli import main
from ipglobe.mapdata import LocationCollector
from ipglobe.query import search
from ipglobe.server import create_app
from ipglobe.service import SearchService

PARAMS = {"lat": -33.4489, "lon": -70.6693, "radius_km": 25}
VIEW = {"west": -70.66935, "south": -33.44895, "east": -70.66925, "north": -33.44885}


def test_viewport_counts_every_visible_observation_independently_of_the_table(installed, capsys):
    manager, _ = installed
    client = TestClient(create_app(manager))
    result = client.get("/api/search", params={**PARAMS, **VIEW, "limit": 1}).json()
    assert result["total_observations"] == 2 and result["returned"] == 1
    assert result["total_geographic_observations"] == 2
    assert result["map"]["total_locations"] == 1
    assert sum(f["properties"]["observations"] for f in result["map"]["features"]) == 2
    assert result["scope"] == {"kind": "viewport", "bounds": VIEW, "within_search_radius": True}
    assert result["map"]["scope"] == result["scope"]
    assert (
        main(
            [
                "--data-dir",
                str(manager.directory),
                "--offline",
                "near",
                "--lat",
                "-33.4489",
                "--lon",
                "-70.6693",
                "--limit",
                "1",
                "--bounds=-70.66935,-33.44895,-70.66925,-33.44885",
                "--format",
                "json",
            ]
        )
        == 0
    )
    cli = json.loads(capsys.readouterr().out)
    for key in ("query", "results", "scope", "total_observations", "total_geographic_observations"):
        assert cli[key] == result[key]


def test_viewport_table_fetches_rows_beyond_the_original_sample(installed):
    manager, add = installed
    add(
        "".join(f"8.0.0.{i},8.0.0.{i},SA,CL,RM,Outside,-33.4489,-70.6693\n" for i in range(201))
        + "9.0.0.0,9.0.0.255,SA,CL,RM,Visible,-33.45,-70.66\n"
    )
    service = SearchService(manager)
    complete = service.near(-33.4489, -70.6693, 25, limit=200)
    assert complete["total_observations"] == 202
    assert all(row["city"] == "Outside" for row in complete["results"])
    visible = service.near(
        -33.4489, -70.6693, 25, limit=200, include_map=True, bounds=(-70.661, -33.451, -70.659, -33.449)
    )
    assert visible["total_observations"] == 1 and visible["results"][0]["city"] == "Visible"
    assert visible["map"]["source_counts"] == {"dbip-city": 1}


def test_viewport_preserves_radius_family_and_asn_intersections(installed):
    manager, add = installed
    add("8.0.0.64,8.0.0.127,13335,A\n8.0.0.192,8.0.0.223,13335,A\n9.0.0.0,9.0.0.255,13335,A\n", "dbip-asn")
    client = TestClient(create_app(manager))
    result = client.get(
        "/api/search",
        params={**PARAMS, **VIEW, "asn": 13335, "asn_source": "dbip-asn", "family": "ipv4", "limit": 1},
    ).json()
    assert result["total_observations"] == 2 and result["total_geographic_observations"] == 1
    assert result["results"][0]["start_ip"] == "8.0.0.64"
    assert result["results"][0]["end_ip"] == "8.0.0.127"
    assert result["results"][0]["asn_matches"][0]["source"] == "dbip-asn"
    # Bounds containing a source location cannot extend the original radius.
    outside = client.get(
        "/api/search",
        params={
            **PARAMS,
            "radius_km": 0.001,
            "west": -70.66945,
            "east": -70.66935,
            "south": -33.44905,
            "north": -33.44895,
        },
    ).json()
    assert outside["total_observations"] == outside["map"]["total_locations"] == 0
    assert outside["results"] == [] and outside["map"]["features"] == []


def test_rtree_rounding_cannot_include_a_location_outside_the_viewport(snapshot):
    source, path, state = snapshot(
        "8.0.0.0,8.0.0.255,EU,GB,,On edge,10,20\n9.0.0.0,9.0.0.255,EU,GB,,Outside edge,10.00000001,20\n"
    )
    result = search([(source, path, state)], 10, 20, 25, bounds=(20, 10, 20, 10))
    assert result["total_observations"] == 1 and result["results"][0]["city"] == "On edge"


@pytest.mark.parametrize(
    "west,east,expected", [(179.8, -179.8, 4), (-180, 180, 4), (179.8, 180, 3), (-180, -179.8, 3)]
)
def test_viewport_wraps_the_dateline_without_duplicate_locations(snapshot, west, east, expected):
    rows = "".join(
        f"8.0.0.{i},8.0.0.{i},OC,FJ,,Dateline,0,{lon}\n" for i, lon in enumerate([179.9, -179.9, 180, -180])
    )
    source, path, state = snapshot(rows)
    collector = LocationCollector()
    result = search(
        [(source, path, state)], 0, 179.9, 250, bounds=(west, -1, east, 1), location_collector=collector
    )
    assert result["total_observations"] == expected
    assert len({row["geographic_observation_id"] for row in result["results"]}) == expected
    assert collector.total_locations == expected


def test_display_grid_is_built_after_exact_viewport_filtering(snapshot):
    rows = "".join(f"8.0.0.{i},8.0.0.{i},EU,GB,,Place {i},0,{i / 100}\n" for i in range(20))
    source, path, state = snapshot(rows)
    collector = LocationCollector(max_features=3)
    result = search(
        [(source, path, state)], 0, 0, 25, bounds=(0.03, -1, 0.09, 1), location_collector=collector
    )
    assert result["total_observations"] == 7
    display = collector.geojson()
    assert display["total_locations"] == 7 and display["grid_degrees"] > 0
    assert sum(f["properties"]["observations"] for f in display["features"]) == 7


@pytest.mark.parametrize(
    "bounds",
    [
        {"west": -70},
        {"north": 0, "south": 1, "west": 0, "east": 1},
        {"west": "nan", "south": 0, "east": 1, "north": 1},
        {"west": 181, "south": 0, "east": 1, "north": 1},
        {"west": 0, "south": -91, "east": 1, "north": 1},
    ],
)
def test_invalid_or_partial_api_bounds_are_rejected(installed, bounds):
    response = TestClient(create_app(installed[0])).get("/api/search", params={**PARAMS, **bounds})
    assert response.status_code in (400, 422)
