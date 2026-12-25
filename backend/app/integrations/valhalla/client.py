from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError
from app.integrations.http_client import request_with_retry
from app.integrations.valhalla.polyline import decode_polyline6

logger = logging.getLogger(__name__)


@dataclass
class ValhallaManeuver:
    instruction: str
    distance_km: float
    duration_s: float
    begin_shape_index: int
    end_shape_index: int
    maneuver_type: int | None = None
    street_names: list[str] = field(default_factory=list)


@dataclass
class ValhallaRoute:
    route_index: int
    distance_km: float
    duration_s: float
    encoded_polyline: str
    coordinates: list[tuple[float, float]]
    maneuvers: list[ValhallaManeuver]
    summary: dict[str, Any] = field(default_factory=dict)


def costing_for_vehicle_category(category: str) -> str:
    """Map SkipTraffic vehicle category to Valhalla costing model."""
    if category in ("petrol_two_wheeler", "electric_two_wheeler"):
        return "motorcycle"
    return "auto"


class ValhallaClient:
    """Async adapter for self-hosted Valhalla routing engine."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.valhalla_url.rstrip("/")
        self._external_client = http_client

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            if self._external_client is not None:
                resp = await request_with_retry(
                    self._external_client,
                    "POST",
                    url,
                    json=payload,
                    max_retries=self.settings.http_max_retries,
                    backoff_seconds=self.settings.http_retry_backoff_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self.settings.valhalla_timeout_seconds) as client:
                    resp = await request_with_retry(
                        client,
                        "POST",
                        url,
                        json=payload,
                        max_retries=self.settings.http_max_retries,
                        backoff_seconds=self.settings.http_retry_backoff_seconds,
                    )
        except httpx.HTTPError as exc:
            raise ExternalServiceError("valhalla", f"Failed to reach {url}: {exc}") from exc

        if resp.status_code >= 400:
            detail = resp.text[:300]
            raise ExternalServiceError(
                "valhalla",
                f"HTTP {resp.status_code} from {path}: {detail}",
                status_code=502 if resp.status_code >= 500 else 400,
            )
        return resp.json()

    async def health_check(self) -> dict[str, Any]:
        url = f"{self.base_url}/status"
        try:
            if self._external_client is not None:
                resp = await self._external_client.get(url)
            else:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "status": "healthy",
                    "url": self.base_url,
                    "version": data.get("version"),
                    "tileset_last_modified": data.get("tileset_last_modified"),
                }
            return {
                "status": "unavailable",
                "url": self.base_url,
                "detail": f"HTTP {resp.status_code}",
            }
        except Exception as exc:
            return {
                "status": "unavailable",
                "url": self.base_url,
                "detail": str(exc),
            }

    async def route(
        self,
        locations: list[tuple[float, float]],
        *,
        costing: str = "auto",
        alternates: int = 2,
        shortest: bool = False,
        language: str = "en-US",
    ) -> list[ValhallaRoute]:
        """Request route (and alternatives) from Valhalla /route endpoint."""
        if len(locations) < 2:
            raise ValueError("Valhalla route requires at least 2 locations")

        payload: dict[str, Any] = {
            "locations": [
                {"lat": lat, "lon": lon, "type": "break"}
                for lat, lon in locations
            ],
            "costing": costing,
            "units": "kilometers",
            "directions_options": {"units": "kilometers", "language": language},
        }
        if alternates > 0 and len(locations) == 2:
            payload["alternates"] = alternates
        if shortest:
            payload["costing_options"] = {costing: {"shortest": True}}

        raw = await self._post("/route", payload)
        routes: list[ValhallaRoute] = []

        if "trip" in raw:
            routes.append(self._parse_trip(raw["trip"], route_index=0))

        for idx, alt in enumerate(raw.get("alternates", []), start=1):
            trip = alt.get("trip")
            if trip:
                routes.append(self._parse_trip(trip, route_index=idx))

        if not routes:
            raise ExternalServiceError("valhalla", "Valhalla response contained no trip routes")
        return routes

    async def trace_route(
        self,
        shape: list[tuple[float, float]],
        *,
        costing: str = "auto",
    ) -> ValhallaRoute:
        """Map-match GPS trace points using Valhalla /trace_route."""
        payload = {
            "shape": [{"lat": lat, "lon": lon} for lat, lon in shape],
            "costing": costing,
            "shape_match": "map_snap",
            "units": "kilometers",
        }
        raw = await self._post("/trace_route", payload)
        if "trip" not in raw:
            raise ExternalServiceError("valhalla", "Valhalla trace_route returned no trip")
        return self._parse_trip(raw["trip"], route_index=0)

    def _parse_trip(self, trip: dict[str, Any], *, route_index: int) -> ValhallaRoute:
        summary = trip.get("summary", {})
        legs = trip.get("legs", [])
        if not legs:
            raise ExternalServiceError("valhalla", "Valhalla trip contained no legs")

        all_coords: list[tuple[float, float]] = []
        maneuvers: list[ValhallaManeuver] = []
        combined_polyline = ""

        # Valhalla returns one polyline per leg; for single-leg keep it verbatim
        shape_offset = 0
        for leg_idx, leg in enumerate(legs):
            shape = leg.get("shape", "")
            if leg_idx == 0:
                combined_polyline = shape
            decoded = decode_polyline6(shape)
            if leg_idx > 0 and decoded and all_coords and decoded[0] == all_coords[-1]:
                decoded = decoded[1:]
                adj_offset = shape_offset - 1
            else:
                adj_offset = shape_offset
            all_coords.extend(decoded)

            for m in leg.get("maneuvers", []):
                maneuvers.append(
                    ValhallaManeuver(
                        instruction=m.get("instruction", "Continue"),
                        distance_km=float(m.get("length", 0.0)),
                        duration_s=float(m.get("time", 0.0)),
                        begin_shape_index=int(m.get("begin_shape_index", 0)) + adj_offset,
                        end_shape_index=int(m.get("end_shape_index", 0)) + adj_offset,
                        maneuver_type=m.get("type"),
                        street_names=list(m.get("street_names", [])),
                    )
                )
            shape_offset = len(all_coords)

        if len(legs) > 1 and all_coords:
            from app.integrations.valhalla.polyline import encode_polyline6
            combined_polyline = encode_polyline6(all_coords)

        return ValhallaRoute(
            route_index=route_index,
            distance_km=float(summary.get("length", 0.0)),
            duration_s=float(summary.get("time", 0.0)),
            encoded_polyline=combined_polyline,
            coordinates=all_coords,
            maneuvers=maneuvers,
            summary=summary,
        )
