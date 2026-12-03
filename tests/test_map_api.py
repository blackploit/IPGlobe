import json
import shutil

import pytest
from fastapi.testclient import TestClient

from ipglobe.cli import main
from ipglobe.manager import Manager
from ipglobe.mapdata import LocationCollector
from ipglobe.network import atomic_json
from ipglobe.server import create_app


@pytest.fixture
def installed(tmp_path, snapshot, reporter):
    root = tmp_path / "installed"

    def add(rows, sid="dbip-city"):
        source, path, state = snapshot(rows, sid)
        directory = root / "sources" / sid
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, directory / "snapshot.sqlite3")
        state.update(database="snapshot.sqlite3", schema_version=1, checked_at="2026-12-02T00:00:00Z")
        atomic_json(directory / "state.json", state)
        return source

    add(
        "8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
        "9.0.0.0,9.0.0.255,SA,CL,RM,Santiago,-33.4490,-70.6694\n"
        "2001:4860::,2001:4860:ffff:ffff:ffff:ffff:ffff:ffff,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
    )
    return Manager(root, reporter), add


def test_map_covers_all_observations_when_table_is_limited(installed, capsys):
    manager, _ = installed
    client = TestClient(create_app(manager, offline=True))
    response = client.get(
        "/api/search", params={"lat": -33.4489, "lon": -70.6693, "radius_km": 25, "limit": 1}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["returned"] == 1 and result["total_observations"] == 3
    assert sum(f["properties"]["observations"] for f in result["map"]["features"]) == 3
    assert result["map"]["total_locations"] == 2
    assert result["map"]["complete"]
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
                "--radius",
                "25km",
                "--limit",
                "1",
                "--format",
                "json",
            ]
        )
        == 0
    )
    cli = json.loads(capsys.readouterr().out)
    assert cli["results"] == result["results"]
    assert cli["total_observations"] == result["total_observations"]
    assert cli["query"] == result["query"]


def test_source_family_and_native_asn_filters_share_the_engine(installed):
    manager, add = installed
    add(
        "network,country_code,city,latitude,longitude,asn\n"
        "8.0.0.0/24,CL,Santiago,-33.4489,-70.6693,13335\n"
        "9.0.0.0/24,CL,Santiago,-33.4489,-70.6693,15169\n"
        "2001:4860::/32,CL,Santiago,-33.4489,-70.6693,13335\n",
        "ipgeo-community",
    )
    client = TestClient(create_app(manager))
    parameters = {
        "lat": -33.4489,
        "lon": -70.6693,
        "source": "ipgeo-community",
        "asn": 13335,
        "family": "ipv6",
    }
    result = client.get("/api/search", params=parameters).json()
    assert result["total_observations"] == 1
    assert result["results"][0]["asn"] == 13335
    assert result["results"][0]["family"] == 6
    assert {r["source"] for r in result["results"]} == {"ipgeo-community"}
    assert result["map"]["source_counts"] == {"ipgeo-community": 1}
    parameters["source"] = "dbip-asn"
    assert client.get("/api/search", params=parameters).status_code == 400


@pytest.mark.parametrize(
    "change",
    [{"lat": "nan"}, {"lon": 181}, {"radius_km": 2001}, {"family": "invalid"}, {"asn": 0}, {"limit": 1001}],
)
def test_invalid_api_inputs_are_rejected(installed, change):
    client = TestClient(create_app(installed[0]))
    response = client.get("/api/search", params={"lat": 0, "lon": 0, **change})
    assert response.status_code == 422


def test_local_api_rejects_rebinding_and_cross_origin_requests(installed):
    client = TestClient(create_app(installed[0]))
    assert client.get("/api/status", headers={"Host": "unrelated.example"}).status_code == 400
    assert client.get("/api/status", headers={"Origin": "https://unrelated.example"}).status_code == 403
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_grid_aggregation_is_bounded_and_preserves_all_weights():
    collector = LocationCollector(max_features=3)
    for index in range(100):
        collector.add(
            "dbip-city",
            {
                "id": index,
                "latitude": -40 + index * 0.1,
                "longitude": 179.9 if index % 2 else -179.9,
                "city": "Test",
                "region": "",
                "country": "NZ",
            },
            index,
            index + 1,
        )
    result = collector.geojson()
    assert len(result["features"]) <= 3
    assert result["total_locations"] == 100
    assert sum(f["properties"]["observations"] for f in result["features"]) == 5050
    assert sum(f["properties"]["locations"] for f in result["features"]) == 100
    assert all(abs(f["geometry"]["coordinates"][0]) > 179 for f in result["features"])


def test_offline_app_uses_only_local_assets(installed):
    client = TestClient(create_app(installed[0], offline=True))
    assert client.get("/api/status").json()["basemap_url"] is None
    assert client.get("/").status_code == 200
    assert client.get("/vendor/maplibre-gl.mjs").status_code == 200
    assert client.get("/assets/countries.geojson").status_code == 200
