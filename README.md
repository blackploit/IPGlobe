# IPGlobe

**Explore IP address ranges by geographic location.**

IPGlobe is a local-first CLI and interactive map for finding published IP range observations around a city or coordinates. It downloads account-free open datasets, builds spatial indexes and keeps each provider's observations and provenance separate.

Version **0.2.0** adds the interactive map on the same query engine as the CLI. The 2015 IpByGeo prototype is preserved at Git tag `legacy-ipbygeo-2015`.

## Install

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
- Adjust the radius with the slider or numeric field (0.1–2,000 km in the map), click to choose a center or drag its pin.
- Filter by geographic source, IPv4/IPv6 and native ASN. ASN filtering retains CLI semantics: only a geographic provider's own ASN field is used. Currently ipgeo Community has that field; DB-IP City and ipapi.is do not. First-address enrichment is never misapplied to entire ranges.
- Click weighted clusters to zoom, and click a source location or table row for details. Cluster labels count range observations, not devices.
- Inspect versions, provider lineage and licenses; export JSON or copy the corresponding CLI command.
- Use the responsive filter drawer on narrow screens. Map position and filters are retained in the URL hash.

The map covers **all matching observations**, independently of the table's first 200 rows. It groups records by source location before browser clustering. Very dense queries use bounded geographic display cells with preserved observation/location weights; the interface identifies these aggregates. Narrow the radius to inspect individual source locations. JSON export includes the complete weighted map and the displayed range sample, with totals and truncation metadata.

Street cartography comes from OpenFreeMap / OpenMapTiles / OpenStreetMap and needs a connection. `--offline map` uses bundled Natural Earth country geometry and Noto Sans glyphs, with no remote browser resources. Place lookup and IP queries stay local in both modes. Detailed cartography falls back to the local basemap if its resources fail. Provider license notices remain available in both modes.

The read-only local API exposes `/api/status`, `/api/places?q=...`, `/api/search?lat=...&lon=...&radius_km=...` and API documentation at `/api/docs`. Source filters are repeated `source` parameters. The API validates finite coordinates, radius, family and ASN, rejects cross-origin requests/untrusted hostnames and bounds expensive concurrent queries. Query failures clear displayed results rather than leaving a stale export active.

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

Nine dataset adapters from seven publishers are enabled by default. No accounts or keys are needed:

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

IPLocate's mirror may lag its account download channel. `rolling` means no trustworthy release date was available; the content fingerprint identifies the imported files. Source check time and dataset version are distinct.

IP2Location DB11, IPinfo Lite and MaxMind are listed as **blocked** because their channels require credentials or applicable agreements; their adapters are not included in this release. Arbitrary geofeeds and ip-api.dev are blocked pending upstream reuse review. `sources list` explains each exclusion. Public availability alone is not treated as an open license.

The catalogue is reviewed and finite. This release includes all account-free sources admitted by that review, not every IP dataset on the Internet. Additions require an official channel, appropriate data rights, a streaming adapter and real-data qualification.

## Results and exports

```bash
ipglobe near "London, GB" --radius 25km --limit 50 --format json > result.json
ipglobe near "London, GB" --radius 25km --format csv > result.csv
ipglobe near "London, GB" --radius 25km --format geojson > result.geojson
ipglobe near "London, GB" --radius 25km --format cidr > ranges.txt 2> notices.txt
```

The default limit is 100 **observations**, with the total and truncation flag reported. A result is an interval attributed to a location, not an individual device. Multiple sources, and sometimes one provider, have overlapping ranges. Counts are not unique addresses, hosts or people. CIDR export decomposes returned intervals without enumeration; exact duplicate CIDRs are removed, but overlapping blocks can remain. Preserve the notices and prefer JSON/CSV when distributing results with provenance.

JSON includes version, content fingerprint, coordinates, distance, raw provider accuracy, license, attribution and unavailable-source warnings. Distances use a spherical Earth (mean radius 6371.0088 km) and refer to reported city coordinates. Searches handle the antimeridian and poles. Unknown accuracy radii remain null; provider ratings are not converted into confidence percentages. Missing-city records are excluded from the spatial index. Valid coordinates such as `0,0` are not automatically rejected.

`start_ip_context` contains network/country enrichment **for the first address only**. Its ASN must not be applied to the entire geographic interval. Native ASN fields remain separate. `--asn` filters only the geographic provider's native ASN; providers lacking that field will not match. No scans, probes or requests to returned IPs are performed.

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

# Full real-data qualification:
ipglobe sources update
python scripts/validate_real_data.py

# With a running local map:
python scripts/validate_map_data.py --url http://127.0.0.1:8765
```

Browser assets are pinned in `frontend/package-lock.json` and bundled in the Python wheel with their license notices. To reproduce them, use Node.js 22+, run `npm ci --ignore-scripts` and `npm run vendor` inside `frontend/`. CI verifies that this produces the committed assets. The Playwright CLI check in `scripts/validate_map_browser.cjs` exercises real map interactions against a running server; run it with `playwright-cli --session ipglobe run-code --filename scripts/validate_map_browser.cjs` after opening the app in that session. Browser captures are stored under ignored `output/playwright/`.

Tests cover resume integrity, conditional updates, corrupt caches/files, preservation after failed updates, IPv6, radius boundaries, dateline/polar geometry, ambiguous places and structured output. The real-data audit compares indexed counts with an independent full scan of imported city locations. It validates import/query behavior, not the physical correctness of vendor geolocation. Retained receipts are in `docs/validation/`.

## Attribution and license

Code remains under **GPL v2**, preserving the original license. Dataset licenses remain separate and attached to observations and receipts. Retain relevant notices and meet applicable ShareAlike obligations when sharing data or derived databases.

- **DB-IP:** [IP Geolocation by DB-IP](https://db-ip.com), CC BY 4.0.
- **ipapi.is:** [IP geolocation data by ipapi.is](https://ipapi.is), CC BY-SA 4.0.
- **ipgeo / WhoisXML API:** [ipgeo Community](https://github.com/whois-api-llc/ipgeo-community), CC BY-SA 4.0; includes DB-IP and IPtoASN. Release attribution/license text is retained in local state.
- **IPtoASN / Frank Denis:** [IPtoASN](https://iptoasn.com), PDDL 1.0.
- **IPLocate:** IP address data powered by [IPLocate.io](https://iplocate.io), CC BY-SA 4.0.
- **ipscope:** IP data by [ipscope](https://ipscope.io), CC BY 4.0.
- **GeoNames:** [GeoNames](https://www.geonames.org), CC BY 4.0.

Lineage remains visible: DB-IP and an ipgeo derivative are not independent confirmations. Provider locations are never averaged into invented coordinates.
