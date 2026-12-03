import csv
import io
import ipaddress
import json
import random

import pytest
from fastapi.testclient import TestClient

from ipglobe.asn import ASNSelection, Evidence
from ipglobe.cli import main
from ipglobe.models import IPGlobeError
from ipglobe.server import create_app
from ipglobe.service import SearchService

PARAMS = {"lat": -33.4489, "lon": -70.6693, "radius_km": 25, "asn": 13335, "source": "dbip-city"}


def ranges(result):
    return [(row["start_ip"], row["end_ip"]) for row in result["results"]]


def test_invalid_asn_dataset_is_rejected_before_first_download(tmp_path, capsys):
    directory = tmp_path / "not-created"
    assert (
        main(
            [
                "--data-dir",
                str(directory),
                "near",
                "--lat",
                "0",
                "--lon",
                "0",
                "--asn",
                "13335",
                "--asn-source",
                "dbip-city",
            ]
        )
        != 0
    )
    assert not directory.exists()
    assert "not an enabled ASN dataset" in capsys.readouterr().err


def test_geographic_source_without_native_asn_is_clipped_and_gaps_stay_out(installed):
    manager, add = installed
    add(
        "8.0.0.64,8.0.0.127,13335,Cloudflare\n8.0.0.128,8.0.0.191,15169,Google\n8.0.0.192,8.0.0.223,13335,Cloudflare\n",
        "dbip-asn",
    )
    result = TestClient(create_app(manager)).get("/api/search", params=PARAMS).json()
    assert ranges(result) == [("8.0.0.64", "8.0.0.127"), ("8.0.0.192", "8.0.0.223")]
    assert result["total_observations"] == 2
    assert result["total_geographic_observations"] == 1
    assert result["count_unit"] == "matched range segments"
    assert result["map"]["total_geographic_observations"] == 1
    assert sum(f["properties"]["observations"] for f in result["map"]["features"]) == 2
    for row in result["results"]:
        assert row["native_asn"] is None and row["asn"] == 13335
        assert row["geographic_start_ip"] == "8.0.0.0" and row["geographic_end_ip"] == "8.0.0.255"
        assert row["asn_basis"] == "range intersection"
        assert row["asn_matches"][0]["snapshot"]


def test_overlap_is_partitioned_once_with_exact_per_segment_evidence(installed):
    manager, add = installed
    add("8.0.0.0,8.0.0.127,13335,First organization label\n", "dbip-asn")
    add("8.0.0.64\t8.0.0.191\t13335\tCL\tSecond organization label\n", "iptoasn")
    result = TestClient(create_app(manager)).get("/api/search", params=PARAMS).json()
    assert ranges(result) == [("8.0.0.0", "8.0.0.63"), ("8.0.0.64", "8.0.0.127"), ("8.0.0.128", "8.0.0.191")]
    assert [len(row["asn_matches"]) for row in result["results"]] == [1, 2, 1]
    assert result["total_observations"] == 3 and result["total_geographic_observations"] == 1
    assert result["results"][1]["organization"] == ""
    assert len(result["results"][1]["asn_organizations"]) == 2
    assert result["map"]["source_counts"] == {"dbip-city": 3}


def test_geographic_boundaries_are_never_merged_or_extended(installed):
    manager, add = installed
    add(
        "8.0.0.80,8.0.0.127,SA,CL,RM,Santiago,-33.4489,-70.6693\n8.0.0.128,8.0.0.159,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
    )
    add("8.0.0.0,8.0.0.255,13335,Cloudflare\n", "dbip-asn")
    result = TestClient(create_app(manager)).get("/api/search", params=PARAMS).json()
    assert ranges(result) == [("8.0.0.80", "8.0.0.127"), ("8.0.0.128", "8.0.0.159")]
    assert result["total_geographic_observations"] == 2


