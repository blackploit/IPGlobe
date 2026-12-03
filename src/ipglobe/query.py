"""Great-circle searches on reported locations, with antimeridian support."""

import heapq
import ipaddress
import math
import socket
from contextlib import closing

from .models import IPGlobeError
from .storage import normalize, readonly

EARTH_KM = 6371.0088


def distance_km(lat1, lon1, lat2, lon2):
    lat1, lat2 = math.radians(lat1), math.radians(lat2)
    delta_lat = lat2 - lat1
    delta_lon = math.radians(lon2 - lon1)
    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def bounding_boxes(latitude, longitude, radius):
    angular = radius / EARTH_KM
    delta = math.degrees(angular)
    low_lat, high_lat = max(-90.0, latitude - delta), min(90.0, latitude + delta)
    if low_lat <= -90 or high_lat >= 90 or angular >= math.pi:
        return [(-180.0, 180.0, low_lat, high_lat)]
    delta_lon = math.degrees(math.asin(min(1.0, math.sin(angular) / math.cos(math.radians(latitude)))))
    low_lon, high_lon = longitude - delta_lon, longitude + delta_lon
    if low_lon < -180:
        return [(low_lon + 360, 180.0, low_lat, high_lat), (-180.0, high_lon, low_lat, high_lat)]
    if high_lon > 180:
        return [(low_lon, 180.0, low_lat, high_lat), (-180.0, high_lon - 360, low_lat, high_lat)]
    return [(low_lon, high_lon, low_lat, high_lat)]


def place_candidates(path, query, country=None, place_id=None, prefix=False):
    with closing(readonly(path)) as connection:
        connection.create_function("normalize", 1, normalize, deterministic=True)
        if place_id:
            rows = connection.execute("SELECT * FROM places WHERE id=?", (place_id,)).fetchall()
        else:
            if "," in query:
                query, country_part = query.rsplit(",", 1)
                country = country or country_part.strip()
            params = [normalize(query)]
            sql = "SELECT DISTINCT p.* FROM place_names n JOIN places p ON p.id=n.place_id WHERE n.name=?"
            if country:
                row = connection.execute(
                    "SELECT code FROM countries WHERE code=? OR normalized=?",
                    (country.upper(), normalize(country)),
                ).fetchone()
                if not row:
                    raise IPGlobeError(f"Unknown country: {country}. Use its two-letter ISO code.")
                sql += " AND p.country=?"
                params.append(row["code"])
            sql += (
                " ORDER BY CASE WHEN normalize(p.name)=? THEN 0 ELSE 1 END, p.population DESC, p.id LIMIT 11"
            )
            params.append(normalize(query))
            rows = connection.execute(sql, params).fetchall()
            canonical = [row for row in rows if normalize(row["name"]) == normalize(query)]
            if canonical:
                rows = canonical
            if not rows and prefix and len(normalize(query)) >= 2:
                normalized = normalize(query)
                sql = "SELECT DISTINCT p.* FROM place_names n JOIN places p ON p.id=n.place_id WHERE n.name>=? AND n.name<?"
                params = [normalized, normalized + "\U0010ffff"]
                if country:
                    sql += " AND p.country=?"
                    params.append(row["code"])
                sql += " ORDER BY p.population DESC, p.id LIMIT 10"
                rows = connection.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def resolve_place(path, query, country=None, place_id=None):
    rows = place_candidates(path, query, country, place_id)
    if not rows:
        raise IPGlobeError(f"Place not found: {query}. Use coordinates or a GeoNames place ID.")
    if len(rows) > 1:
        choices = "; ".join(
            f"{r['name']}, {r['country']} (ID {r['id']}, {r['latitude']}, {r['longitude']})"
            for r in rows[:10]
        )
        raise IPGlobeError(f"Ambiguous place. Add a country or use --place-id: {choices}")
    return rows[0]


