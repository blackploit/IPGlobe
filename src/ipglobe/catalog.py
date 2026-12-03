"""Reviewed sources, their licensing, lineage and official release discovery."""

import re

from .models import Artifact, IPGlobeError, Release, Source
from .network import read_json, read_metadata

SOURCES = {
    s.id: s
    for s in [
        Source(
            "dbip-city",
            "DB-IP City Lite",
            "geographic",
            "CC-BY-4.0",
            "https://db-ip.com/db/download/ip-to-city-lite",
            "IP Geolocation by DB-IP — https://db-ip.com",
            24 * 7,
        ),
        Source(
            "dbip-asn",
            "DB-IP ASN Lite",
            "network",
            "CC-BY-4.0",
            "https://db-ip.com/db/download/ip-to-asn-lite",
            "IP Geolocation by DB-IP — https://db-ip.com",
            24 * 7,
        ),
        Source(
            "ipapi",
            "ipapi.is Free Geolocation",
            "geographic",
            "CC-BY-SA-4.0",
            "https://ipapi.is/geolocation.html",
            "IP geolocation data by ipapi.is — https://ipapi.is",
            24,
            ("WHOIS",),
        ),
        Source(
            "ipgeo-community",
            "ipgeo Community",
            "geographic",
            "CC-BY-SA-4.0",
            "https://github.com/whois-api-llc/ipgeo-community",
            "ipgeo / WhoisXML API; includes DB-IP Lite (CC-BY-4.0) and IPtoASN (PDDL) — https://github.com/whois-api-llc/ipgeo-community/blob/main/ATTRIBUTION.txt",
            24,
            ("dbip-city", "iptoasn"),
        ),
        Source(
            "iptoasn",
            "IPtoASN",
            "network",
            "PDDL-1.0",
            "https://iptoasn.com",
            "IPtoASN by Frank Denis — https://iptoasn.com",
            1,
        ),
        Source(
            "iplocate-country",
            "IPLocate Country",
            "country",
            "CC-BY-SA-4.0",
            "https://github.com/iplocate/ip-address-databases",
            "IP address data powered by IPLocate.io — https://iplocate.io",
            24,
        ),
        Source(
            "iplocate-asn",
            "IPLocate ASN",
            "network",
            "CC-BY-SA-4.0",
            "https://github.com/iplocate/ip-address-databases",
            "IP address data powered by IPLocate.io — https://iplocate.io",
            24,
        ),
        Source(
            "ipscope",
            "ipscope Lite",
            "network",
            "CC-BY-4.0",
            "https://ipscope.io/products/lite",
            "IP data by ipscope — https://ipscope.io",
            24,
        ),
        Source(
            "geonames",
            "GeoNames Cities",
            "places",
            "CC-BY-4.0",
            "https://download.geonames.org/export/dump/",
            "GeoNames — https://www.geonames.org",
            24 * 7,
        ),
        Source(
            "ip2location",
            "IP2Location LITE DB11",
            "geographic",
            "CC-BY-SA-4.0",
            "https://www.ip2location.com/lite-terms",
            "IP2Location — https://www.ip2location.com",
            24,
            blocked_reason="A free account and download token are required; this adapter is not available.",
        ),
        Source(
            "ipinfo",
            "IPinfo Lite",
            "network",
            "CC-BY-SA-4.0",
            "https://ipinfo.io/developers/ipinfo-lite-database",
            "IP address data powered by IPinfo — https://ipinfo.io",
            24,
            blocked_reason="A free account and download token are required; this adapter is not available.",
        ),
        Source(
            "maxmind",
            "MaxMind GeoLite",
            "geographic",
            "GeoLite EULA",
            "https://www.maxmind.com/en/geolite/eula",
            "MaxMind — https://www.maxmind.com",
            24,
            blocked_reason="An account, license key and applicable usage agreement are required.",
        ),
        Source(
            "geofeeds",
            "Operator geofeeds",
            "geographic",
            "Per-publisher terms",
            "https://www.rfc-editor.org/rfc/rfc9632.html",
            "Individual network operators",
            24,
            blocked_reason="Publisher authorization and reuse terms require individual review; no blanket open license.",
        ),
        Source(
            "ip-api-dev",
            "ip-api.dev datasets",
            "geographic",
            "CC-BY-4.0 plus upstream terms",
            "https://github.com/ip-api-dev/free-datasets",
            "ip-api.dev and its upstream sources",
            24,
            ("dbip-city", "geonames", "geofeeds"),
            "Upstream geofeed/CAIDA terms need review; the observed public release is also stale.",
        ),
    ]
}


