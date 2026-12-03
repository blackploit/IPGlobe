"""Streaming readers; archives are read in place, never extracted."""

import csv
import gzip
import hashlib
import io
import socket
import zipfile
from contextlib import contextmanager

from .models import IPGlobeError, Record

MAX_UNPACKED = 8 * 1024**3


class CheckedReader(io.RawIOBase):
    def __init__(self, stream, reporter, task):
        self.stream = stream
        self.digest = hashlib.sha256()
        self.count = 0
        self.reported = 0
        self.reporter = reporter
        self.task = task

    def readable(self):
        return True

    def readinto(self, buffer):
        data = self.stream.read(len(buffer))
        self.count += len(data)
        if self.count > MAX_UNPACKED:
            raise IPGlobeError("Dataset exceeds the 8 GiB uncompressed-file limit.")
        self.digest.update(data)
        if self.count - self.reported >= 1024**2:
            self.reporter.advance(self.task, self.count - self.reported)
            self.reported = self.count
        buffer[: len(data)] = data
        return len(data)


@contextmanager
def text_stream(path, artifact, reporter):
    archive = None
    size = None
    if artifact.format == "gz":
        raw = gzip.open(path, "rb")
    elif artifact.format == "zip":
        archive = zipfile.ZipFile(path)
        members = [
            m
            for m in archive.infolist()
            if not m.is_dir()
            and m.filename.lower().endswith((".csv", ".tsv", ".txt"))
            and "license" not in m.filename.lower()
            and "readme" not in m.filename.lower()
        ]
        if len(members) != 1:
            archive.close()
            raise IPGlobeError("Expected exactly one data file in the ZIP archive.")
        size = members[0].file_size
        if size > MAX_UNPACKED:
            archive.close()
            raise IPGlobeError("ZIP member exceeds the uncompressed size limit.")
        raw = archive.open(members[0])
    else:
        raw = path.open("rb")
        size = path.stat().st_size
    task = reporter.task(f"Reading {artifact.name}", size)
    checked = CheckedReader(raw, reporter, task)
    text = io.TextIOWrapper(io.BufferedReader(checked, buffer_size=1024**2), encoding="utf-8-sig", newline="")
    try:
        yield text
        if artifact.unpacked_sha256 and checked.digest.hexdigest() != artifact.unpacked_sha256:
            raise IPGlobeError(f"Uncompressed SHA-256 mismatch for {artifact.name}")
    finally:
        text.close()
        raw.close()
        if archive:
            archive.close()
        reporter.finish(task)


def pack_ip(value):
    if isinstance(value, bytes):
        if len(value) not in (4, 16):
            raise ValueError("Invalid packed address length")
        return value
    return socket.inet_pton(socket.AF_INET6 if ":" in value else socket.AF_INET, value)


def network_bounds(network):
    address, prefix = network.split("/")
    packed = pack_ip(address)
    bits = len(packed) * 8
    prefix = int(prefix)
    if not 0 <= prefix <= bits:
        raise ValueError("Invalid network prefix")
    number = int.from_bytes(packed)
    mask = (1 << (bits - prefix)) - 1
    if number & mask:
        raise ValueError("Non-canonical network prefix")
    return packed, (number | mask).to_bytes(len(packed))


def number(value):
    return float(value) if value and value.strip() not in ("-", "null", "None") else None


def asn(value):
    if not value:
        return None
    result = int(str(value).removeprefix("AS"))
    if not 0 <= result <= 2**32 - 1:
        raise ValueError("Invalid ASN")
    return result or None


def records(source, stream):
    sid = source.id
    if sid in ("dbip-city", "dbip-asn", "iptoasn"):
        for row in csv.reader(stream, delimiter="\t" if sid == "iptoasn" else ","):
            if not row:
                continue
            if sid == "dbip-city":
                if len(row) != 8:
                    raise ValueError("DB-IP City CSV schema changed")
                yield Record(row[0], row[1], row[3], row[4], row[5], number(row[6]), number(row[7]))
            elif sid == "dbip-asn":
                if len(row) != 4:
                    raise ValueError("DB-IP ASN CSV schema changed")
                yield Record(row[0], row[1], asn=asn(row[2]), organization=row[3])
            else:
                if len(row) != 5:
                    raise ValueError("IPtoASN TSV schema changed")
                yield Record(row[0], row[1], row[3], asn=asn(row[2]), organization=row[4])
        return
    reader = csv.DictReader(stream)
    # The publisher's current files use snake_case, while its documented
    # example uses camelCase. Accept these two explicit schema spellings.
    if sid == "ipapi" and reader.fieldnames:
        aliases = {"start_ip": "startIp", "end_ip": "endIp", "country_code": "countryCode"}
        reader.fieldnames = [aliases.get(name, name) for name in reader.fieldnames]
    required = {
        "ipapi": {"startIp", "endIp", "latitude", "longitude", "countryCode", "city"},
        "ipgeo-community": {"network", "latitude", "longitude", "country_code", "city", "asn"},
        "iplocate-country": {"network", "country_code"},
        "iplocate-asn": {"network", "asn", "org"},
        "ipscope": {"start_ip", "end_ip", "country_code", "asn"},
        "ipinfo": {"cidr", "country_code", "continent_code", "as_number", "as_name"},
    }[sid]
    if not required.issubset(reader.fieldnames or []):
        raise ValueError(
            f"{source.name} CSV schema changed: missing {sorted(required - set(reader.fieldnames or []))}"
        )
    for row in reader:
        if None in row or any(row[k] is None for k in required):
            raise ValueError("CSV row has an unexpected column count")
        if sid == "ipapi":
            yield Record(
                row["startIp"],
                row["endIp"],
                row["countryCode"],
                row.get("state", ""),
                row["city"],
                number(row["latitude"]),
                number(row["longitude"]),
                accuracy=row.get("accuracy"),
            )
        elif sid == "ipgeo-community":
            start, end = network_bounds(row["network"])
            yield Record(
                start,
                end,
                row["country_code"],
                row.get("region", ""),
                row["city"],
                number(row["latitude"]),
                number(row["longitude"]),
                asn(row["asn"]),
                row.get("as_org", ""),
            )
        elif sid == "ipinfo":
            network = row["cidr"]
            if "/" in network:
                start, end = network_bounds(network)
            else:
                start = end = pack_ip(network)
            yield Record(
                start, end, row["country_code"], asn=asn(row["as_number"]), organization=row["as_name"]
            )
        elif sid.startswith("iplocate-"):
            start, end = network_bounds(row["network"])
            yield Record(
                start,
                end,
                row.get("country_code", ""),
                asn=asn(row.get("asn")),
                organization=row.get("org", ""),
            )
        else:
            yield Record(
                row["start_ip"],
                row["end_ip"],
                row["country_code"],
                asn=asn(row["asn"]),
                organization=row.get("organization", ""),
            )