def search(
    snapshots, latitude, longitude, radius, family="both", limit=100, asn=None, location_collector=None
):
    if not all(math.isfinite(n) for n in (latitude, longitude, radius)):
        raise IPGlobeError("Coordinates and radius must be finite numbers.")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise IPGlobeError("Latitude must be -90..90 and longitude -180..180.")
    if not 0 < radius <= math.pi * EARTH_KM:
        raise IPGlobeError("Radius must be positive and no greater than half Earth's circumference.")
    if not 1 <= limit <= 100_000:
        raise IPGlobeError("Limit must be between 1 and 100000.")
    results, total = [], 0
    boxes = bounding_boxes(latitude, longitude, radius)
    for source, path, state in snapshots:
        with closing(readonly(path)) as connection:
            locations = {}
            for min_lon, max_lon, min_lat, max_lat in boxes:
                # R*Tree uses outward-rounded float32 bounds. Overlap queries
                # retain boundary candidates; float64 great-circle filtering follows.
                for loc in connection.execute(
                    """
                    SELECT l.* FROM spatial s JOIN locations l ON l.id=s.id
                    WHERE s.min_lon<=? AND s.max_lon>=? AND s.min_lat<=? AND s.max_lat>=?
                """,
                    (max_lon, min_lon, max_lat, min_lat),
                ):
                    distance = distance_km(latitude, longitude, loc["latitude"], loc["longitude"])
                    if distance <= radius + 1e-9:
                        locations[loc["id"]] = (distance, dict(loc))
            taken = 0
            for loc_id, (distance, loc) in sorted(locations.items(), key=lambda p: (p[1][0], p[0])):
                condition, params = "location_id=?", [loc_id]
                if family != "both":
                    condition += " AND family=?"
                    params.append(4 if family == "ipv4" else 6)
                if asn is not None:
                    condition += " AND asn=?"
                    params.append(asn)
                observations = connection.execute(
                    f"SELECT count(*) FROM ranges INDEXED BY ranges_location WHERE {condition}", params
                ).fetchone()[0]
                total += observations
                if location_collector is not None and observations:
                    location_collector.add(source.id, loc, distance, observations)
                if not observations or taken >= limit:
                    continue
                for row in connection.execute(
                    f"SELECT * FROM ranges INDEXED BY ranges_location WHERE {condition} ORDER BY family,start,end LIMIT ?",
                    [*params, limit - taken],
                ):
                    af = socket.AF_INET if row["family"] == 4 else socket.AF_INET6
                    results.append(
                        {
                            "source": source.id,
                            "source_version": state["version"],
                            "snapshot": state["fingerprint"],
                            "family": row["family"],
                            "start_ip": socket.inet_ntop(af, row["start"]),
                            "end_ip": socket.inet_ntop(af, row["end"]),
                            "country": row["country"],
                            "region": loc["region"],
                            "city": loc["city"],
                            "latitude": loc["latitude"],
                            "longitude": loc["longitude"],
                            "distance_km": round(distance, 6),
                            "accuracy_radius_km": None,
                            "provider_accuracy": loc["accuracy"],
                            "asn": row["asn"],
                            "organization": row["organization"],
                            "license": source.license,
                            "attribution": source.attribution,
                        }
                    )
                    taken += 1
    selected = heapq.nsmallest(
        limit,
        results,
        key=lambda r: (r["distance_km"], r["source"], r["family"], int(ipaddress.ip_address(r["start_ip"]))),
    )
    return {
        "query": {
            "latitude": latitude,
            "longitude": longitude,
            "radius_km": radius,
            "family": family,
            "asn": asn,
        },
        "total_observations": total,
        "returned": len(selected),
        "truncated": total > len(selected),
        "meaning": "Distance to the source's reported city coordinates; not verified device locations or live hosts. Observations may overlap and share upstream data.",
        "results": selected,
    }


def enrich(result, snapshots):
    """Attach provider observations for the first address, never the whole range."""
    for source, path, state in snapshots:
        with closing(readonly(path)) as connection:
            cache = {}
            for observation in result["results"]:
                address = observation["start_ip"]
                if address not in cache:
                    packed = socket.inet_pton(
                        socket.AF_INET if observation["family"] == 4 else socket.AF_INET6, address
                    )
                    row = connection.execute(
                        "SELECT * FROM ranges WHERE family=? AND start<=? ORDER BY start DESC LIMIT 1",
                        (observation["family"], packed),
                    ).fetchone()
                    context = None
                    if row and row["end"] >= packed:
                        af = socket.AF_INET if observation["family"] == 4 else socket.AF_INET6
                        context = {
                            "source": source.id,
                            "version": state["version"],
                            "snapshot": state["fingerprint"],
                            "lookup_ip": address,
                            "scope": "First address of the geographic interval only",
                            "license": source.license,
                            "attribution": source.attribution,
                            "asn": row["asn"],
                            "organization": row["organization"],
                            "country": row["country"],
                            "start_ip": socket.inet_ntop(af, row["start"]),
                            "end_ip": socket.inet_ntop(af, row["end"]),
                        }
                    cache[address] = context
                if cache[address]:
                    observation.setdefault("start_ip_context", []).append(cache[address])
