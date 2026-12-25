from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.integrations.overpass.client import OverpassClient
from app.integrations.photon.client import PhotonClient
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.tomtom.client import TomTomTrafficClient
from app.integrations.valhalla.client import ValhallaClient
from app.schemas.health import (
    HealthSummary,
    IntegrationCheckResult,
    IntegrationsHealthResponse,
    OverallHealthStatus,
)

logger = logging.getLogger(__name__)


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


def _safe_error_label(exc: Exception) -> str:
    """Return a non-sensitive error summary without exposing secrets or DSNs."""
    return type(exc).__name__


class IntegrationHealthService:
    """Runs concurrent, timeout-bounded live health checks across all integrations."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        engine: AsyncEngine | None = None,
        valhalla_client: ValhallaClient | None = None,
        redis_client: UpstashRedisClient | None = None,
        tomtom_client: TomTomTrafficClient | None = None,
        photon_client: PhotonClient | None = None,
        overpass_client: OverpassClient | None = None,
        timeout_seconds: float | None = None,
        use_global_engine: bool = True,
    ) -> None:
        self.settings = settings or get_settings()
        self._engine = engine
        self._use_global_engine = use_global_engine
        self._valhalla = valhalla_client
        self._redis = redis_client
        self._tomtom = tomtom_client
        self._photon = photon_client
        self._overpass = overpass_client
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else self.settings.health_check_timeout_seconds
        )

    def _resolve_engine(self) -> AsyncEngine | None:
        if self._engine is not None:
            return self._engine
        if self._use_global_engine:
            return get_engine()
        return None

    async def _run_with_timeout(
        self,
        name: str,
        *,
        required: bool,
        coro_factory: Callable[[], Awaitable[IntegrationCheckResult]],
    ) -> IntegrationCheckResult:
        start = time.perf_counter()
        try:
            return await asyncio.wait_for(coro_factory(), timeout=self.timeout_seconds)
        except asyncio.TimeoutError:
            logger.warning("Health check timed out for %s after %.2fs", name, self.timeout_seconds)
            return IntegrationCheckResult(
                name=name,
                status="timeout",
                required=required,
                latency_ms=_elapsed_ms(start),
                message=f"Health check exceeded {self.timeout_seconds:.1f}s timeout.",
            )
        except Exception as exc:
            logger.warning("Health check failed for %s (%s)", name, _safe_error_label(exc))
            return IntegrationCheckResult(
                name=name,
                status="unhealthy",
                required=required,
                latency_ms=_elapsed_ms(start),
                message=f"Health check failed ({_safe_error_label(exc)}).",
            )

    async def _check_fastapi(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        return IntegrationCheckResult(
            name="fastapi",
            status="healthy",
            required=True,
            latency_ms=_elapsed_ms(start),
            message="FastAPI application is running.",
            metadata={"app": self.settings.app_name, "env": self.settings.app_env},
        )

    async def _check_supabase_postgres(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        engine = self._resolve_engine()
        if engine is None:
            return IntegrationCheckResult(
                name="supabase_postgres",
                status="not_configured",
                required=True,
                latency_ms=_elapsed_ms(start),
                message="Database connection is not configured.",
            )
        async with engine.connect() as conn:
            res = await conn.execute(text("SELECT 1"))
            val = res.scalar_one_or_none()
        if val != 1:
            return IntegrationCheckResult(
                name="supabase_postgres",
                status="unhealthy",
                required=True,
                latency_ms=_elapsed_ms(start),
                message="Unexpected response from PostgreSQL connectivity check.",
            )
        return IntegrationCheckResult(
            name="supabase_postgres",
            status="healthy",
            required=True,
            latency_ms=_elapsed_ms(start),
            message="PostgreSQL connection verified.",
        )

    async def _check_postgis(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        engine = self._resolve_engine()
        if engine is None:
            return IntegrationCheckResult(
                name="postgis",
                status="not_configured",
                required=True,
                latency_ms=_elapsed_ms(start),
                message="PostGIS check skipped because database is not configured.",
            )
        async with engine.connect() as conn:
            ext_res = await conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")
            )
            version = ext_res.scalar_one_or_none()
            if not version:
                return IntegrationCheckResult(
                    name="postgis",
                    status="unhealthy",
                    required=True,
                    latency_ms=_elapsed_ms(start),
                    message="PostGIS extension is not installed.",
                )
            spatial_res = await conn.execute(
                text("SELECT ST_AsText(ST_SetSRID(ST_MakePoint(73.8567, 18.5204), 4326))")
            )
            wkt = spatial_res.scalar_one_or_none()
        if not isinstance(wkt, str) or not wkt.startswith("POINT("):
            return IntegrationCheckResult(
                name="postgis",
                status="unhealthy",
                required=True,
                latency_ms=_elapsed_ms(start),
                message="PostGIS spatial query returned an unexpected result.",
            )
        return IntegrationCheckResult(
            name="postgis",
            status="healthy",
            required=True,
            latency_ms=_elapsed_ms(start),
            message="PostGIS extension and spatial query verified.",
            metadata={"version": str(version)},
        )

    async def _check_upstash_redis(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        owned = self._redis is None
        client = self._redis or UpstashRedisClient(self.settings)
        if not client.is_configured:
            if owned:
                await client.close()
            return IntegrationCheckResult(
                name="upstash_redis",
                status="not_configured",
                required=False,
                latency_ms=_elapsed_ms(start),
                message="Redis credentials are not configured.",
                metadata={"mode": client.mode},
            )

        test_key = f"skiptraffic:health:{uuid.uuid4().hex}"
        test_value = f"ok:{uuid.uuid4().hex[:8]}"
        try:
            stored = await client.set(test_key, test_value, ttl_seconds=30)
            if not stored:
                return IntegrationCheckResult(
                    name="upstash_redis",
                    status="unhealthy",
                    required=False,
                    latency_ms=_elapsed_ms(start),
                    message="Redis SET verification failed.",
                    metadata={"mode": client.mode},
                )
            retrieved = await client.get(test_key)
            if retrieved != test_value:
                return IntegrationCheckResult(
                    name="upstash_redis",
                    status="unhealthy",
                    required=False,
                    latency_ms=_elapsed_ms(start),
                    message="Redis GET verification mismatch.",
                    metadata={"mode": client.mode},
                )
            return IntegrationCheckResult(
                name="upstash_redis",
                status="healthy",
                required=False,
                latency_ms=_elapsed_ms(start),
                message="Redis SET/GET round-trip verified.",
                metadata={"mode": client.mode},
            )
        finally:
            try:
                await client.delete(test_key)
            except Exception:
                logger.debug("Redis health check key cleanup skipped.")
            if owned:
                await client.close()

    async def _check_valhalla(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        client = self._valhalla or ValhallaClient(self.settings)
        result = await client.health_check()
        status = result.get("status")
        if status == "healthy":
            meta: dict[str, Any] = {}
            if result.get("version") is not None:
                meta["version"] = result["version"]
            return IntegrationCheckResult(
                name="valhalla",
                status="healthy",
                required=True,
                latency_ms=_elapsed_ms(start),
                message="Valhalla routing engine is reachable.",
                metadata=meta,
            )
        return IntegrationCheckResult(
            name="valhalla",
            status="unhealthy",
            required=True,
            latency_ms=_elapsed_ms(start),
            message="Valhalla routing engine is unreachable or returned an error.",
        )

    async def _check_tomtom(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        client = self._tomtom or TomTomTrafficClient(self.settings)
        if not client.is_configured:
            return IntegrationCheckResult(
                name="tomtom_traffic",
                status="not_configured",
                required=False,
                latency_ms=_elapsed_ms(start),
                message="TomTom API key is not configured.",
            )
        obs = await client.get_flow_segment(18.5204, 73.8567)
        if obs.current_speed_kmh < 0 or obs.free_flow_speed_kmh <= 0:
            return IntegrationCheckResult(
                name="tomtom_traffic",
                status="unhealthy",
                required=False,
                latency_ms=_elapsed_ms(start),
                message="TomTom API returned invalid traffic flow metrics.",
            )
        return IntegrationCheckResult(
            name="tomtom_traffic",
            status="healthy",
            required=False,
            latency_ms=_elapsed_ms(start),
            message="TomTom Traffic API response verified.",
            metadata={"sample_speed_kmh": obs.current_speed_kmh},
        )

    async def _check_photon(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        client = self._photon or PhotonClient(self.settings)
        places = await client.search("Shivajinagar Pune", limit=1)
        if not places:
            return IntegrationCheckResult(
                name="photon",
                status="unhealthy",
                required=False,
                latency_ms=_elapsed_ms(start),
                message="Photon geocoding returned no results for probe query.",
            )
        return IntegrationCheckResult(
            name="photon",
            status="healthy",
            required=False,
            latency_ms=_elapsed_ms(start),
            message="Photon geocoding probe verified.",
            metadata={"result_count": len(places)},
        )

    async def _check_overpass(self) -> IntegrationCheckResult:
        start = time.perf_counter()
        client = self._overpass or OverpassClient(self.settings)
        result = await client.health_check()
        if result.get("status") == "healthy":
            return IntegrationCheckResult(
                name="overpass",
                status="healthy",
                required=False,
                latency_ms=_elapsed_ms(start),
                message="Overpass API status endpoint verified.",
            )
        return IntegrationCheckResult(
            name="overpass",
            status="unhealthy",
            required=False,
            latency_ms=_elapsed_ms(start),
            message="Overpass API is unreachable or returned an error.",
        )

    @staticmethod
    def _compute_overall_status(results: list[IntegrationCheckResult]) -> OverallHealthStatus:
        if any(r.required and r.status in ("unhealthy", "timeout") for r in results):
            return "unhealthy"
        if any(r.status != "healthy" for r in results):
            return "degraded"
        return "healthy"

    async def check_all(self) -> IntegrationsHealthResponse:
        results = await asyncio.gather(
            self._run_with_timeout("fastapi", required=True, coro_factory=self._check_fastapi),
            self._run_with_timeout(
                "supabase_postgres", required=True, coro_factory=self._check_supabase_postgres
            ),
            self._run_with_timeout("postgis", required=True, coro_factory=self._check_postgis),
            self._run_with_timeout(
                "upstash_redis", required=False, coro_factory=self._check_upstash_redis
            ),
            self._run_with_timeout("valhalla", required=True, coro_factory=self._check_valhalla),
            self._run_with_timeout(
                "tomtom_traffic", required=False, coro_factory=self._check_tomtom
            ),
            self._run_with_timeout("photon", required=False, coro_factory=self._check_photon),
            self._run_with_timeout("overpass", required=False, coro_factory=self._check_overpass),
        )

        counts = {
            "healthy": sum(1 for r in results if r.status == "healthy"),
            "unhealthy": sum(1 for r in results if r.status == "unhealthy"),
            "not_configured": sum(1 for r in results if r.status == "not_configured"),
            "timeout": sum(1 for r in results if r.status == "timeout"),
        }
        overall = self._compute_overall_status(list(results))

        return IntegrationsHealthResponse(
            overall_status=overall,
            checked_at=datetime.now(timezone.utc),
            timeout_seconds=self.timeout_seconds,
            summary=HealthSummary(total=len(results), **counts),
            integrations={r.name: r for r in results},
        )
