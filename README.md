# IPGlobe

**Explore IP address ranges by geographic location.**

IPGlobe is a local-first CLI and interactive map for finding published IP range observations around a city or coordinates. It downloads account-free open datasets, builds spatial indexes and keeps each provider's observations and provenance separate.

![IPGlobe interactive map with visible network clusters and matching ranges](docs/images/ipglobe-map.png)

![IPGlobe command-line interface and available commands](docs/images/ipglobe-cli.png)

Version **1.0.0** provides a stable [CLI/API/JSON contract](docs/contract-v1.md), a compact byte-bounded ASN cache, and visible-area map results on the shared search engine. The 2015 IpByGeo prototype is preserved at Git tag `legacy-ipbygeo-2015`.

## Install

Download the wheel or source package from the [1.0.0 release](https://github.com/blackploit/IPGlobe/releases/tag/v1.0.0), verify `SHA256SUMS`, and install the wheel with `python -m pip install ./ipglobe-1.0.0-py3-none-any.whl`. The release also includes the JSON schema and a commit/build receipt. Dataset downloads remain separate from the package. See [release notes](CHANGELOG.md) and the [stable contract](docs/contract-v1.md).

Python 3.11 or later is required. Linux is verified; other platforms are not yet qualified.

```bash
git clone git@github.com:blackploit/IPGlobe.git
cd IPGlobe
python3 -m venv .venv
.venv/bin/python -m pip install -e .
source .venv/bin/activate
ipglobe --help
```

## Find ranges

```bash
ipglobe near "Santiago, Chile" --radius 25km
ipglobe near "London, GB" --radius 10mi --format json
ipglobe near --lat -33.4489 --lon -70.6693 --radius 25km --family ipv6
ipglobe near --lat 51.5074 --lon -0.1278 --radius 500m --source dbip-city
ipglobe --offline near --lat -33.4489 --lon -70.6693 --radius 25km
```

The **first valid query automatically prepares all enabled account-free sources**. It announces the data directory, downloads the latest available files and builds indexes. Allow several GiB of disk space and several minutes for the first import; exact requirements depend on publisher releases.

Progress goes to stderr and includes percentage, bytes, transfer speed, elapsed time and ETA when measurable. Unknown totals use an indeterminate indicator. Import counters and indexing stages are explicit; index-building ETA is not invented. Ctrl+C preserves valid snapshots and resumable downloads.

Global switches (`--data-dir`, `--offline`, `--quiet`) must precede the subcommand. `--help`, `--version`, source listing and `doctor` do not download data. `--offline` makes no network requests and requires installed data.

City lookup uses the locally downloaded GeoNames gazetteer. Ambiguous names return candidates: use a country, `--place-id` or coordinates to choose explicitly. Coverage is limited to the published cities500 dataset and its aliases, not street addresses.

## Interactive map

```bash
ipglobe map
ipglobe map --port 8766 --no-browser
ipglobe --offline map
```

The command prepares enabled sources when needed, serves the bundled interface on **http://127.0.0.1:8765**, and opens your browser. Ctrl+C stops the server. It binds only to loopback; this is a local application, not a hosted service. The default port can be changed. A browser with WebGL2 support is required; Node.js is not needed to install or run the map.

- Search locally by city or `latitude, longitude`. Ambiguous names offer candidates; autocomplete uses the installed GeoNames index.
- Adjust the radius with the slider or numeric field (0.1–2,000 km in the map), click to choose a center or drag its pin. Zooming, panning and resizing automatically update visible totals, source counts and the result table. The selected center, radius, sources, family and ASN remain search constraints.
- Filter by geographic source, IPv4/IPv6 and ASN. The ASN filter intersects every geographic source with the installed ASN datasets. Choose all ready datasets (a match from any one is enough) or a specific dataset to compare attribution. Returned segments respect both geographic and ASN range boundaries.
- Click weighted clusters to zoom, and click a source location or table row for details. Cluster labels count range observations, or matched segments with an ASN filter, not devices. Details show supporting ASN datasets, their original ranges and the geographic provider's native ASN.
- Inspect versions, provider lineage and licenses; export JSON or copy the corresponding CLI command.
- Use the responsive filter drawer on narrow screens. The search center, camera center, zoom and filters are retained in the URL hash.

The counters and table cover **all matching observations whose reported source coordinates are in the visible map and within the selected radius**. Totals are independent of the table's first 200 rows: zooming fetches a new sample from that area, including ranges absent from the previous sample. Source badges and clusters use the same visible scope. Moving beyond the search circle produces an empty result; use the fit-area button to see the complete radius again.

The map stays north-up without tilt so its geographic viewport matches the visible rectangle. Queries wait briefly for camera movement to settle, cancel superseded requests and prevent old responses from overwriting the new view. Results and exports are marked as updating during movement. The API filters original source coordinates **before** bounded display cells and browser clustering, so an aggregate's center never decides which original locations count. Very dense visible queries retain all observation/location weights; the interface identifies aggregates. JSON export includes the complete weighted visible map and the displayed range sample, with viewport bounds, totals and truncation metadata. Copied CLI commands reproduce the visible scope using `--bounds`.

Street cartography comes from OpenFreeMap / OpenMapTiles / OpenStreetMap and needs a connection. `--offline map` uses bundled Natural Earth country geometry and Noto Sans glyphs, with no remote browser resources. Place lookup and IP queries stay local in both modes. Detailed cartography falls back to the local basemap if its resources fail. Provider license notices remain available in both modes.

The version-one schema is bundled in the wheel and served at `/api/schema`; the documented error envelope has stable machine codes. The read-only local API exposes `/api/status`, `/api/places?q=...`, `/api/search?lat=...&lon=...&radius_km=...` and API documentation at `/api/docs`. Supply `west`, `south`, `east` and `north` together to intersect the radius with a viewport; omitting all four returns the complete radius. Bounds are inclusive; `west > east` crosses the antimeridian. Geographic filters are repeated `source` parameters; ASN dataset filters are repeated `asn_source` parameters and require `asn`. The API validates finite coordinates, radius, family and ASN, rejects cross-origin requests/untrusted hostnames and bounds expensive concurrent queries. Query failures clear displayed results rather than leaving a stale export active.

The CLI can reproduce the same viewport intersection:

```bash
ipglobe --offline near --lat -33.4489 --lon -70.6693 --radius 25km --bounds=-70.7,-33.5,-70.65,-33.4 --format json
```

`scope.kind` distinguishes `viewport` from `radius`; `query.bounds` identifies an applied viewport. This is a filter on published location estimates, not an IP interval or a network boundary. Dataset licenses and ASN interval provenance are preserved.

## Manage sources

```bash
ipglobe sources list
ipglobe sources status --format json
ipglobe sources update
ipglobe sources update --source ipapi
ipglobe sources update --source dbip-city --force
ipglobe sources disable ipscope
ipglobe sources enable ipscope
ipglobe doctor
```

Ten dataset adapters from eight data publishers are enabled by default. No accounts or keys are needed:

| ID | Data | License | Channel |
| --- | --- | --- | --- |
| `dbip-city` | City coordinates and IP intervals | CC BY 4.0 | Official monthly download |
| `dbip-asn` | ASN and organization | CC BY 4.0 | Official monthly download |
| `ipapi` | IPv4/IPv6 geolocation, raw accuracy rating | CC BY-SA 4.0 | Official free ZIPs |
| `ipgeo-community` | City observations and native ASN where present | CC BY-SA 4.0 | Official GitHub release |
| `iptoasn` | ASN, network description and country code | PDDL 1.0 | Official hourly download |
| `iplocate-country` | Country | CC BY-SA 4.0 | Publisher's Git LFS mirror |
| `iplocate-asn` | ASN and organization | CC BY-SA 4.0 | Publisher's Git LFS mirror |
| `ipscope` | Country and ASN | CC BY 4.0 | Official manifest with SHA-256 |
| `geonames` | City names, aliases, countries and coordinates | CC BY 4.0 | Official cities500 and countryInfo files |
| `ipinfo` | Country and ASN, IPv4/IPv6 | CC BY-SA 4.0 | Reviewed Alice39s community mirror; immutable GitHub releases and SHA-256 |

IPLocate's mirror may lag its account download channel. `rolling` means no trustworthy release date was available; the content fingerprint identifies the imported files. Source check time and dataset version are distinct.

The operational catalogue contains implemented adapters only. IP2Location DB11, MaxMind, arbitrary operator geofeeds and ip-api.dev were reviewed and removed from `sources list`; their download, format, freshness and reuse constraints are recorded in the [source review](docs/source-review-2026-12-02.md). No account or token is requested for supported sources.

IPinfo Lite is downloaded through **Alice39s/ipinfo-csv-lite, a community mirror**, rather than IPinfo’s authenticated download endpoint. Its source label, attribution and saved release metadata identify that distinction. The adapter requires an immutable stable release, matching GitHub asset and manifest SHA-256 values, and the expected database license. It retains the license, checksums and release details locally. IPGlobe verifies the mirror’s artifact integrity; this does not authenticate the dataset directly against an IPinfo signature. The mirror supplies country and ASN context, not city coordinates, and therefore does not add map points.

The catalogue is reviewed and finite. This release includes all account-free sources admitted by that review, not every IP dataset on the Internet. Additions require an official channel, appropriate data rights, explicit publisher/distributor provenance, a streaming adapter and real-data qualification. A reviewed community mirror may provide the account-free channel when the original data license permits redistribution.

## Results and exports

```bash
ipglobe near "London, GB" --radius 25km --limit 50 --format json > result.json
ipglobe near "London, GB" --radius 25km --format csv > result.csv
ipglobe near "London, GB" --radius 25km --format geojson > result.geojson
ipglobe near "London, GB" --radius 25km --format cidr > ranges.txt 2> notices.txt
```

The default limit is 100 **range observations** (or **matched range segments** with `--asn`), with the total and truncation flag reported. A result is an interval attributed to a location, not an individual device. Multiple sources, and sometimes one provider, have overlapping ranges. Counts are not unique addresses, hosts or people. CIDR export decomposes returned intervals without enumeration; exact duplicate CIDRs are removed, but overlapping blocks can remain. Preserve the notices and prefer JSON/CSV when distributing results with provenance.

Search JSON declares `schema_version: 1` and `ipglobe_version`. It includes source version, content fingerprint, coordinates, distance, raw provider accuracy, license, attribution and unavailable-source warnings. Distances use a spherical Earth (mean radius 6371.0088 km) and refer to reported city coordinates. Searches handle the antimeridian and poles. Unknown accuracy radii remain null; provider ratings are not converted into confidence percentages. Missing-city records are excluded from the spatial index. Valid coordinates such as `0,0` are not automatically rejected.

`start_ip_context` contains network/country enrichment **for the first returned address only**. It never supplies whole-range ASN attribution. Without `--asn`, the displayed `asn` and `organization` come from the geographic provider. No scans, probes or requests to returned IPs are performed.

## ASN range filtering

```bash
ipglobe --offline near "Santiago, Chile" --radius 25km --asn 13335
ipglobe --offline near "Santiago, Chile" --asn 13335 --source dbip-city --asn-source dbip-asn --format json
ipglobe --offline near "Santiago, Chile" --asn 13335 --asn-source iptoasn --asn-source iplocate-asn --family ipv6
```

By default, `--asn` uses all **enabled, ready ASN datasets**: DB-IP ASN, IPtoASN, IPLocate ASN, ipscope and IPinfo Lite. Repeat `--asn-source` to select a subset. Country-only datasets do not participate. If no ASN dataset is ready, the query fails with setup guidance instead of falling back to a native field. Existing downloads work immediately; no migration or redownload is required.

The policy is **any selected ASN dataset**, not consensus. A provider can attribute a range differently from another provider or from the geographic dataset. Each geographic interval is intersected with the matching ASN intervals, using inclusive endpoints, and split wherever the supporting evidence changes. Holes stay excluded; adjacent geographic observations remain separate. Agreement adds evidence rather than duplicate rows. Neither IPv4 nor IPv6 addresses are enumerated.

For example, a geographic range `.0–.255` intersected with matching ASN ranges `.64–.127` and `.192–.223` returns those two segments. It does not return the intervening hole or either outer tail.

Filtered JSON/CSV/GeoJSON retain `geographic_start_ip`, `geographic_end_ip`, `geographic_observation_id`, `native_asn` and `native_organization`. `asn_matches` lists every supporting ASN interval with its provider, version, content fingerprint, organization, license and attribution. `asn` is the requested ASN. Differing organization labels remain in `asn_organizations`; the single `organization` field is empty when there is no unique label. CIDR export decomposes the clipped intervals.

`total_observations` and complete map weights count the resulting **matched range segments**; `total_geographic_observations` counts the original geographic records that supplied them. `count_unit` makes that distinction explicit. Neither count measures unique addresses or independent confirmations. The table limit never limits map totals.

ASN interval selections use immutable packed indexes with a **64 MiB retained-index budget** and at most four LRU entries, keyed by selected snapshot fingerprints and source metadata. Large selections such as AS13335 fit without retaining a Python object per range. Concurrent misses are built one at a time; entries exceeding the byte budget are served without being retained. This budget covers accounted index buffers/tables and metadata, not total process RSS, SQLite or per-query working memory. Updates and source disabling change the selection. Older snapshots are scanned once per uncached ASN; new ASN imports include an ASN lookup index.

## Updates and recovery

Queries check enabled sources when their adapter's hourly, daily or weekly check interval expires. Explicit `sources update` checks immediately; `--force` also rebuilds unchanged content. Conditional HTTP requests are used when supported. Otherwise an unchanged file may transfer again but is not reimported. Changed content triggers rebuilding even at the same URL/version. Queries continue with valid installed snapshots after source failures and expose those failures. Explicit update exits nonzero when a selected source fails.

Downloads use HTTPS, bounded files, retries/backoff, validated range resume and publisher checksums when available. Local SHA-256 receipts identify every file; they are not independent publisher signatures. Archives are streamed without filesystem extraction. Activation follows a complete import, available publisher checksums and a SQLite integrity check. Staging failures preserve the active snapshot. A local lock serializes writers; readers use completed per-source snapshots.

Data defaults to `$XDG_DATA_HOME/ipglobe` or `~/.local/share/ipglobe`; override with `IPGLOBE_DATA_DIR` or global `--data-dir`. Data and caches remain outside Git. Each source retains its active and previous database plus current compressed files. Older owned snapshots and cache files are removed after activation. Interrupted files can remain for resumption. No perpetual history is collected.

## Development and validation

```bash
python -m pip install -e '.[dev]'
ruff check .
ruff format --check .
pytest -q
python -m build

# Release artifacts (commit inputs first):
python -m pip install -r requirements-build.txt
python scripts/build_release.py --tag v1.0.0 --output dist/release
python scripts/validate_release_package.py dist/release

# Full real-data qualification:
ipglobe sources update
python scripts/validate_real_data.py
python scripts/validate_asn_cache.py

# With a running local map:
python scripts/validate_map_data.py --url http://127.0.0.1:8765
python scripts/validate_asn_data.py --url http://127.0.0.1:8765
python scripts/validate_viewport_data.py --url http://127.0.0.1:8765
```

Browser assets are pinned in `frontend/package-lock.json` and bundled in the Python wheel with their license notices. To reproduce them, use Node.js 22+, run `npm ci --ignore-scripts` and `npm run vendor` inside `frontend/`. CI verifies that this produces the committed assets. The Playwright CLI check in `scripts/validate_map_browser.cjs` exercises real map interactions against a running server; run it with `playwright-cli --session ipglobe run-code --filename scripts/validate_map_browser.cjs` after opening the app in that session. The additional `scripts/validate_viewport_browser.cjs` check exercises real wheel zoom, dragging, cluster expansion, stale-response protection, visible exports, camera restoration and responsive viewport changes. Browser captures are stored under ignored `output/playwright/`.

Tests cover resume integrity, conditional updates, corrupt caches/files, preservation after failed updates, IPv6, radius boundaries, dateline/polar geometry, ambiguous places, structured output, exact ASN intersections, nested ranges, gaps, provider disagreement, snapshot cache invalidation and clipped exports. The real-data audit compares indexed counts with an independent full scan of imported city locations. It validates import/query behavior, not the physical correctness of vendor geolocation. Retained receipts and the [1.0 qualification report](docs/validation/release-1.0.0.md) are in `docs/validation/`. Release archives normalize timestamps, ordering and ownership using the Git commit timestamp; `RELEASE.json` records the commit and pinned build tools. The release workflow runs CI, checks an isolated installation, uploads to a draft, verifies downloaded hashes and then publishes. Dataset archives and databases are excluded.

## Attribution and license

Code remains under **GPL v2**, preserving the original license. Dataset licenses remain separate and attached to observations and receipts. Retain relevant notices and meet applicable ShareAlike obligations when sharing data or derived databases.

- **DB-IP:** [IP Geolocation by DB-IP](https://db-ip.com), CC BY 4.0.
- **ipapi.is:** [IP geolocation data by ipapi.is](https://ipapi.is), CC BY-SA 4.0.
- **ipgeo / WhoisXML API:** [ipgeo Community](https://github.com/whois-api-llc/ipgeo-community), CC BY-SA 4.0; includes DB-IP and IPtoASN. Release attribution/license text is retained in local state.
- **IPtoASN / Frank Denis:** [IPtoASN](https://iptoasn.com), PDDL 1.0.
- **IPLocate:** IP address data powered by [IPLocate.io](https://iplocate.io), CC BY-SA 4.0.
- **ipscope:** IP data by [ipscope](https://ipscope.io), CC BY 4.0.
- **GeoNames:** [GeoNames](https://www.geonames.org), CC BY 4.0.
- **IPinfo:** IP address data powered by [IPinfo](https://ipinfo.io), CC BY-SA 4.0; distributed through the [Alice39s community mirror](https://github.com/Alice39s/ipinfo-csv-lite).

Lineage remains visible: DB-IP and an ipgeo derivative are not independent confirmations. Provider locations are never averaged into invented coordinates.
