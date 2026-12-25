from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from app.core.config import Settings, get_settings
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.tomtom.client import TomTomTrafficClient

logger = logging.getLogger(__name__)


@dataclass
class RouteTrafficSummary:
    status: str  # live | partial | unavailable
    avg_congestion_ratio: float | None
    sample_count: int
    fetched_at: datetime | None
    disclaimer: str | None = None


def sample_corridor_points(
    coords: list[tuple[float, float]],
    *,
    max_samples: int = 3,
) -> list[tuple[float, float]]:
    """Select evenly spaced corridor sample points along a route polyline.

    Avoids spamming TomTom for every road segment in Pune.
    """
    if not coords:
        return []
    if len(coords) <= max_samples:
        return list(coords)
    # Exclude exact endpoints (origin/destination driveways) and pick interior points
    step = (len(coords) - 1) / (max_samples + 1)
    indices = [int(round(step * (i + 1))) for i in range(max_samples)]
    return [coords[min(max(idx, 0), len(coords) - 1)] for idx in indices]


class TrafficService:
    """Request-scoped TomTom corridor traffic intelligence with baseline fallback.

    Per specification and TomTom API usage terms, traffic observations are used
    exclusively for the current request and are NOT cached in Redis or stored in
    PostgreSQL.
    """

    def __init__(
        self,
        tomtom_client: TomTomTrafficClient | None = None,
        redis_client: UpstashRedisClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.tomtom = tomtom_client or TomTomTrafficClient(self.settings)
        # Kept as an optional ignored parameter solely for caller backwards compatibility;
        # TomTom data must never be written to or read from Redis.
        self._redis_unused = redis_client

    async def evaluate_route_traffic(
        self,
        coordinates: list[tuple[float, float]],
        *,
        max_samples: int = 3,
    ) -> RouteTrafficSummary:
        if not self.tomtom.is_configured:
            return RouteTrafficSummary(
                status="unavailable",
                avg_congestion_ratio=None,
                sample_count=0,
                fetched_at=None,
                disclaimer="Live traffic unavailable (TOMTOM_API_KEY not configured); using baseline estimates.",
            )

        points = sample_corridor_points(coordinates, max_samples=max_samples)
        if not points:
            return RouteTrafficSummary(
                status="unavailable",
                avg_congestion_ratio=None,
                sample_count=0,
                fetched_at=None,
                disclaimer="No route geometry available for traffic sampling.",
            )

        ratios: list[float] = []
        latest_ts: datetime | None = None

        for lat, lon in points:
            try:
                obs = await self.tomtom.get_flow_segment(lat, lon)
                ratios.append(obs.congestion_ratio)
                if latest_ts is None or obs.observed_at > latest_ts:
                    latest_ts = obs.observed_at
            except Exception as exc:
                logger.warning("TomTom traffic lookup failed at (%.4f, %.4f): %s", lat, lon, exc)

        if not ratios:
            return RouteTrafficSummary(
                status="unavailable",
                avg_congestion_ratio=None,
                sample_count=0,
                fetched_at=None,
                disclaimer="Live traffic API unavailable; falling back to baseline route estimates.",
            )

        avg_ratio = round(sum(ratios) / len(ratios), 3)
        if len(ratios) == len(points):
            status = "live"
            disclaimer = None
        else:
            status = "partial"
            disclaimer = "Partial traffic coverage along route corridor; remaining segments use baseline estimates."

        return RouteTrafficSummary(
            status=status,
            avg_congestion_ratio=avg_ratio,
            sample_count=len(ratios),
            fetched_at=latest_ts or datetime.now(timezone.utc),
            disclaimer=disclaimer,
        )
