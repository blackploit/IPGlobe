import ipaddress
import math

import pytest

from ipglobe.models import IPGlobeError
from ipglobe.query import bounding_boxes, distance_km, enrich, search


def test_antimeridian_and_exact_radius_filter(snapshot):
    source = snapshot(
        "8.0.0.0,8.0.0.255,OC,FJ,Western,West,0,179.9\n"
        "9.0.0.0,9.0.0.255,OC,FJ,Eastern,East,0,-179.9\n"
        "11.0.0.0,11.0.0.255,OC,FJ,Eastern,Outside,0.18,-179.82\n"
    )
    result = search([source], 0, 180, 25)
    assert result["total_observations"] == 2
    assert {r["city"] for r in result["results"]} == {"West", "East"}
    assert len(bounding_boxes(0, 180, 25)) == 2


def test_pole_and_ipv6_are_not_enumerated(snapshot):
    source = snapshot("2001:4860::,2001:4860:ffff:ffff:ffff:ffff:ffff:ffff,EU,NO,North,Polar,89.9,-120\n")
    result = search([source], 90, 40, 20, "ipv6")
    assert result["total_observations"] == 1
    assert result["results"][0]["family"] == 6
    row = result["results"][0]
    cidrs = list(
        ipaddress.summarize_address_range(
            ipaddress.ip_address(row["start_ip"]), ipaddress.ip_address(row["end_ip"])
        )
    )
    assert [str(c) for c in cidrs] == ["2001:4860::/32"]
    assert search([source], 90, 40, 20, "ipv4")["total_observations"] == 0


def test_boundary_and_limit_report_complete_counts(snapshot):
    source = snapshot(
        "8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
        "9.0.0.0,9.0.0.255,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
    )
    radius = distance_km(-33, -70, -33.4489, -70.6693)
    result = search([source], -33, -70, radius, limit=1)
    assert result["total_observations"] == 2
    assert result["returned"] == 1 and result["truncated"]


def test_unknown_country_centroid_is_excluded(snapshot):
    source = snapshot(
        "8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33.4489,-70.6693\n9.0.0.0,9.0.0.255,SA,CL,,,-33.4489,-70.6693\n"
    )
    assert source[2]["stats"]["coarse_locations"] == 1
    assert search([source], -33.4489, -70.6693, 1)["total_observations"] == 1


@pytest.mark.parametrize(
    "lat,lon,radius", [(math.nan, 0, 1), (91, 0, 1), (0, 181, 1), (0, 0, 0), (0, 0, math.inf)]
)
def test_invalid_geometry_is_rejected(lat, lon, radius):
    with pytest.raises(IPGlobeError):
        search([], lat, lon, radius)


def test_network_enrichment_does_not_assign_whole_range_ownership(snapshot):
    geo = snapshot("8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33.4489,-70.6693\n")
    context = snapshot(
        "8.0.0.0,8.0.0.127,123,First operator\n8.0.0.128,8.0.0.255,456,Second operator\n", "dbip-asn"
    )
    result = search([geo], -33.4489, -70.6693, 1)
    enrich(result, [context])
    row = result["results"][0]
    assert row["asn"] is None
    assert row["start_ip_context"][0]["asn"] == 123
    assert row["start_ip_context"][0]["end_ip"] == "8.0.0.127"


def test_family_filter_does_not_scan_global_ranges_for_each_location(snapshot, monkeypatch):
    from ipglobe import query

    outside = [
        f"8.0.{i // 256}.{i % 256},8.0.{i // 256}.{i % 256},SA,CL,RM,Outside,0,10\n" for i in range(10000)
    ]
    inside = [f"8.255.0.{i},8.255.0.{i},SA,CL,RM,Near{i},{i * 0.001},0\n" for i in range(100)]
    source = snapshot("".join(outside + inside))
    original = query.readonly
    steps = 0

    def bounded_connection(path):
        connection = original(path)

        def budget():
            nonlocal steps
            steps += 1000
            return steps > 200000

        connection.set_progress_handler(budget, 1000)
        return connection

    monkeypatch.setattr(query, "readonly", bounded_connection)
    result = search([source], 0, 0, 25, family="ipv4", limit=100)
    assert result["total_observations"] == 100
    assert result["returned"] == 100
