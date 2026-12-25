from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError
from app.integrations.http_client import request_with_retry


@dataclass
class GeocodedPlace:
    name: str
    display_name: str
    latitude: float
    longitude: float
    city: str | None = None
    state: str | None = None
    country: str | None = None
    osm_id: str | None = None


class PhotonClient:
    """Async geocoding adapter for Photon (OpenStreetMap geocoder)."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.photon_url.rstrip("/")
        self._external_client = http_client

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {"User-Agent": self.settings.overpass_user_agent}
        try:
            if self._external_client is not None:
                resp = await request_with_retry(
                    self._external_client,
                    "GET",
                    url,
                    params=params,
                    headers=headers,
                    max_retries=self.settings.http_max_retries,
                    backoff_seconds=self.settings.http_retry_backoff_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self.settings.photon_timeout_seconds) as client:
                    resp = await request_with_retry(
                        client,
                        "GET",
                        url,
                        params=params,
                        headers=headers,
                        max_retries=self.settings.http_max_retries,
                        backoff_seconds=self.settings.http_retry_backoff_seconds,
                    )
        except httpx.HTTPError as exc:
            raise ExternalServiceError("photon", f"Request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise ExternalServiceError("photon", f"HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
        bias_lat: float | None = None,
        bias_lon: float | None = None,
    ) -> list[GeocodedPlace]:
        bbox = (
            f"{self.settings.default_bbox_min_lon},{self.settings.default_bbox_min_lat},"
            f"{self.settings.default_bbox_max_lon},{self.settings.default_bbox_max_lat}"
        )
        params: dict[str, Any] = {
            "q": query,
            "limit": max(1, min(limit, 20)),
            "bbox": bbox,
        }
        if bias_lat is not None and bias_lon is not None:
            params["lat"] = bias_lat
            params["lon"] = bias_lon

        raw = await self._get("/api", params)
        results: list[GeocodedPlace] = []
        for feature in raw.get("features", []):
            geom = feature.get("geometry", {})
            coords = geom.get("coordinates", [])
            if len(coords) < 2:
                continue
            props = feature.get("properties", {})
            name = props.get("name") or props.get("street") or query
            parts = [
                props.get("name"),
                props.get("street"),
                props.get("district"),
                props.get("city"),
                props.get("state"),
            ]
            display_name = ", ".join(p for p in parts if p)
            results.append(
                GeocodedPlace(
                    name=name,
                    display_name=display_name or name,
                    latitude=float(coords[1]),
                    longitude=float(coords[0]),
                    city=props.get("city"),
                    state=props.get("state"),
                    country=props.get("country"),
                    osm_id=str(props["osm_id"]) if props.get("osm_id") is not None else None,
                )
            )
        return results

    async def reverse(self, lat: float, lon: float) -> GeocodedPlace | None:
        raw = await self._get("/reverse", {"lat": lat, "lon": lon})
        features = raw.get("features", [])
        if not features:
            return None
        feature = features[0]
        props = feature.get("properties", {})
        parts = [props.get("name"), props.get("street"), props.get("district"), props.get("city")]
        display = ", ".join(p for p in parts if p) or f"{lat:.5f}, {lon:.5f}"
        return GeocodedPlace(
            name=props.get("name") or display,
            display_name=display,
            latitude=lat,
            longitude=lon,
            city=props.get("city"),
            state=props.get("state"),
            country=props.get("country"),
            osm_id=str(props["osm_id"]) if props.get("osm_id") is not None else None,
        )

    async def health_check(self) -> dict[str, Any]:
        try:
            await self.search("Shivajinagar Pune", limit=1)
            return {"status": "healthy", "url": self.base_url}
        except Exception as exc:
            return {"status": "unavailable", "url": self.base_url, "detail": str(exc)}
