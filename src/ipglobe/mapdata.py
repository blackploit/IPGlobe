"""Bounded, weighted map features representing every matching observation."""

import math


class LocationCollector:
    def __init__(self, max_features=15000):
        if max_features < 3:
            raise ValueError("At least three map features must be allowed.")
        self.max_features = max_features
        self.cell = 0.0
        self.points = {}
        self.total_locations = 0
        self.total_geographic_observations = 0
        self.source_counts = {}

    def _key(self, source, longitude, latitude, identifier=None):
        if not self.cell:
            return f"{source}:{identifier}"
        return f"{source}:grid:{self.cell}:{math.floor(((longitude + 180) % 360) / self.cell)}:{math.floor((latitude + 90) / self.cell)}"

    def _merge(self, key, point):
        previous = self.points.get(key)
        if previous is None:
            self.points[key] = dict(point)
            self.points[key]["id"] = key
            self.points[key].setdefault(
                "_x", math.cos(math.radians(point["longitude"])) * point["observations"]
            )
            self.points[key].setdefault(
                "_y", math.sin(math.radians(point["longitude"])) * point["observations"]
            )
            return
        old_weight, weight = previous["observations"], point["observations"]
        total = old_weight + weight
        previous["latitude"] = (previous["latitude"] * old_weight + point["latitude"] * weight) / total
        previous["_x"] += point.get("_x", math.cos(math.radians(point["longitude"])) * weight)
        previous["_y"] += point.get("_y", math.sin(math.radians(point["longitude"])) * weight)
        previous["longitude"] = math.degrees(math.atan2(previous["_y"], previous["_x"]))
        previous["observations"] = total
        previous["geographic_observations"] += point["geographic_observations"]
        previous["locations"] += point["locations"]
        for field in ("city", "region", "country"):
            if previous[field] != point[field]:
                previous[field] = "Multiple locations" if field == "city" else ""
        previous["distance_km"] = min(previous["distance_km"], point["distance_km"])

    def add(self, source, location, distance, observations, geographic_observations=None):
        if geographic_observations is None:
            geographic_observations = observations
        self.total_geographic_observations += geographic_observations
        self.total_locations += 1
        self.source_counts[source] = self.source_counts.get(source, 0) + observations
        point = {
            "source": source,
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "city": location["city"],
            "region": location["region"],
            "country": location["country"],
            "distance_km": round(distance, 6),
            "observations": observations,
            "geographic_observations": geographic_observations,
            "locations": 1,
        }
        key = self._key(source, point["longitude"], point["latitude"], location["id"])
        self._merge(key, point)
        while len(self.points) > self.max_features:
            self.cell = self.cell * 2 if self.cell else 0.025
            old, self.points = self.points, {}
            for item in old.values():
                self._merge(self._key(item["source"], item["longitude"], item["latitude"]), item)

    def geojson(self):
        features = []
        for key, point in self.points.items():
            properties = {
                k: v for k, v in point.items() if k not in ("latitude", "longitude", "id", "_x", "_y")
            }
            properties["aggregated"] = point["locations"] > 1
            features.append(
                {
                    "type": "Feature",
                    "id": key,
                    "geometry": {"type": "Point", "coordinates": [point["longitude"], point["latitude"]]},
                    "properties": properties,
                }
            )
        return {
            "type": "FeatureCollection",
            "features": features,
            "total_locations": self.total_locations,
            "total_geographic_observations": self.total_geographic_observations,
            "display_features": len(features),
            "grid_degrees": self.cell,
            "source_counts": self.source_counts,
            "complete": True,
            "meaning": "Weighted clusters count range observations, or matched segments when ASN filtering. Original observations are counted separately in total_geographic_observations. Counts are not devices. Grid centers are visual aggregates when grid_degrees is nonzero.",
        }
