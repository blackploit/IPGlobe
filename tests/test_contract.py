import csv
import io
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from ipglobe.cli import main
from ipglobe.contract import load_schema
from ipglobe.server import create_app
from ipglobe.service import SearchService

PARAMS = {"lat": -33.4489, "lon": -70.6693, "radius_km": 25, "limit": 1}


@pytest.fixture
def contract():
    schema = load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def command(manager, format):
    return [
        "--data-dir",
        str(manager.directory),
        "--offline",
        "--quiet",
        "near",
        "--lat",
        "-33.4489",
        "--lon",
        "-70.6693",
        "--limit",
        "1",
        "--format",
        format,
    ]


def test_search_cli_api_and_null_fields_obey_contract(installed, capsys, contract):
    manager, _ = installed
    result = TestClient(create_app(manager)).get("/api/search", params=PARAMS).json()
    contract.validate(result)
    assert result["schema_version"] == 1
    assert result["returned"] == len(result["results"]) == 1 and result["truncated"]
    assert result["total_observations"] == result["total_geographic_observations"] == 3
    row = result["results"][0]
    assert row["asn"] is None and row["accuracy_radius_km"] is None
    assert row["asn_matches"] == row["start_ip_context"] == []
    assert main(command(manager, "json")) == 0
    cli = json.loads(capsys.readouterr().out)
    contract.validate(cli)
    assert {k: v for k, v in result.items() if k != "map"} == cli


def test_json_geojson_csv_and_source_list_shapes_are_stable(installed, capsys, contract):
    manager, _ = installed
    assert main(command(manager, "geojson")) == 0
    geo = json.loads(capsys.readouterr().out)
    contract.validate(geo)
    assert geo["schema_version"] == geo["metadata"]["schema_version"] == 1
    assert main(command(manager, "csv")) == 0
    csv_text = capsys.readouterr().out
    expected = "source,source_version,snapshot,family,start_ip,end_ip,distance_km,country,region,city,latitude,longitude,accuracy_radius_km,provider_accuracy,asn,organization,native_asn,native_organization,asn_basis,geographic_start_ip,geographic_end_ip,geographic_observation_id,asn_matches,asn_organizations,license,attribution,start_ip_context"
    assert csv_text.splitlines()[0] == expected
    row = next(csv.DictReader(io.StringIO(csv_text)))
    assert row["asn"] == "" and json.loads(row["start_ip_context"]) == []
    assert main(["--data-dir", str(manager.directory), "sources", "list", "--format", "json"]) == 0
    sources = json.loads(capsys.readouterr().out)
    contract.validate(sources)
    assert isinstance(sources, list) and len(sources) == 10


def test_status_places_and_schema_are_packaged_contracts(installed, monkeypatch, contract):
    client = TestClient(create_app(installed[0]))
    contract.validate(client.get("/api/status").json())
    monkeypatch.setattr(
        SearchService,
        "places",
        lambda self, q: [
            {
                "id": 1,
                "name": "Santiago",
                "country": "CL",
                "latitude": -33.4489,
                "longitude": -70.6693,
                "population": 100,
            }
        ],
    )
    contract.validate(client.get("/api/places", params={"q": "Santiago"}).json())
    assert client.get("/api/schema").json() == load_schema()
    openapi = client.get("/api/openapi.json").json()
    assert openapi["paths"]["/api/search"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ] == {"$ref": "#/components/schemas/IPGlobeV1_search"}
    assert "IPGlobeV1_error" in openapi["components"]["schemas"]


@pytest.mark.parametrize(
    "path,params,headers,method,status,code",
    [
        ("/api/search", {**PARAMS, "source": "missing"}, {}, "GET", 400, "invalid_query"),
        ("/api/search", {**PARAMS, "lat": "nan"}, {}, "GET", 422, "validation_error"),
        ("/api/status", {}, {"Host": "unrelated.example"}, "GET", 400, "host_not_allowed"),
        ("/api/status", {}, {"Origin": "https://unrelated.example"}, "GET", 403, "cross_origin_forbidden"),
        ("/api/not-an-endpoint", {}, {}, "GET", 404, "not_found"),
        ("/api/search", {}, {}, "POST", 405, "method_not_allowed"),
    ],
)
def test_api_errors_have_stable_codes(installed, contract, path, params, headers, method, status, code):
    response = TestClient(create_app(installed[0])).request(method, path, params=params, headers=headers)
    assert response.status_code == status
    result = response.json()
    contract.validate(result)
    assert result["error"]["code"] == code and result["detail"] == result["error"]["message"]
    if code == "validation_error":
        assert result["error"]["fields"] == ["query.lat"]


@pytest.mark.parametrize(
    "exception,status,code",
    [
        (sqlite3.DatabaseError("broken"), 503, "snapshot_unavailable"),
        (RuntimeError("private implementation detail"), 500, "internal_error"),
    ],
)
def test_operational_errors_do_not_expose_implementation_details(
    installed, monkeypatch, contract, exception, status, code
):
    def fail(*args, **kwargs):
        raise exception

    monkeypatch.setattr(SearchService, "near", fail)
    response = TestClient(create_app(installed[0]), raise_server_exceptions=False).get(
        "/api/search", params=PARAMS
    )
    assert response.status_code == status
    contract.validate(response.json())
    assert response.json()["error"]["code"] == code and "private implementation detail" not in response.text


def test_busy_error_and_retry_header_obey_contract(installed, monkeypatch, contract):
    original = SearchService.near
    started, release = threading.Event(), threading.Event()

    def delayed(self, *args, **kwargs):
        started.set()
        assert release.wait(timeout=10)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(SearchService, "near", delayed)
    client = TestClient(create_app(installed[0]))
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.get, "/api/search", params=PARAMS)
        try:
            assert started.wait(timeout=5)
            response = client.get("/api/search", params=PARAMS)
            assert response.status_code == 429 and response.headers["Retry-After"] == "1"
            contract.validate(response.json())
            assert response.json()["error"]["code"] == "query_busy"
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200


def test_json_failure_keeps_stdout_empty(installed, capsys):
    assert main([*command(installed[0], "json"), "--asn", "0"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "ASN must" in captured.err
