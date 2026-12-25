from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError
from app.integrations.http_client import request_with_retry

logger = logging.getLogger(__name__)

# Mapping of OSM socket tags to normalized SkipTraffic connector names
OSM_CONNECTOR_MAP: dict[str, tuple[str, str]] = {
    "socket:type2": ("Type2", "AC"),
    "socket:type2_combo": ("CCS2", "DC"),
    "socket:ccs2": ("CCS2", "DC"),
    "socket:ccs": ("CCS2", "DC"),
    "socket:chademo": ("CHAdeMO", "DC"),
    "socket:gb_dc": ("GB/T DC", "DC"),
    "socket:gb_ac": ("GB/T AC", "AC"),
    "socket:schuko": ("Schuko", "AC"),
    "socket:type_e": ("Type E", "AC"),
    "socket:ind_domestic": ("Indian 15A", "AC"),
    "socket:bharat_ac001": ("Bharat AC001", "AC"),
    "socket:bharat_dc001": ("Bharat DC001", "DC"),
}

OSM_FUEL_MAP: dict[str, str] = {
    "fuel:octane_91": "petrol",
    "fuel:octane_95": "petrol_95",
    "fuel:petrol": "petrol",
    "fuel:e10": "petrol_e10",
    "fuel:e20": "petrol_e20",
    "fuel:diesel": "diesel",
    "fuel:cng": "cng",
    "fuel:lpg": "lpg",
}


@dataclass
class DiscoveredConnector:
    connector_type: str
    power_kw: float | None = None
    quantity: int = 1
    current_type: str | None = None


@dataclass
class DiscoveredStation:
    external_id: str
    name: str
    station_type: str  # petrol | ev | mixed
    latitude: float
    longitude: float
    source: str = "osm_overpass"
    brand: str | None = None
    operator: str | None = None
    address: str | None = None
    opening_hours: str | None = None
    verification_status: str = "mapped"
    availability_status: str = "unknown"
    connectors: list[DiscoveredConnector] = field(default_factory=list)
    fuel_types: list[str] = field(default_factory=list)
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    raw_tags: dict[str, Any] = field(default_factory=dict)


