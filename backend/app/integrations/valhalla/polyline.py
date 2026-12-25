from __future__ import annotations

import math


def decode_polyline6(encoded: str, precision: int = 6) -> list[tuple[float, float]]:
    """Decode a Valhalla polyline6 string into a list of (latitude, longitude) tuples."""
    if not encoded:
        return []
    inv = 1.0 / (10**precision)
    coords: list[tuple[float, float]] = []
    index = 0
    lat = 0
    lon = 0
    length = len(encoded)

    while index < length:
        shift = 0
        result = 0
        while True:
            byte = ord(encoded[index]) - 63
            index += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
        dlat = ~(result >> 1) if (result & 1) else (result >> 1)
        lat += dlat

        shift = 0
        result = 0
        while True:
            byte = ord(encoded[index]) - 63
            index += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
        dlon = ~(result >> 1) if (result & 1) else (result >> 1)
        lon += dlon

        coords.append((lat * inv, lon * inv))

    return coords


def encode_polyline6(coords: list[tuple[float, float]], precision: int = 6) -> str:
    """Encode (lat, lon) coordinates as a Valhalla polyline6 string."""
    factor = 10**precision
    output: list[str] = []
    prev_lat = 0
    prev_lon = 0

    def _encode_value(val: int) -> None:
        v = ~(val << 1) if val < 0 else (val << 1)
        while v >= 0x20:
            output.append(chr((0x20 | (v & 0x1F)) + 63))
            v >>= 5
        output.append(chr(v + 63))

    for lat, lon in coords:
        ilat = round(lat * factor)
        ilon = round(lon * factor)
        _encode_value(ilat - prev_lat)
        _encode_value(ilon - prev_lon)
        prev_lat = ilat
        prev_lon = ilon

    return "".join(output)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two coordinates in kilometers."""
    r = 6371.0088
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def min_distance_to_polyline_m(
    lat: float,
    lon: float,
    coords: list[tuple[float, float]],
) -> float:
    """Compute approximate minimum distance in meters from a point to a polyline."""
    if not coords:
        return float("inf")
    if len(coords) == 1:
        return haversine_km(lat, lon, coords[0][0], coords[0][1]) * 1000.0

    # Local equirectangular projection (accurate for city/corridor scales like Pune)
    cos_lat = math.cos(math.radians(lat))
    m_per_deg_lat = 111_132.92
    m_per_deg_lon = 111_412.84 * cos_lat

    def _to_xy(p_lat: float, p_lon: float) -> tuple[float, float]:
        return ((p_lon - lon) * m_per_deg_lon, (p_lat - lat) * m_per_deg_lat)

    min_dist = float("inf")
    for i in range(len(coords) - 1):
        ax, ay = _to_xy(coords[i][0], coords[i][1])
        bx, by = _to_xy(coords[i + 1][0], coords[i + 1][1])
        dx, dy = bx - ax, by - ay
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq <= 1e-9:
            dist = math.hypot(ax, ay)
        else:
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / seg_len_sq))
            px = ax + t * dx
            py = ay + t * dy
            dist = math.hypot(px, py)
        if dist < min_dist:
            min_dist = dist
    return min_dist
