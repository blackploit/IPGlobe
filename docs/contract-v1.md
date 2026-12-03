# Stable CLI, API and JSON contract v1

IPGlobe 1.x preserves the fields, types, flag names and semantics documented here.
Additive optional fields and new source IDs are allowed. Consumers must ignore
unknown object fields, use source IDs rather than display names, and inspect
`schema_version` before interpreting an envelope. A breaking wire change requires
a new schema version and an appropriate major package release. Dataset contents,
counts, provider labels, observation IDs and snapshot fingerprints change with
upstream updates; they are not fixed by the application version.

The machine-readable [Draft 2020-12 schema](../src/ipglobe/schemas/contract-v1.schema.json)
is bundled in the wheel, served at `/api/schema`, and published as a release asset.
OpenAPI at `/api/openapi.json` embeds the same success and error definitions;
`/api/docs` provides its interactive view. The Python implementation modules and
cache diagnostics are internal APIs and are not covered by this wire guarantee.

## CLI

Global flags precede the command: `--data-dir PATH`, `--offline`, `--quiet`,
`--version`, `--help`. The commands are `near`, `map`, `sources` and `doctor`.

- `near [PLACE]`: use a city, `--place-id ID`, or both `--lat` and `--lon`.
  `--country` disambiguates place names. Coordinates and place input are mutually
  exclusive. The default radius is 25 km and the default row limit is 100.
- `--radius DISTANCE` accepts km, m and mi; missing units mean km. Its upper bound
  is half Earth's circumference, approximately 20,015 km. The API/map radius cap
  is 2,000 km. `--family` is `both` (default), `ipv4` or `ipv6`.
- Repeat `--source ID` for geographic providers. `--asn N` accepts 1..4294967295;
  repeat `--asn-source ID` to choose ASN datasets. It requires `--asn`.
- `--bounds=WEST,SOUTH,EAST,NORTH` intersects the radius with inclusive location
  bounds. West greater than east crosses the antimeridian. It never expands the
  radius or changes IP interval endpoints by itself.
- `--limit` is 1..100000 and affects returned rows, not complete counts.
  `--format` is `table` (default), `json`, `csv`, `cidr` or `geojson`.
- `map` accepts `--port` (default 8765) and `--no-browser`; the server binds to
  127.0.0.1. `--offline map` uses bundled browser assets.
- `sources list|status [--format table|json]`, `sources update [--source ID] [--force]`,
  and `sources enable|disable ID` retain their existing forms.

Successful machine output goes only to stdout. Setup, progress, ETA, diagnostics
and license notices go to stderr. `--quiet` suppresses informational progress;
mandatory attribution notices may remain. `--help`, `--version`, `doctor` and
source listing never bootstrap downloads. Valid online queries prepare/check
enabled sources; offline queries never download data.

| Exit code | Meaning |
| --- | --- |
| 0 | Command completed successfully, including an empty search result. |
| 1 | One or more explicitly updated sources failed. Other valid snapshots remain usable. |
| 2 | Invalid arguments/query, missing required local data, or an operational failure. |
| 130 | Interrupted by the user. |

On a failed JSON/CSV/GeoJSON search, stdout is empty; stderr remains human-readable.
Argparse usage errors also use exit 2. Human table layout and diagnostic wording
are not machine interfaces.

## Search envelopes

`near --format json` and `GET /api/search` share the same envelope. The API adds
the complete weighted `map`; CLI JSON omits it. JSON/GeoJSON envelopes include
`schema_version: 1` and `ipglobe_version`, the application version.

| Field | Stable meaning |
| --- | --- |
| `query` | Normalized latitude, longitude, radius_km, family, ASN or null, selected ASN IDs or null, and optional viewport bounds. |
| `scope` | `kind` is `radius` or `viewport`; `bounds` is an object or null; `within_search_radius` is true. |
| `total_observations` | Complete count of geographic range observations, or matched ASN segments when filtering. Not unique addresses or devices. |
| `total_geographic_observations` | Original matching geographic records before ASN partitioning. |
| `count_unit` | `range observations` or `matched range segments`. |
| `returned`, `truncated` | Row count and whether more matching observations/segments exist beyond the row limit. |
| `results` | Returned rows in nondecreasing reported distance, with source/family/start-address tie ordering within the returned sample. Tied samples can change with datasets. |
| `place` | Resolved GeoNames place object for CLI place searches, otherwise null. |
| `sources` | Selected geographic snapshot versions, fingerprints, check times, licenses, attribution and lineage. |
| `unavailable_sources` | Enabled sources needing attention, with ID and reason. A warning does not imply that other ready snapshots failed. |
| `asn_filter` | Null without an ASN filter; otherwise any-selected-provider policy and participating snapshots. |
| `meaning` | Human-readable interpretation of distance/counts. |