def test_native_disagreement_is_retained_and_asn_dataset_choice_is_explicit(installed):
    manager, add = installed
    add(
        "network,country_code,city,latitude,longitude,asn,as_org\n8.0.0.0/24,CL,Santiago,-33.4489,-70.6693,15169,Native Google label\n",
        "ipgeo-community",
    )
    add("8.0.0.64,8.0.0.127,13335,Cloudflare\n", "dbip-asn")
    add("8.0.0.0\t8.0.0.255\t15169\tCL\tGoogle\n", "iptoasn")
    result = SearchService(manager).near(-33.4489, -70.6693, 25, asn=13335, sources=["ipgeo-community"])
    assert ranges(result) == [("8.0.0.64", "8.0.0.127")]
    assert result["results"][0]["native_asn"] == 15169
    assert result["results"][0]["asn"] == 13335
    assert result["results"][0]["native_organization"] == "Native Google label"
    assert result["asn_filter"]["native_asn_used_for_filter"] is False
    other = SearchService(manager).near(
        -33.4489, -70.6693, 25, asn=13335, sources=["ipgeo-community"], asn_sources=["iptoasn"]
    )
    assert other["total_observations"] == 0


@pytest.mark.parametrize(
    "first,last,expected,family",
    [
        ("255.255.255.250", "255.255.255.255", "255.255.255.255", "ipv4"),
        (
            "ffff:ffff:ffff:ffff:ffff:ffff:ffff:fff0",
            "ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
            "ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
            "ipv6",
        ),
    ],
)
def test_single_address_at_family_maximum_is_inclusive(installed, first, last, expected, family):
    manager, add = installed
    add(f"{first},{last},SA,CL,RM,Santiago,-33.4489,-70.6693\n")
    add(f"{expected},{expected},13335,Cloudflare\n", "dbip-asn")
    result = SearchService(manager).near(-33.4489, -70.6693, 25, family=family, asn=13335)
    assert ranges(result) == [(expected, expected)]


def test_entire_ipv6_space_is_intersected_without_enumeration(installed):
    manager, add = installed
    add("::,ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff,SA,CL,RM,Santiago,-33.4489,-70.6693\n")
    add("2001:db8::,2001:db8:ffff:ffff:ffff:ffff:ffff:ffff,13335,Example\n", "dbip-asn")
    result = SearchService(manager).near(-33.4489, -70.6693, 25, family="ipv6", asn=13335)
    assert ranges(result) == [("2001:db8::", "2001:db8:ffff:ffff:ffff:ffff:ffff:ffff")]


def test_no_asn_datasets_never_falls_back_to_the_native_field(installed):
    manager, _ = installed
    with pytest.raises(IPGlobeError, match="No ASN datasets"):
        SearchService(manager).near(-33.4489, -70.6693, 25, asn=13335)


def test_snapshot_updates_and_disabled_datasets_invalidate_cached_attribution(installed):
    manager, add = installed
    add("8.0.0.64,8.0.0.127,13335,Cloudflare\n", "dbip-asn")
    service = SearchService(manager)
    first = service.near(-33.4489, -70.6693, 25, asn=13335)
    first["asn_filter"]["sources"][0]["license"] = "edited by caller"
    assert (
        service.near(-33.4489, -70.6693, 25, asn=13335)["asn_filter"]["sources"][0]["license"] == "CC-BY-4.0"
    )
    add("8.0.0.192,8.0.0.223,13335,Cloudflare\n", "dbip-asn")
    assert ranges(service.near(-33.4489, -70.6693, 25, asn=13335)) == [("8.0.0.192", "8.0.0.223")]
    add("8.0.0.0\t8.0.0.63\t13335\tCL\tCloudflare\n", "iptoasn")
    manager.configure("dbip-asn", False)
    assert ranges(service.near(-33.4489, -70.6693, 25, asn=13335)) == [("8.0.0.0", "8.0.0.63")]


