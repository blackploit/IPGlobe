"""Stable version-one wire metadata and API error envelopes."""

import json
from functools import lru_cache
from importlib.resources import files

from . import __version__

SCHEMA_VERSION = 1
CSV_FIELDS = (
    "source",
    "source_version",
    "snapshot",
    "family",
    "start_ip",
    "end_ip",
    "distance_km",
    "country",
    "region",
    "city",
    "latitude",
    "longitude",
    "accuracy_radius_km",
    "provider_accuracy",
    "asn",
    "organization",
    "native_asn",
    "native_organization",
    "asn_basis",
    "geographic_start_ip",
    "geographic_end_ip",
    "geographic_observation_id",
    "asn_matches",
    "asn_organizations",
    "license",
    "attribution",
    "start_ip_context",
)


def metadata():
    return {"schema_version": SCHEMA_VERSION, "ipglobe_version": __version__}


def error_body(code, message, fields=()):
    return {
        **metadata(),
        "error": {"code": code, "message": message, "fields": sorted(set(fields))},
        "detail": message,
    }


@lru_cache(maxsize=1)
def load_schema():
    return json.loads(files("ipglobe").joinpath("schemas/contract-v1.schema.json").read_text())
