# Source catalogue qualification

Checked December 2, 2026 (America/Santiago). This is an update on top of 0.4.0,
not publication of a 1.0.0 release. See the [five-source review](../source-review-2026-12-02.md)
and [1.0 readiness assessment](../1.0-readiness.md).

- **86 automated tests passed**, including the existing geography, downloads,
  updates, ASN intersections and viewport cases. Added coverage verifies the
  IPinfo mirror's immutable-release policy, checksum/channel/license validation,
  IPv4/IPv6 CIDRs and singleton addresses, country context, exact ASN clipping,
  visible weights and the operational catalogue without unsupported placeholders.
- **The complete IPinfo download and import succeeded:** 3,515,308 records,
  comprising 1,411,933 IPv4 and 2,103,375 IPv6 records. The compressed dataset's
  SHA-256 matched both its checksum manifest and GitHub asset digest. All ten
  admitted local sources are ready; none requires an end-user account or token.
- **16 independent real-data comparisons passed.** Every geographic source and
  all five ASN sources have positive cases. The independent location/boundary
  reference, API and CLI agreed on segment totals, original geographic records,
  table samples, evidence and complete map weights. The IPinfo-only London
  AS13335 query produced 9,880 segments from 842 geographic observations across
  the selected geographic providers. These are not unique addresses or devices.
- **Seven focused browser checks passed:** the ten-source catalogue, explicit
  mirror attribution in the license dialog, IPinfo selection and complete map
  weights, intersection with DB-IP City without a native ASN field, IPv6, JSON
  export with evidence, and absence of browser exceptions.
- A new wheel/source build succeeded. A fresh isolated environment installed the
  wheel, listed ten supported sources and reproduced an IPinfo-filtered real
  DB-IP City query through both the API and CLI.

Machine-readable receipts:

- [Source catalogue and complete IPinfo import](source-catalog-import-2026-12-02.json)
- [Independent ASN comparisons with all five datasets](source-catalog-asn-data-2026-12-02.json)
- [Focused catalogue and IPinfo browser workflow](source-catalog-browser-2026-12-02.json)

Large AS13335 selections exceeded the existing cache budget; observed cold query
times were several seconds. See the readiness assessment for that remaining
performance refinement. Artifact hashes verify the community mirror's integrity,
not an independently authenticated IPinfo signature. No raw database is committed.
