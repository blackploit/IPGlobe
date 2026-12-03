# IPGlobe 1.0.0 qualification

Qualified on December 3, 2026, on Linux with Python 3.12.3. CI also passes on
Linux with Python 3.11, 3.12 and 3.13. Other operating systems remain unqualified.

## Code and packages

The retained real-data/browser receipts identify runtime Git tree
`cc1706c1a22b8929962cb8bc550897522b2f9265` (`src/ipglobe`), including version 1.0.0,
its schema and bundled web assets. Subsequent qualification documentation does
not change that runtime tree. The package preflight used commit
`e879f315788533ac998252a59876a07616748187`.

- **103 automated tests passed**: exact ASN intersections, nested intervals,
  gaps, provider disagreement, snapshot invalidation, compact large selections,
  byte-budget eviction, concurrent cache misses, CLI/API/export contracts,
  errors/concurrency, downloads/recovery and spatial/viewport behavior.
- Two builds of the preflight commit produced identical SHA-256 manifests.
  Archive timestamps/ordering/ownership are normalized and build tools are pinned.
- An isolated installation of the wheel passed CLI version/source listing, bundled
  schema validation, local API success/error/schema/OpenAPI responses and static
  map asset checks. The source archive includes both requested README screenshots.
- The installed wheel also passed the real large-ASN cache audit and nine
  wire-contract checks against real status, places, radius/viewport/IPv6/empty
  queries, JSON/GeoJSON exports and the unchanged sources JSON array.

The versioned release's `RELEASE.json` identifies the final tag commit and build
inputs; `SHA256SUMS` identifies its four payload files. Preflight hashes below
are not a substitute for that final manifest. The release workflow repeats CI,
builds and installs the package at the tag, uploads assets to a draft, downloads
and verifies their hashes, then publishes.

## Real data and interval limits

All ten default adapters are ready: **41,938,503 imported records**, including
place records. Receipts retain versions, fingerprints, file sizes and SHA-256
hashes of the downloaded publisher/mirror files. The final audits read these
complete local snapshots without downloads or requests to returned IP addresses.
Earlier first-run/update/import receipts remain in the qualification history.

- **12 independent full-location scans** agree with indexed spatial counts across
  all three geographic providers, Santiago, London, the antimeridian and pole.
- **16 ASN cases** agree with an independent boundary-partition reference. These
  cover all geographic providers, all five individual ASN datasets, IPv6, another
  real ASN and an absent ASN. Geographic endpoints, holes, changing evidence,
  fingerprints and complete map weights are preserved. All samples match the CLI.
- **6 map API/CLI cases** preserve complete weights, including the dense London
  100 km search and antimeridian.
- **10 viewport cases** match independent location filtering and exact interval
  attribution, including a viewport outside the radius, narrow views, IPv6,
  provider filters and a wrapped antimeridian viewport.

Santiago's unfiltered 25 km search returns 54,689 observations in these snapshots.
The counts describe source observations or matched segments, not unique IPs,
live hosts or physical devices. The audits establish import/query behavior;
they do not independently verify vendors' physical geolocation estimates.

## Large ASN cache

The AS13335 selection spans **644,392 evidence intervals** across five ASN
providers. Its accounted retained index occupies **33,463,566 bytes (31.9 MiB)**,
within the 64 MiB budget. A central Santiago viewport returns 430 matched segments
from 91 geographic observations, with byte-equivalent cold/warm result objects.

| Measurement | Cold | Warm | Warm repeat |
| --- | --- | --- | --- |
| Source checkout | 2.7361 s | 0.1458 s | 0.1367 s |
| Isolated wheel | 3.0437 s | 0.1409 s | 0.1424 s |

Each run records one miss and two hits. The isolated process reports about 71 MiB
resident after construction and a 154 MiB process-local high-water mark; this
includes runtime, query and build working memory, distinct from index accounting.
These are single-host timings for the documented query, not general latency
promises. Dense London intersections still require more work than this viewport.

## Browser

**58 browser checks passed** against the real snapshots in Chrome with a software
WebGL renderer and the offline basemap:

| Workflow | Checks |
| --- | --- |
| Map search, clusters, locations/radius, filters, popup, exports, responsive UI | 19 |
| Exact ASN filters, evidence, IPv6, empty/invalid input, retries, restoration | 16 |
| Wheel zoom, pan, cluster expansion, visible totals/table/export, stale responses | 14 |
| Filter-drawer layout and map viewport resizing | 2 |
| IPinfo/DB-IP source selection, evidence, IPv6 and source readiness | 7 |

The viewport workflows verify complete counters/source badges, newly sampled
visible rows, stable export/CLI bounds, active filters after movement, camera
restoration and mobile resize. The ASN harness allows 60 seconds for a query
that deliberately combines busy retries with dense London intersections; its
initial 30-second wait expired before a valid response completed. The rerun
passed all assertions. Production query semantics were unchanged by that harness
adjustment. Browser workflows reported no JavaScript exceptions. Resource hosts
were checked separately to confirm the offline page used loopback resources only.

## Receipts

- [Full real-data audit](release-1.0.0-real-data.json)
- [ASN independent reference and CLI parity](release-1.0.0-asn-data.json)
- [Map API/CLI equivalence](release-1.0.0-map-data.json)
- [Viewport independent audit](release-1.0.0-viewport-data.json)
- [Checkout cache measurements](release-1.0.0-asn-cache.json)
- [Installed-wheel cache measurements](release-1.0.0-installed-cache.json)
- [Real wire-contract checks from the installed wheel](release-1.0.0-contract-data.json)
- [Reproducible package preflight](release-1.0.0-package.json)
- [Map browser](release-1.0.0-map-browser.json)
- [ASN browser](release-1.0.0-asn-browser.json)
- [Viewport browser](release-1.0.0-viewport-browser.json)
- [Layout browser](release-1.0.0-viewport-layout-browser.json)
- [Source browser](release-1.0.0-source-browser.json)
- [Offline browser resources](release-1.0.0-offline-browser.json)