def test_partition_matches_an_independent_address_oracle_for_small_ranges():
    randomizer = random.Random(13335)
    for _ in range(100):
        evidence = [
            Evidence(i % 4, 4, start := randomizer.randrange(64), randomizer.randrange(start, 64), str(i))
            for i in range(20)
        ]
        selection = ASNSelection(13335, [{"source": str(i)} for i in range(4)], evidence)
        first, last = sorted(randomizer.sample(range(64), 2))
        actual = {}
        for low, high, supports in selection.intersections(4, first, last):
            for address in range(low, high + 1):
                assert address not in actual
                actual[address] = set(supports)
        expected = {
            address: {item for item in evidence if item.start <= address <= item.end}
            for address in range(first, last + 1)
        }
        assert actual == {address: supports for address, supports in expected.items() if supports}


def test_row_limit_does_not_limit_map_segment_totals(installed):
    manager, add = installed
    add("8.0.0.0,8.0.0.63,13335,A\n8.0.0.128,8.0.0.191,13335,A\n", "dbip-asn")
    result = SearchService(manager).near(-33.4489, -70.6693, 25, asn=13335, limit=1, include_map=True)
    assert result["returned"] == 1 and result["total_observations"] == 2
    assert result["total_geographic_observations"] == 1
    assert result["map"]["features"][0]["properties"]["observations"] == 2


def test_api_selects_asn_datasets_and_rejects_unusable_sources(installed):
    manager, add = installed
    add("8.0.0.64,8.0.0.127,13335,Cloudflare\n", "dbip-asn")
    add("8.0.0.0\t8.0.0.255\t15169\tCL\tGoogle\n", "iptoasn")
    client = TestClient(create_app(manager))
    params = {**PARAMS, "asn_source": "dbip-asn"}
    result = client.get("/api/search", params=params).json()
    assert ranges(result) == [("8.0.0.64", "8.0.0.127")]
    assert result["query"]["asn_sources"] == ["dbip-asn"]
    params["asn_source"] = "iptoasn"
    assert client.get("/api/search", params=params).json()["total_observations"] == 0
    for source in ("dbip-city", "geonames", "iplocate-country", "missing", "ipscope"):
        params["asn_source"] = source
        assert client.get("/api/search", params=params).status_code == 400
    del params["asn"]
    params["asn_source"] = "dbip-asn"
    assert client.get("/api/search", params=params).status_code == 400
    status = client.get("/api/status").json()
    assert {s["id"] for s in status["sources"] if s["asn_dataset"] and not s["reason"]} == {
        "dbip-asn",
        "iptoasn",
        "iplocate-asn",
        "ipscope",
        "ipinfo",
    }


@pytest.mark.parametrize("format", ["json", "csv", "cidr", "geojson"])
def test_cli_exports_clipped_ranges_and_preserves_evidence(installed, capsys, format):
    manager, add = installed
    add("8.0.0.65,8.0.0.126,13335,Cloudflare\n", "dbip-asn")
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
                "--asn",
                "13335",
                "--asn-source",
                "dbip-asn",
                "--format",
                format,
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    output = captured.out
    if format == "cidr":
        networks = [
            ipaddress.ip_network(line) for line in output.splitlines() if line and not line.startswith("#")
        ]
        assert sum(n.num_addresses for n in networks) == 62
        assert min(n.network_address for n in networks) == ipaddress.ip_address("8.0.0.65")
        assert max(n.broadcast_address for n in networks) == ipaddress.ip_address("8.0.0.126")
        assert "DB-IP" in captured.err
        return
    if format == "csv":
        row = next(csv.DictReader(io.StringIO(output)))
        matches = json.loads(row["asn_matches"])
    else:
        exported = json.loads(output)
        row = exported["results"][0] if format == "json" else exported["features"][0]["properties"]
        matches = row["asn_matches"]
    assert (row["start_ip"], row["end_ip"]) == ("8.0.0.65", "8.0.0.126")
    assert row["geographic_start_ip"] == "8.0.0.0" and row["geographic_end_ip"] == "8.0.0.255"
    assert matches[0]["source"] == "dbip-asn"
    assert matches[0]["scope"] == "Entire returned interval"