def _parse_kw(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = value.lower().replace("kw", "").replace("w", "").strip()
    try:
        num = float(cleaned)
        if "w" in value.lower() and "kw" not in value.lower() and num > 200:
            return round(num / 1000.0, 2)
        return num
    except ValueError:
        return None


def _has_positive_socket_tag(tags: dict[str, Any]) -> bool:
    for tag_key in OSM_CONNECTOR_MAP:
        raw_val = tags.get(tag_key)
        if raw_val and str(raw_val).lower() not in ("no", "0", "false"):
            return True
    return False


def _infer_operator_connectors(tags: dict[str, Any]) -> list[DiscoveredConnector]:
    """Infer default EV connectors when OSM omits socket:* tags (clearly flagged)."""
    haystack = " ".join(
        str(tags.get(k, "")) for k in ("operator", "brand", "name")
    ).lower()
    if "ather" in haystack:
        return [
            DiscoveredConnector(connector_type="Type2", power_kw=3.3, quantity=1, current_type="AC"),
            DiscoveredConnector(connector_type="Indian 15A", power_kw=3.3, quantity=1, current_type="AC"),
        ]
    if any(op in haystack for op in ("tata power", "statiq", "jio-bp", "jiobp", "chargezone", "zeon")):
        return [
            DiscoveredConnector(connector_type="Type2", power_kw=7.4, quantity=1, current_type="AC"),
            DiscoveredConnector(connector_type="CCS2", power_kw=30.0, quantity=1, current_type="DC"),
        ]
    return []


def _parse_osm_element(element: dict[str, Any], fetched_at: datetime) -> DiscoveredStation | None:
    tags = element.get("tags") or {}
    # Skip explicitly private / inaccessible chargers for public routing
    access_tag = str(tags.get("access", "")).strip().lower()
    if access_tag in ("private", "no"):
        return None

    lat = element.get("lat")
    lon = element.get("lon")
    if lat is None or lon is None:
        center = element.get("center") or {}
        lat = center.get("lat")
        lon = center.get("lon")
    if lat is None or lon is None:
        return None

    amenity = tags.get("amenity", "")
    is_fuel = amenity == "fuel"
    has_electricity_fuel = str(tags.get("fuel:electricity", "")).strip().lower() == "yes"
    has_socket = _has_positive_socket_tag(tags)
    is_ev = amenity == "charging_station" or has_electricity_fuel or has_socket
    if not is_fuel and not is_ev:
        return None

    station_type = "mixed" if (is_fuel and is_ev) else ("ev" if is_ev else "petrol")
    name = tags.get("name") or tags.get("brand") or tags.get("operator") or (
        "EV Charging Station" if station_type == "ev" else "Petrol Pump"
    )
    address_parts = [
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:city"),
    ]
    address = ", ".join(p for p in address_parts if p) or None

    raw_tags = dict(tags)
    connectors: list[DiscoveredConnector] = []
    if is_ev:
        for tag_key, (conn_name, current_type) in OSM_CONNECTOR_MAP.items():
            raw_val = tags.get(tag_key)
            if raw_val and str(raw_val).lower() not in ("no", "0", "false"):
                qty = int(raw_val) if str(raw_val).isdigit() else 1
                power_kw = _parse_kw(tags.get(f"{tag_key}:output") or tags.get("charging:power"))
                connectors.append(
                    DiscoveredConnector(
                        connector_type=conn_name,
                        power_kw=power_kw,
                        quantity=max(1, qty),
                        current_type=current_type,
                    )
                )
        if not connectors:
            inferred = _infer_operator_connectors(tags)
            if inferred:
                connectors.extend(inferred)
                raw_tags["_connectors_inferred"] = True

    fuel_types: list[str] = []
    if is_fuel:
        for tag_key, fuel_name in OSM_FUEL_MAP.items():
            if tags.get(tag_key, "").lower() == "yes" and fuel_name not in fuel_types:
                fuel_types.append(fuel_name)
        if not fuel_types:
            # OSM fuel nodes without explicit fuel:* tags are marked petrol (unverified fuel list)
            fuel_types.append("petrol")

    elem_type = element.get("type", "node")
    elem_id = element.get("id", "")

    return DiscoveredStation(
        external_id=f"osm:{elem_type}:{elem_id}",
        name=name,
        station_type=station_type,
        latitude=float(lat),
        longitude=float(lon),
        brand=tags.get("brand"),
        operator=tags.get("operator"),
        address=address,
        opening_hours=tags.get("opening_hours"),
        # Important: OSM stations are ONLY 'mapped' with 'unknown' live availability
        verification_status="mapped",
        availability_status="unknown",
        connectors=connectors,
        fuel_types=fuel_types,
        fetched_at=fetched_at,
        raw_tags=raw_tags,
    )


class OverpassClient:
    """Async adapter for OpenStreetMap Overpass API station discovery."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.url = self.settings.overpass_url
        self._external_client = http_client

    def _build_query(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
        station_type: str = "all",
    ) -> str:
        bbox = f"{min_lat},{min_lon},{max_lat},{max_lon}"
        filters: list[str] = []
        if station_type in ("all", "petrol"):
            filters.append(f'nwr["amenity"="fuel"]({bbox});')
        if station_type in ("all", "ev"):
            filters.extend(
                [
                    f'nwr["amenity"="charging_station"]({bbox});',
                    f'nwr["fuel:electricity"="yes"]({bbox});',
                    f'nwr["socket:type2"]({bbox});',
                    f'nwr["socket:ccs2"]({bbox});',
                    f'nwr["socket:type2_combo"]({bbox});',
                    f'nwr["socket:chademo"]({bbox});',
                ]
            )
        body = "\n  ".join(filters)
        return f"[out:json][timeout:25];\n(\n  {body}\n);\nout center tags;"

    async def discover_stations(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
        *,
        station_type: str = "all",
    ) -> list[DiscoveredStation]:
        query = self._build_query(min_lat, min_lon, max_lat, max_lon, station_type=station_type)
        headers = {"User-Agent": self.settings.overpass_user_agent}
        try:
            if self._external_client is not None:
                resp = await request_with_retry(
                    self._external_client,
                    "POST",
                    self.url,
                    data={"data": query},
                    headers=headers,
                    max_retries=self.settings.http_max_retries,
                    backoff_seconds=self.settings.http_retry_backoff_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self.settings.overpass_timeout_seconds) as client:
                    resp = await request_with_retry(
                        client,
                        "POST",
                        self.url,
                        data={"data": query},
                        headers=headers,
                        max_retries=self.settings.http_max_retries,
                        backoff_seconds=self.settings.http_retry_backoff_seconds,
                    )
        except httpx.HTTPError as exc:
            raise ExternalServiceError("overpass", f"Overpass request failed: {exc}") from exc

        if resp.status_code == 429:
            raise ExternalServiceError("overpass", "Overpass API rate limit exceeded", status_code=429)
        if resp.status_code >= 400:
            raise ExternalServiceError("overpass", f"HTTP {resp.status_code}: {resp.text[:250]}")

        data = resp.json()
        fetched_at = datetime.now(timezone.utc)
        stations: list[DiscoveredStation] = []
        for elem in data.get("elements", []):
            parsed = _parse_osm_element(elem, fetched_at)
            if parsed is not None:
                stations.append(parsed)
        return stations

    async def health_check(self) -> dict[str, Any]:
        status_url = self.url.replace("/interpreter", "/status")
        headers = {"User-Agent": self.settings.overpass_user_agent}
        try:
            if self._external_client is not None:
                resp = await self._external_client.get(status_url, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(status_url, headers=headers)
            return {
                "status": "healthy" if resp.status_code == 200 else "unavailable",
                "url": self.url,
                "http_status": resp.status_code,
            }
        except Exception as exc:
            return {"status": "unavailable", "url": self.url, "detail": str(exc)}
