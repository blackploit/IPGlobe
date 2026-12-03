# IPGlobe qualification history

The latest qualification is the [IPGlobe 1.0.0 release report](release-1.0.0.md).
The preceding source milestone is the [source catalogue review and IPinfo integration](source-catalog-2026-12-02.md).
The viewport milestone is [IPGlobe 0.4.0 visible-area results](viewport-2026-12-02.md).
The ASN milestone is [IPGlobe 0.3.0 exact ASN range filtering](asn-2026-12-02.md).
The earlier interactive-map milestone is documented in [IPGlobe 0.2.0 map qualification](map-2026-12-02.md). The receipts below retain the original CLI milestone.

Checked on December 2, 2026, on Linux with Python 3.12.3.

- **27 automated tests passed**, including interactive terminal output isolation, valid/invalid HTTP resume, failed-update preservation, cache tampering, IPv6, radius boundaries, antimeridian/polar searches and place ambiguity.
- All **nine default dataset adapters from seven publishers** downloaded and imported complete real files: **38,423,195 records**, including gazetteer entries. These are observations, not unique IP addresses or devices.
- **12 spatial audits** compared indexed results against an independent full scan using the spherical law of cosines. All matched. Positive dateline/pole cases are additionally covered by automated fixtures; the real-data edge cases had zero matches.
- Santiago queries returned **54,689 observations within 25 km**, and **8,135 IPv6 observations within 100 km** in these snapshots. These are query/import checks, not ground truth for physical location.
- A second full update produced **11 conditional cache hits**, nine unchanged snapshots and no reimports.
- A first CLI query from an empty temporary data directory downloaded and imported the full DB-IP City dataset with an interactive stderr terminal. Setup notice, percentage, elapsed/remaining columns and uncontaminated stdout JSON were verified. Other default adapters were qualified in the complete import above. Temporary test data was removed.
- Wheel and source distributions built successfully. The wheel was installed into a fresh isolated environment, where version and source listing worked without bootstrap.

Machine-readable receipts:

- [Complete real-data audit](real-data-2026-12-02.json)
- [First-run terminal audit](first-run-terminal-2026-12-02.json)
- [Update-cycle audit](update-cycle-2026-12-02.json)

To repeat the data audits after installing the package:

```bash
ipglobe sources update
python scripts/validate_real_data.py
python scripts/validate_first_run.py
```

The first script is read-only against installed snapshots. The second performs a real download and import in a temporary directory and is Linux-specific. Imported databases and raw archives are deliberately excluded from Git; receipts retain versions, hashes, sizes, statistics and attribution identifiers.
