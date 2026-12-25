from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError, ServiceNotConfiguredError
from app.integrations.http_client import request_with_retry
from app.integrations.overpass.client import DiscoveredConnector, DiscoveredStation

logger = logging.getLogger(__name__)


def _normalize_connector_name(raw_title: str) -> str:
    lower = raw_title.lower()
    if "ccs" in lower and ("type 2" in lower or "2" in lower or "combo" in lower):
        return "CCS2"
    if "type 2" in lower:
        return "Type2"
    if "chademo" in lower:
        return "CHAdeMO"
    if "gb/t" in lower or "gbt" in lower:
        return "GB/T DC" if "dc" in lower else "GB/T AC"
    if "bharat" in lower and "dc" in lower:
        return "Bharat DC001"
    if "bharat" in lower and "ac" in lower:
        return "Bharat AC001"
    if "15a" in lower or "domestic" in lower or "bs 546" in lower or "indian" in lower:
        return "Indian 15A"
    return raw_title.strip()[:60] or "Unknown"


def _normalize_current_type(current_obj: dict[str, Any] | None) -> str | None:
    if not current_obj:
        return None
    title = str(current_obj.get("Title", "")).upper()
    if "DC" in title:
        return "DC"
    if "AC" in title:
        return "AC"
    return None


def parse_ocm_poi(poi: dict[str, Any], fetched_at: datetime) -> DiscoveredStation | None:
    """Parse an Open Charge Map POI JSON object into a DiscoveredStation."""
    addr = poi.get("AddressInfo") or {}
    lat = addr.get("Latitude")
    lon = addr.get("Longitude")
    poi_id = poi.get("ID")
    if lat is None or lon is None or poi_id is None:
        return None

    name = addr.get("Title") or "EV Charging Station"
    address_parts = [
        addr.get("AddressLine1"),
        addr.get("AddressLine2"),
        addr.get("Town"),
        addr.get("StateOrProvince"),
    ]
    address = ", ".join(str(p).strip() for p in address_parts if p and str(p).strip()) or None

    operator_info = poi.get("OperatorInfo") or {}
    operator = operator_info.get("Title")

    connectors: list[DiscoveredConnector] = []
    for conn in poi.get("Connections") or []:
        conn_type_obj = conn.get("ConnectionType") or {}
        raw_title = str(conn_type_obj.get("Title") or "Unknown")
        power_kw = float(conn["PowerKW"]) if conn.get("PowerKW") is not None else None
        qty = int(conn.get("Quantity") or 1)
        connectors.append(
            DiscoveredConnector(
                connector_type=_normalize_connector_name(raw_title),
                power_kw=power_kw,
                quantity=max(1, qty),
                current_type=_normalize_current_type(conn.get("CurrentType")),
            )
        )

    return DiscoveredStation(
        external_id=f"ocm:{poi_id}",
        source="open_charge_map",
        name=str(name),
        station_type="ev",
        latitude=float(lat),
        longitude=float(lon),
        operator=str(operator) if operator else None,
        address=address,
        # Open Charge Map provides community/operator metadata, not guaranteed real-time slot state
        verification_status="mapped",
        availability_status="unknown",
        connectors=connectors,
        fuel_types=[],
        fetched_at=fetched_at,
        raw_tags={
            "ocm_id": poi_id,
            "usage_type": (poi.get("UsageType") or {}).get("Title"),
            "status_type": (poi.get("StatusType") or {}).get("Title"),
            "date_last_verified": poi.get("DateLastVerified"),
        },
    )


class OpenChargeMapClient:
    """Async adapter for Open Charge Map POI API (EV charging station discovery)."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.url = self.settings.open_charge_map_url
        self.api_key = self.settings.open_charge_map_api_key.strip()
        self._external_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def discover_ev_stations(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
        *,
        max_results: int = 250,
    ) -> list[DiscoveredStation]:
        if not self.is_configured:
            raise ServiceNotConfiguredError("open_charge_map", ["OPEN_CHARGE_MAP_API_KEY"])

        params = {
            "output": "json",
            "boundingbox": f"({min_lat},{min_lon}),({max_lat},{max_lon})",
            "maxresults": max(1, min(max_results, 500)),
            "compact": "false",
            "verbose": "false",
        }
        headers = {
            "X-API-Key": self.api_key,
            "User-Agent": self.settings.overpass_user_agent,
        }

        try:
            if self._external_client is not None:
                resp = await request_with_retry(
                    self._external_client,
                    "GET",
                    self.url,
                    params=params,
                    headers=headers,
                    max_retries=self.settings.http_max_retries,
                    backoff_seconds=self.settings.http_retry_backoff_seconds,
                )
            else:
                async with httpx.AsyncClient(
                    timeout=self.settings.open_charge_map_timeout_seconds
                ) as client:
                    resp = await request_with_retry(
                        client,
                        "GET",
                        self.url,
                        params=params,
                        headers=headers,
                        max_retries=self.settings.http_max_retries,
                        backoff_seconds=self.settings.http_retry_backoff_seconds,
                    )
        except httpx.HTTPError as exc:
            raise ExternalServiceError("open_charge_map", f"Request failed: {exc}") from exc

        if resp.status_code in (401, 403):
            raise ExternalServiceError(
                "open_charge_map", "Invalid or unauthorized OPEN_CHARGE_MAP_API_KEY", status_code=503
            )
        if resp.status_code == 429:
            raise ExternalServiceError("open_charge_map", "Rate limit exceeded", status_code=429)
        if resp.status_code >= 400:
            raise ExternalServiceError("open_charge_map", f"HTTP {resp.status_code}")

        raw_list = resp.json()
        if not isinstance(raw_list, list):
            raise ExternalServiceError("open_charge_map", "Unexpected non-list response")

        fetched_at = datetime.now(timezone.utc)
        stations: list[DiscoveredStation] = []
        for item in raw_list:
            if isinstance(item, dict):
                parsed = parse_ocm_poi(item, fetched_at)
                if parsed is not None:
                    stations.append(parsed)
        return stations