def resolve(source):
    sid = source.id
    if source.blocked_reason:
        raise IPGlobeError(source.blocked_reason)
    if sid.startswith("dbip-"):
        kind = sid.split("-")[1]
        page = read_metadata(source.homepage)
        match = re.search(
            rf"https://download\.db-ip\.com/free/dbip-{kind}-lite-(\d{{4}}-\d{{2}})\.csv\.gz", page
        )
        if not match:
            raise IPGlobeError("DB-IP changed its download page; update the adapter.")
        return Release(match[1], (Artifact(f"dbip-{kind}.csv.gz", match[0], "gz"),))
    if sid == "ipapi":
        page = read_metadata(source.homepage)
        dates = re.findall(r"Last updated\s*(?:</[^>]+>\s*)*([A-Z][a-z]+ \d{1,2}, \d{4})", page)
        return Release(
            dates[0] if dates else "rolling",
            tuple(
                Artifact(
                    f"ipapi-{family}.csv.zip",
                    f"https://ipapi.is/data/geolocationDatabase{family}.csv.zip",
                    "zip",
                )
                for family in ("IPv4", "IPv6")
            ),
        )
    if sid == "ipgeo-community":
        release = read_json("https://api.github.com/repos/whois-api-llc/ipgeo-community/releases/latest")
        assets = {a["name"]: a for a in release["assets"]}
        asset = assets["ipgeo-community.csv.gz"]
        manifest = read_json(assets["MANIFEST.json"]["browser_download_url"])
        license_text = read_metadata(assets["LICENSE"]["browser_download_url"])
        attribution = read_metadata(assets["ATTRIBUTION.txt"]["browser_download_url"])
        checksum = manifest["files"]["ipgeo-community.csv"]["sha256"]
        return Release(
            release["tag_name"],
            (
                Artifact(
                    asset["name"],
                    asset["browser_download_url"],
                    "gz",
                    unpacked_sha256=checksum,
                    size=asset["size"],
                ),
            ),
            {"publisher_manifest": manifest, "license_text": license_text, "attribution_text": attribution},
        )
    if sid == "iptoasn":
        return Release(
            "rolling",
            (Artifact("ip2asn-combined.tsv.gz", "https://iptoasn.com/data/ip2asn-combined.tsv.gz", "gz"),),
        )
    if sid.startswith("iplocate-"):
        kind = sid.split("-")[1]
        path = f"ip-to-{kind}/ip-to-{kind}.csv.zip"
        pointer = read_metadata(
            f"https://raw.githubusercontent.com/iplocate/ip-address-databases/main/{path}", limit=1024
        )
        digest = re.search(r"oid sha256:([0-9a-f]{64})", pointer)
        size = re.search(r"size (\d+)", pointer)
        if not digest or not size:
            raise IPGlobeError("IPLocate changed its Git LFS metadata; update the adapter.")
        url = f"https://media.githubusercontent.com/media/iplocate/ip-address-databases/main/{path}"
        return Release(
            f"sha256:{digest[1][:16]}",
            (Artifact(f"iplocate-{kind}.csv.zip", url, "zip", sha256=digest[1], size=int(size[1])),),
        )
    if sid == "ipscope":
        meta = read_json("https://api.ipscope.io/v1/lite")
        csv = next(f for f in meta["files"] if f["format"] == "csv")
        return Release(
            meta["snapshot_version"],
            (
                Artifact(
                    "ipscope-lite.csv.gz", csv["url"], "gz", sha256=csv["sha256"], size=csv["size_bytes"]
                ),
            ),
            {"publisher_manifest": meta},
        )
    if sid == "geonames":
        return Release(
            "rolling",
            (
                Artifact("cities500.zip", "https://download.geonames.org/export/dump/cities500.zip", "zip"),
                Artifact(
                    "countryInfo.txt", "https://download.geonames.org/export/dump/countryInfo.txt", "text"
                ),
            ),
        )
    raise IPGlobeError(f"No adapter for {sid}")
