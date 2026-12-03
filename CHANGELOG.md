# Changelog

## 1.0.0

The first stable release of IPGlobe: a local CLI and interactive map for exploring
published IP range observations by location. The original 2015 IpByGeo prototype
remains available at `legacy-ipbygeo-2015`.

- Manage ten account-free dataset adapters with automatic initial downloads,
  progress, ETA, conditional updates, integrity checks and recoverable snapshots.
  Provider/distributor attribution and dataset licenses remain attached to results.
- Search city names or coordinates by radius, including IPv4, IPv6, antimeridian
  and polar queries. Export JSON, CSV, GeoJSON or CIDRs without enumerating addresses.
- Explore a bundled interactive map with weighted clusters, source/family/ASN
  filters, adjustable radius, local place lookup and offline basemap assets.
  Visible totals, source badges, tables and exports follow zoom/pan/resize.
- Apply ASN filters to every geographic provider using exact inclusive interval
  intersections from five ASN datasets, preserving gaps, geographic limits and
  changes in supporting evidence.
- Cache large ASN selections in compact immutable indexes, bounded by a 64 MiB
  retained-index budget and four LRU entries. Concurrent misses build once.
- Freeze the version-one CLI/API/JSON contract, retain CSV column order and the
  source-list JSON array, add `schema_version`/`ipglobe_version` to envelopes and
  publish a bundled JSON Schema plus stable API error codes.
- Include README screenshots of the map and CLI, a source admission review and
  real-data/browser qualification receipts.
- Distribute a Python wheel, source archive, standalone schema, build receipt and
  SHA-256 checksums through the versioned GitHub release.

### Upgrade and compatibility

Python 3.11+ is required; Linux is qualified with Python 3.11, 3.12 and 3.13 in CI.
Other operating systems are not yet qualified. Install the release wheel in a
virtual environment, or upgrade an existing installation with
`python -m pip install --upgrade ./ipglobe-1.0.0-py3-none-any.whl`.

Existing IPGlobe snapshots need no migration or mandatory redownload. Data remains
outside the package. `sources list` now advertises implemented adapters only;
unsupported placeholders were removed. IPinfo Lite uses an explicitly attributed,
reviewed community mirror. See [source admission](docs/source-review-2026-12-02.md).

JSON consumers must tolerate additive fields in 1.x and use `schema_version` for
the structured contract. Source listing stays a raw array. API failures now use
documented error codes; `detail` remains available. See the
[contract and exit codes](docs/contract-v1.md).

Counts describe provider observations or matched range segments, not unique IPs,
live hosts or physical devices. Package checksums identify the published artifacts;
they do not establish the physical accuracy of geolocation data.

## 0.4.0 and earlier

Development releases introduced automatic source management, the shared CLI/map
engine, exact ASN intersections and visible-area map filtering. Their versioned
history remains in Git tags and commits.
