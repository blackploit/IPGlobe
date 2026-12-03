"""Inclusive geographic viewport bounds, including antimeridian crossings."""

import math
from dataclasses import dataclass

from .models import IPGlobeError


@dataclass(frozen=True)
class Bounds:
    west: float
    south: float
    east: float
    north: float

    def __post_init__(self):
        if not all(math.isfinite(value) for value in (self.west, self.south, self.east, self.north)):
            raise IPGlobeError("Viewport bounds must be finite numbers.")
        if not -180 <= self.west <= 180 or not -180 <= self.east <= 180:
            raise IPGlobeError("Viewport west/east must be between -180 and 180.")
        if not -90 <= self.south <= self.north <= 90:
            raise IPGlobeError("Viewport bounds must satisfy -90 <= south <= north <= 90.")

    def boxes(self):
        longitude = (
            [(self.west, self.east)] if self.west <= self.east else [(self.west, 180), (-180, self.east)]
        )
        # Both representations of the dateline are the same visible meridian.
        if any(low == -180 for low, _ in longitude) and not any(high == 180 for _, high in longitude):
            longitude.append((180, 180))
        if any(high == 180 for _, high in longitude) and not any(low == -180 for low, _ in longitude):
            longitude.append((-180, -180))
        return [(low, high, self.south, self.north) for low, high in longitude]

    def contains(self, longitude, latitude):
        return any(
            west <= longitude <= east and south <= latitude <= north
            for west, east, south, north in self.boxes()
        )

    def as_dict(self):
        return {key: getattr(self, key) for key in ("west", "south", "east", "north")}


def bounds_value(value):
    if value is None or isinstance(value, Bounds):
        return value
    if len(value) != 4:
        raise IPGlobeError("Supply four viewport bounds: west,south,east,north.")
    return Bounds(*value)


def intersect_boxes(boxes, viewport):
    if viewport is None:
        return boxes
    result = set()
    for west, east, south, north in boxes:
        for left, right, bottom, top in viewport.boxes():
            low_lon, high_lon = max(west, left), min(east, right)
            low_lat, high_lat = max(south, bottom), min(north, top)
            if low_lon <= high_lon and low_lat <= high_lat:
                result.add((low_lon, high_lon, low_lat, high_lat))
    return sorted(result)
