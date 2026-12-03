"""Shared application operations for the command line and local map API."""

from .mapdata import LocationCollector
from .models import IPGlobeError
from .query import enrich, place_candidates, resolve_place, search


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
    ):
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
        collector = LocationCollector() if include_map else None
        result = search(
            snapshots, latitude, longitude, radius, family, limit, asn, location_collector=collector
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
        return result
