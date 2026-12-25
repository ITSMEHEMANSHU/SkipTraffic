from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.core.database import get_session_factory
from app.core.security import AuthenticatedUser, get_current_user
from app.integrations.overpass.client import OverpassClient
from app.integrations.photon.client import PhotonClient
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.supabase.client import SupabaseIntegration
from app.integrations.tomtom.client import TomTomTrafficClient
from app.integrations.valhalla.client import ValhallaClient
from app.schemas.health import IntegrationsHealthResponse
from app.services.health import IntegrationHealthService
from app.services.ml.predictor import EnergyResidualPredictor

router = APIRouter(tags=["health"])


def get_integration_health_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> IntegrationHealthService:
    return IntegrationHealthService(settings=settings)


@router.get("/health")
async def health_check(
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    """Report application and external dependency connectivity honestly."""
    supabase = await SupabaseIntegration(settings).health_check()
    redis = await UpstashRedisClient(settings).health_check()
    valhalla = await ValhallaClient(settings).health_check()
    tomtom = await TomTomTrafficClient(settings).health_check()
    ml = EnergyResidualPredictor(settings)

    return {
        "status": "ok",
        "app": settings.app_name,
        "env": settings.app_env,
        "services": {
            "supabase_postgres": supabase["database"],
            "supabase_auth": supabase["auth"],
            "upstash_redis": redis,
            "valhalla": valhalla,
            "tomtom_traffic": tomtom,
            "photon_geocoder": {"url": settings.photon_url, "status": "configured"},
            "overpass_api": {"url": settings.overpass_url, "status": "configured"},
            "ml_energy_predictor": {
                "enabled": settings.ml_enabled,
                "active": ml.is_active,
                "model_version": ml.model_version,
                "fallback": "formula_segment_v1",
            },
        },
    }


@router.get("/health/deep")
async def deep_health_check(
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    """Actively probe Photon and Overpass endpoints in addition to core services."""
    base = await health_check(settings)
    base["services"]["photon_geocoder"] = await PhotonClient(settings).health_check()
    base["services"]["overpass_api"] = await OverpassClient(settings).health_check()
    return base


@router.get("/health/integrations", response_model=IntegrationsHealthResponse)
async def integrations_health_check(
    service: Annotated[IntegrationHealthService, Depends(get_integration_health_service)],
) -> IntegrationsHealthResponse:
    """Run concurrent live connectivity checks for all SkipTraffic integrations."""
    return await service.check_all()


@router.get("/auth/me")
async def get_me(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> dict:
    return {
        "user_id": user.user_id,
        "email": user.email,
        "role": user.role,
        "is_dev_bypass": user.is_dev_bypass,
    }


@router.get("/geocode/search")
async def geocode_search(
    settings: Annotated[Settings, Depends(get_settings)],
    q: Annotated[str, Query(min_length=2, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    lat: Annotated[float | None, Query(ge=-90.0, le=90.0)] = None,
    lon: Annotated[float | None, Query(ge=-180.0, le=180.0)] = None,
) -> dict:
    places = await PhotonClient(settings).search(q, limit=limit, bias_lat=lat, bias_lon=lon)
    return {
        "query": q,
        "count": len(places),
        "results": [p.__dict__ for p in places],
    }


@router.get("/geocode/reverse")
async def geocode_reverse(
    settings: Annotated[Settings, Depends(get_settings)],
    lat: Annotated[float, Query(ge=-90.0, le=90.0)],
    lon: Annotated[float, Query(ge=-180.0, le=180.0)],
) -> dict:
    place = await PhotonClient(settings).reverse(lat, lon)
    return {"result": place.__dict__ if place else None}
