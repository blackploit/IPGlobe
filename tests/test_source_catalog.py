import copy
import io
import json

import pytest

from ipglobe import catalog
from ipglobe.cli import main
from ipglobe.importers import records
from ipglobe.manager import Manager
from ipglobe.models import IPGlobeError
from ipglobe.service import SearchService

MIRROR = "https://github.com/Alice39s/ipinfo-csv-lite/releases/download/2.0.0-2026-12-02/"
DIGEST = "a" * 64


@pytest.fixture
def mirror(monkeypatch):
    release = {
        "id": 123,
        "tag_name": "2.0.0-2026-12-02",
        "published_at": "2026-12-02T12:12:39Z",
        "html_url": "https://github.com/Alice39s/ipinfo-csv-lite/releases/tag/2.0.0-2026-12-02",
        "immutable": True,
        "draft": False,
        "prerelease": False,
        "assets": [
            {"name": name, "browser_download_url": MIRROR + name, "digest": "sha256:" + DIGEST, "size": 500}
            for name in ["ipinfo-lite.csv.gz", "checksums.txt", "LICENSE.DATABASE"]
        ],
    }
    texts = {
        MIRROR + "checksums.txt": DIGEST + "  ipinfo-lite.csv.gz\n",
        MIRROR + "LICENSE.DATABASE": "Attribution-ShareAlike 4.0 International\n",
    }
    monkeypatch.setattr(catalog, "read_json", lambda url: copy.deepcopy(release))
    monkeypatch.setattr(catalog, "read_metadata", lambda url, **kwargs: texts[url])
    return release, texts


def test_ipinfo_mirror_pins_checksums_and_retains_distribution_provenance(mirror):
    release = catalog.resolve(catalog.SOURCES["ipinfo"])
    assert release.version == "2.0.0-2026-12-02"
    artifact = release.artifacts[0]
    assert artifact.sha256 == DIGEST and artifact.url == MIRROR + "ipinfo-lite.csv.gz"
    assert artifact.size == 500 and artifact.format == "gz"
    assert release.metadata["distribution"] == "community mirror"
    assert release.metadata["publisher"] == "IPinfo" and release.metadata["immutable"] is True
    assert release.metadata["checksums"] and release.metadata["license_text"]


@pytest.mark.parametrize(
    "change",
    [
        "mutable",
        "draft",
        "prerelease",
        "missing_digest",
        "bad_digest",
        "missing_checksum",
        "duplicate_checksum",
        "different_checksum",
        "different_channel",
        "different_license",
    ],
)
def test_ipinfo_rejects_unqualified_or_inconsistent_releases(mirror, change):
    release, texts = mirror
    if change == "mutable":
        release["immutable"] = False
    elif change in ("draft", "prerelease"):
        release[change] = True
    elif change == "missing_digest":
        release["assets"][0]["digest"] = None
    elif change == "bad_digest":
        release["assets"][0]["digest"] = "invalid"
    elif change == "missing_checksum":
        texts[MIRROR + "checksums.txt"] = ""
    elif change == "duplicate_checksum":
        texts[MIRROR + "checksums.txt"] *= 2
    elif change == "different_checksum":
        texts[MIRROR + "checksums.txt"] = "b" * 64 + "  ipinfo-lite.csv.gz\n"
    elif change == "different_channel":
        release["assets"][0]["browser_download_url"] = "https://example.test/data.gz"
    elif change == "different_license":
        texts[MIRROR + "LICENSE.DATABASE"] = "All rights reserved."
    with pytest.raises(IPGlobeError):
        catalog.resolve(catalog.SOURCES["ipinfo"])


def test_ipinfo_import_and_asn_clipping_cover_both_families(installed):
    manager, add = installed
    add(
        'cidr,country_code,continent_code,as_number,as_name\n8.0.0.64/26,CL,SA,13335,"Cloudflare, Inc."\n2001:4860::/48,CL,SA,13335,Cloudflare\n',
        "ipinfo",
    )
    service = SearchService(manager)
    result = service.near(-33.4489, -70.6693, 25, asn=13335, asn_sources=["ipinfo"], include_map=True)
    assert [(r["start_ip"], r["end_ip"]) for r in result["results"]] == [
        ("8.0.0.64", "8.0.0.127"),
        ("2001:4860::", "2001:4860:0:ffff:ffff:ffff:ffff:ffff"),
    ]
    assert result["map"]["source_counts"] == {"dbip-city": 2}
    assert all(r["asn_matches"][0]["source"] == "ipinfo" for r in result["results"])
    assert all(r["asn_matches"][0]["license"] == "CC-BY-SA-4.0" for r in result["results"])
    assert all(
        any(c["source"] == "ipinfo" and c["country"] == "CL" for c in r["start_ip_context"])
        for r in result["results"]
    )


def test_ipinfo_cannot_masquerade_as_geographic_data():
    row = next(
        records(
            catalog.SOURCES["ipinfo"],
            io.StringIO("cidr,country_code,continent_code,as_number,as_name\n1.0.0.0/24,AU,OC,0,\n"),
        )
    )
    assert row.country == "AU" and row.asn is None
    assert row.latitude is None and row.longitude is None


@pytest.mark.parametrize("address", ["1.9.241.36", "2001:db8::1"])
def test_ipinfo_single_addresses_remain_singleton_intervals(address):
    row = next(
        records(
            catalog.SOURCES["ipinfo"],
            io.StringIO(
                f"cidr,country_code,continent_code,as_number,as_name\n{address},MY,AS,4788,Example\n"
            ),
        )
    )
    assert row.start == row.end
    assert len(row.start) == (16 if ":" in address else 4)


def test_operational_catalog_contains_no_unimplemented_placeholders(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Manager, "ensure", lambda *args: pytest.fail("Listing sources downloaded data"))
    assert main(["--data-dir", str(tmp_path), "sources", "list", "--format", "json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    ids = {source["id"] for source in listed}
    assert len(ids) == 10 and "ipinfo" in ids
    assert not ids.intersection({"ip2location", "maxmind", "geofeeds", "ip-api-dev"})
    assert all(source["status"] != "blocked" and source["reason"] is None for source in listed)
    assert not (tmp_path / "sources").exists()
    assert main(["--data-dir", str(tmp_path), "sources", "enable", "maxmind"]) == 2
    assert not (tmp_path / "config.json").exists()
