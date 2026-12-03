# Review of the five previously unsupported sources

Reviewed on December 2, 2026 (America/Santiago). The admission criteria remain:
no end-user account or token, a working complete download, usable reuse terms,
explicit provenance, a streaming adapter and real-data qualification. A source
entry is now operational rather than a placeholder for an intended integration.

| Candidate | Findings | Decision |
| --- | --- | --- |
| IP2Location LITE DB11 | DB11 is expressly excluded from the restrictive general LITE agreement and licensed separately under CC BY-SA 4.0. Official automated downloads still require an account token; an unauthenticated request redirected to login. The official GitHub repository contains samples. No maintained, complete account-free DB11 channel was verified in this review. | Remove the placeholder. Technically integrable with credentials or a future qualified redistribution channel; not rejected as closed-license data. |
| IPinfo Lite | Official downloads require a token and returned HTTP 401 without one. The data license permits redistribution. Alice39s publishes current account-free releases of country/ASN data, with an explicit CC BY-SA 4.0 database license, checksums and immutable release metadata. | Integrate the reviewed community mirror as `ipinfo`, explicitly identified as a mirror. No city coordinates are inferred. |
| MaxMind GeoLite | Official automation requires an account ID and license key. The GeoLite EULA contains additional conditions, including promptly updating and destroying older data within 30 days after an update. An arbitrary public mirror does not resolve those conditions for IPGlobe's offline snapshot/export workflow. | Remove the placeholder. A future optional authenticated adapter would need its own retention and terms design. |
| Operator geofeeds | This is a format/discovery ecosystem rather than a single licensed dataset. RFC 8805 carries prefix, country, region, city and postal-code fields, not latitude/longitude. RFC 9632 also requires range-authority checks and appropriate discovery/caching behavior. Coordinates would require explicit derived geocoding and terms must be reviewed per publisher. | Remove the generic placeholder. Individually curated feeds are possible future integrations. |
| ip-api.dev | Complete public release assets exist, but the latest release verified through the GitHub API was `2026.08.12`, published August 12, 2026. Its NOTICE preserves per-operator geofeed terms and CAIDA/upstream conditions; a CC BY label on the compilation does not settle those inputs. Its geolocation also derives substantially from already supported DB-IP and GeoNames. | Remove the placeholder. Freshness and upstream reuse remain unresolved for the default catalogue. |

## IPinfo distribution and verification

- Data publisher: [IPinfo](https://ipinfo.io/developers/ipinfo-lite-database).
- Distributor: [Alice39s/ipinfo-csv-lite](https://github.com/Alice39s/ipinfo-csv-lite).
- Verified release: [2.0.0-2026-12-02](https://github.com/Alice39s/ipinfo-csv-lite/releases/tag/2.0.0-2026-12-02), published December 2, 2026 at 12:12:39 UTC; GitHub reported `immutable: true`.
- Dataset: `ipinfo-lite.csv.gz`, 22,635,708 compressed bytes; SHA-256
  `5ccf15983b52bc52229bb093c66b57525487ea5c6a0044d5013590d108c7d2a4`.
- The adapter compares the checksum manifest with GitHub's asset digest, pins
  downloads to that release, verifies the complete downloaded file, and retains
  the release metadata, manifest and database license. Unqualified releases,
  inconsistent hashes, unexpected download channels and changed licenses fail
  without replacing a valid installed snapshot.
- The distributor's published workflow and conversion code were reviewed. They
  fetch official IPinfo inputs using the distributor's token and check IPinfo's
  checksum endpoint before conversion. IPGlobe does not use or request that token.
  These are mirror-provenance observations, not independent authentication of an
  IPinfo-signed dataset. Sigstore attestations are advertised by the mirror but
  are not verified by this adapter.
- A complete import produced **3,515,308 records**, including IPv4/IPv6 CIDRs and
  bare single addresses. Bare addresses remain singleton intervals. Country and
  ASN fields feed first-address context and exact ASN intersections; no city-level
  location or map coordinate is invented.

The catalogue now contains ten implemented datasets from eight data publishers,
including five ASN datasets. The four removed IDs are no longer accepted by source
commands. Existing stored snapshots are not deleted by catalogue cleanup. Source
configuration for removed IDs has no effect on admitted sources.

## Primary references

- [IP2Location LITE terms, including the DB11 scope exclusion](https://www.ip2location.com/lite-terms)
- [IP2Location download and redistribution FAQ](https://lite.ip2location.com/faq)
- [Official IP2Location sample databases](https://github.com/ip2location/sample-databases)
- [IPinfo Lite schema, licensing and download documentation](https://ipinfo.io/developers/ipinfo-lite-database)
- [MaxMind authenticated downloads](https://support.maxmind.com/knowledge-base/articles/using-maxmind-license-keys)
- [MaxMind GeoLite EULA](https://www.maxmind.com/en/geolite/eula)
- [RFC 8805: geofeed format](https://www.rfc-editor.org/rfc/rfc8805.html)
- [RFC 9632: discovering and authenticating geofeeds](https://www.rfc-editor.org/rfc/rfc9632.html)
- [ip-api.dev upstream NOTICE](https://github.com/ip-api-dev/free-datasets/blob/main/NOTICE)
- [ip-api.dev release 2026.08.12](https://github.com/ip-api-dev/free-datasets/releases/tag/2026.08.12)

These are source-admission decisions for IPGlobe's current workflow, not a claim
that every possible use or distribution of an excluded dataset is prohibited.
