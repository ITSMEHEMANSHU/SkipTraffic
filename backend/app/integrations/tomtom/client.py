from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError, ServiceNotConfiguredError
from app.integrations.http_client import request_with_retry

logger = logging.getLogger(__name__)


@dataclass
class TomTomFlowObservation:
    latitude: float
    longitude: float
    current_speed_kmh: float
    free_flow_speed_kmh: float
    congestion_ratio: float  # current_speed / free_flow_speed (clamped 0.05..1.2)
    confidence: float | None = None
    road_closure: bool = False
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    source: str = "tomtom"

    @property
    def corridor_key(self) -> str:
        # ~330m spatial bucket for corridor caching
        return f"tt:{round(self.latitude, 3)}:{round(self.longitude, 3)}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "current_speed_kmh": self.current_speed_kmh,
            "free_flow_speed_kmh": self.free_flow_speed_kmh,
            "congestion_ratio": self.congestion_ratio,
            "confidence": self.confidence,
            "road_closure": self.road_closure,
            "observed_at": self.observed_at.isoformat(),
            "source": self.source,
            "corridor_key": self.corridor_key,
        }


class TomTomTrafficClient:
    """Async adapter for TomTom Traffic Flow Segment Data API."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.tomtom_base_url.rstrip("/")
        self.api_key = self.settings.tomtom_api_key.strip()
        self._external_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def get_flow_segment(
        self,
        lat: float,
        lon: float,
        *,
        zoom: int = 12,
    ) -> TomTomFlowObservation:
        if not self.is_configured:
            raise ServiceNotConfiguredError("tomtom_traffic", ["TOMTOM_API_KEY"])

        url = f"{self.base_url}/traffic/services/4/flowSegmentData/absolute/{zoom}/json"
        params = {
            "point": f"{lat:.6f},{lon:.6f}",
            "unit": "KMPH",
            "key": self.api_key,
        }

        try:
            if self._external_client is not None:
                resp = await request_with_retry(
                    self._external_client,
                    "GET",
                    url,
                    params=params,
                    max_retries=self.settings.http_max_retries,
                    backoff_seconds=self.settings.http_retry_backoff_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self.settings.tomtom_timeout_seconds) as client:
                    resp = await request_with_retry(
                        client,
                        "GET",
                        url,
                        params=params,
                        max_retries=self.settings.http_max_retries,
                        backoff_seconds=self.settings.http_retry_backoff_seconds,
                    )
        except httpx.HTTPError as exc:
            raise ExternalServiceError("tomtom", f"Flow segment request failed: {exc}") from exc

        if resp.status_code in (401, 403):
            raise ExternalServiceError("tomtom", "Invalid or unauthorized TOMTOM_API_KEY", status_code=503)
        if resp.status_code == 429:
            raise ExternalServiceError("tomtom", "TomTom API rate limit exceeded", status_code=429)
        if resp.status_code >= 400:
            raise ExternalServiceError("tomtom", f"HTTP {resp.status_code}: {resp.text[:200]}")

        data = resp.json().get("flowSegmentData", {})
        current_speed = float(data.get("currentSpeed", 0.0))
        free_flow = float(data.get("freeFlowSpeed", 0.0))
        ratio = 1.0
        if free_flow > 0.0:
            ratio = max(0.05, min(1.2, current_speed / free_flow))

        return TomTomFlowObservation(
            latitude=lat,
            longitude=lon,
            current_speed_kmh=current_speed,
            free_flow_speed_kmh=free_flow,
            congestion_ratio=round(ratio, 3),
            confidence=float(data["confidence"]) if data.get("confidence") is not None else None,
            road_closure=bool(data.get("roadClosure", False)),
            observed_at=datetime.now(timezone.utc),
        )

    async def health_check(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "status": "not_configured",
                "detail": "Set TOMTOM_API_KEY to enable live traffic flow observations.",
            }
        try:
            obs = await self.get_flow_segment(18.5204, 73.8567)  # Central Pune
            return {
                "status": "healthy",
                "sample_speed_kmh": obs.current_speed_kmh,
                "observed_at": obs.observed_at.isoformat(),
            }
        except Exception as exc:
            return {"status": "unavailable", "detail": str(exc)}