Rows retain source/version/fingerprint, address family, inclusive `start_ip` and
`end_ip`, original geographic endpoints/observation ID, location, distance in km,
native ASN/organization, license and attribution. Unknown ASN/accuracy values are
JSON null. A provider may use an empty organization string. `accuracy_radius_km`
remains null when no numeric radius is available; `provider_accuracy` preserves
the publisher's raw string rating or null.

`asn_matches`, `asn_organizations` and `start_ip_context` are always arrays,
including `[]` when empty. Without filtering, `asn`/`organization` are the native
geographic values. With filtering, `asn` is the requested ASN; returned intervals
are clipped and split at supporting ASN boundaries. Differing organization labels
remain in `asn_organizations`, with the single `organization` empty when ambiguous.
Every `asn_matches` entry covers the entire returned segment and retains its
original ASN range, source/version/fingerprint/license/attribution. In contrast,
`start_ip_context` applies only to the first returned address.

The optional map counts every match in the current scope independently of the
table sample. Source-location weights, original-record weights and segment weights
are separate. Grid cells are display aggregates built after source-coordinate
filtering; they are not network or physical boundaries. Counts may overlap between
providers, including providers sharing upstream data.

## Other JSON and exports

- `/api/status` and `/api/places?q=...` have versioned envelopes. Status retains
  `version` as an application-version alias; use `ipglobe_version` consistently.
- `sources list|status --format json` remains an **array**, validated by the
  schema's `sourceList` definition. It has no envelope/version marker, preserving
  the pre-1.0 shape; the CLI/package version identifies this contract.
- CSV retains its existing 27-column header/order, defined by `CSV_FIELDS` in
  `ipglobe.contract`. Empty scalar cells represent absent values. The three array
  columns are JSON arrays, not Python representations. There is no metadata row.
- CIDR stdout contains one canonical CIDR per line for the returned row sample.
  Exact duplicates are removed; overlaps can remain. It is not an export of all
  matches when the row limit truncated them. Attribution notices use stderr.
- GeoJSON stdout is a versioned FeatureCollection of point features whose
  properties are the same returned rows. `metadata` retains query, scope, counts,
  truncation and provenance. Map JSON downloads retain the visible scope and the
  displayed range sample; they do not silently imply a complete range export.

## Local HTTP API

All search filters use GET query parameters. Required: finite `lat`, `lon`.
Optional: `radius_km` (25 default, >0..2000), `family`, repeated `source`, `asn`,
repeated `asn_source`, `limit` (200 default, 1..1000), and all four viewport fields
`west`, `south`, `east`, `north` together. The same input semantics apply in CLI
and API. A different default limit does not change complete totals.

An error is JSON with the version metadata, `error.code`, `error.message`,
`error.fields` (an array of request-field paths, possibly empty), and `detail`, a
message alias retained for existing clients. Messages are human-readable and may
improve; consumers should branch on status/code and fields.

| HTTP status | `error.code` |
| --- | --- |
| 400 | `invalid_query`, `host_not_allowed` |
| 403 | `cross_origin_forbidden` |
| 404 / 405 | `not_found` / `method_not_allowed` |
| 422 | `validation_error`, with paths such as `query.lat` |
| 429 | `query_busy`, with `Retry-After: 1` |
| 503 | `snapshot_unavailable` |
| 500 | `internal_error`; implementation details stay in server diagnostics |

Unexpected HTTP errors use `http_error`. Success responses use application/json;
specification endpoints (`/api/schema`, `/api/openapi.json`) return their native
schema documents and `/api/docs` returns HTML. These are not search envelopes.
Cross-origin requests and unrelated Host names are rejected. Empty searches use
HTTP 200 with zero counts and empty arrays.
