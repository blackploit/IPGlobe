"""Shared application operations for the command line and local map API."""

from .asn import select_asn
from .mapdata import LocationCollector
from .models import IPGlobeError
from .query import enrich, place_candidates, resolve_place, search
from .viewport import bounds_value


class SearchService:
    def __init__(self, manager):
        self.manager = manager

    def places(self, query, country=None):
        gazetteers = self.manager.snapshots(kind=("places",))
        if not gazetteers:
            raise IPGlobeError(
                "GeoNames is not installed. Run 'ipglobe sources update --source geonames' or use coordinates."
            )
        return place_candidates(gazetteers[0][1], query, country, prefix=True)

    def resolve_place(self, query, country=None, place_id=None):
        gazetteers = self.manager.snapshots(kind=("places",))
        if not gazetteers:
            raise IPGlobeError(
                "GeoNames is not installed. Run 'ipglobe sources update --source geonames' or use coordinates."
            )
        return resolve_place(gazetteers[0][1], query, country, place_id)

    def near(
        self,
        latitude,
        longitude,
        radius,
        family="both",
        limit=100,
        asn=None,
        sources=None,
        place=None,
        include_map=False,
        asn_sources=None,
        bounds=None,
    ):
        bounds = bounds_value(bounds)
        if sources is not None:
            if not sources:
                raise IPGlobeError("Select at least one geographic source.")
            for sid in sources:
                source = self.manager.source(sid)
                if source.kind != "geographic":
                    raise IPGlobeError(
                        f"{sid} has no geographic coordinates and cannot drive a radius search."
                    )
                if not self.manager.enabled(source):
                    raise IPGlobeError(f"Source {sid} is disabled or requires credentials.")
        snapshots = self.manager.snapshots(kind=("geographic",), selected=sources)
        if not snapshots:
            raise IPGlobeError(
                "No geographic data is ready. Run 'ipglobe sources update' and inspect 'ipglobe sources status'."
            )
        if sources and set(sources) - {s.id for s, _, _ in snapshots}:
            raise IPGlobeError(
                "A requested geographic source is unavailable; inspect 'ipglobe sources status'."
            )
        if asn_sources is not None and asn is None:
            raise IPGlobeError("--asn-source requires an ASN filter.")
        selection = None
        if asn is not None:
            if not 1 <= asn <= 4294967295:
                raise IPGlobeError("ASN must be between 1 and 4294967295.")
            if asn_sources is not None:
                if not asn_sources:
                    raise IPGlobeError("Select at least one ASN dataset.")
                for sid in asn_sources:
                    source = self.manager.source(sid)
                    if source.kind != "network" or not self.manager.enabled(source):
                        raise IPGlobeError(f"{sid} is not an enabled ASN dataset.")
            network_snapshots = self.manager.snapshots(kind=("network",), selected=asn_sources)
            if not network_snapshots:
                raise IPGlobeError(
                    "No ASN datasets are ready. Run 'ipglobe sources update' to enable range-based ASN filtering."
                )
            if asn_sources and set(asn_sources) - {source.id for source, _, _ in network_snapshots}:
                raise IPGlobeError(
                    "A requested ASN dataset is unavailable; inspect 'ipglobe sources status'."
                )
            selection = select_asn(network_snapshots, asn)
        collector = LocationCollector() if include_map else None
        result = search(
            snapshots,
            latitude,
            longitude,
            radius,
            family,
            limit,
            asn,
            location_collector=collector,
            asn_selection=selection,
            bounds=bounds,
        )
        result["query"]["asn_sources"] = (
            [source["source"] for source in selection.sources] if selection else None
        )
        result["asn_filter"] = (
            {
                "policy": "any selected ASN dataset",
                "sources": [dict(source) for source in selection.sources],
                "inclusive_boundaries": True,
                "native_asn_used_for_filter": False,
            }
            if selection
            else None
        )
        enrich(result, self.manager.snapshots(kind=("network", "country")))
        result["place"] = place
        result["sources"] = [
            {
                "id": s.id,
                "version": state["version"],
                "snapshot": state["fingerprint"],
                "checked_at": state["checked_at"],
                "license": s.license,
                "attribution": s.attribution,
                "upstream": s.upstream,
            }
            for s, _, state in snapshots
        ]
        result["unavailable_sources"] = [
            {"id": row["id"], "reason": row["last_error"] or row["status"]}
            for row in self.manager.status()
            if row["enabled"] and (row["status"] != "ready" or row["last_error"])
        ]
        if collector:
            result["map"] = collector.geojson()
            result["map"]["scope"] = result["scope"]
        return result
