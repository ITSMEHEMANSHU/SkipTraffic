from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.database import get_session_factory
from app.core.exceptions import ServiceNotConfiguredError, ValidationError
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.routing import (
    RouteFeasibilityRequest,
    RouteFeasibilityResponse,
    RoutePlanRequest,
    RoutePlanResponse,
    StationOptimiseRequest,
    StationOptimiseResponse,
)
from app.schemas.station import StationSearchRequest, StationSearchResponse
from app.services.energy.engine import VehicleEnergySpec
from app.services.routing.service import RoutingService
from app.services.station_optimizer.discovery import StationDiscoveryService
from app.services.vehicles.service import (
    VehicleService,
    inline_vehicle_to_spec,
    vehicle_model_to_spec,
)

router = APIRouter(tags=["routing", "stations"])


async def _resolve_vehicle_spec(
    *,
    user: AuthenticatedUser,
    vehicle_id: UUID | None,
    vehicle_inline,
    current_level_override: float | None,
    reserve_pct_override: float | None,
) -> VehicleEnergySpec:
    if vehicle_inline is not None:
        return inline_vehicle_to_spec(
            vehicle_inline,
            current_level_override=current_level_override,
            reserve_pct_override=reserve_pct_override,
        )
    if vehicle_id is None:
        raise ValidationError("Either vehicle_id or vehicle_inline must be provided.")

    factory = get_session_factory()
    if factory is None:
        raise ServiceNotConfiguredError("supabase_database", ["DATABASE_URL"])

    async with factory() as session:
        vehicle = await VehicleService(session).get_vehicle(UUID(user.user_id), vehicle_id)
        return vehicle_model_to_spec(
            vehicle,
            current_level_override=current_level_override,
            reserve_pct_override=reserve_pct_override,
        )


def get_routing_service() -> RoutingService:
    return RoutingService()


def get_discovery_service() -> StationDiscoveryService:
    return StationDiscoveryService()


@router.post("/routes/plan", response_model=RoutePlanResponse)
async def plan_routes(
    payload: RoutePlanRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    routing_service: Annotated[RoutingService, Depends(get_routing_service)],
) -> RoutePlanResponse:
    spec = await _resolve_vehicle_spec(
        user=user,
        vehicle_id=payload.vehicle_id,
        vehicle_inline=payload.vehicle_inline,
        current_level_override=payload.current_energy_level,
        reserve_pct_override=payload.reserve_threshold_pct_override,
    )
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await routing_service.plan_routes(
                origin=payload.origin,
                destination=payload.destination,
                spec=spec,
                preference=payload.preference,
                include_alternatives=payload.include_alternatives,
                auto_optimise_stops=payload.auto_optimise_stops,
                session=session,
            )
    return await routing_service.plan_routes(
        origin=payload.origin,
        destination=payload.destination,
        spec=spec,
        preference=payload.preference,
        include_alternatives=payload.include_alternatives,
        auto_optimise_stops=payload.auto_optimise_stops,
    )


@router.post("/routes/feasibility", response_model=RouteFeasibilityResponse)
async def route_feasibility(
    payload: RouteFeasibilityRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    routing_service: Annotated[RoutingService, Depends(get_routing_service)],
) -> RouteFeasibilityResponse:
    spec = await _resolve_vehicle_spec(
        user=user,
        vehicle_id=payload.vehicle_id,
        vehicle_inline=payload.vehicle_inline,
        current_level_override=payload.current_energy_level,
        reserve_pct_override=payload.reserve_threshold_pct_override,
    )
    return await routing_service.check_feasibility(
        origin=payload.origin,
        destination=payload.destination,
        spec=spec,
    )


@router.post("/stations/search", response_model=StationSearchResponse)
async def search_stations(
    payload: StationSearchRequest,
    discovery_service: Annotated[StationDiscoveryService, Depends(get_discovery_service)],
) -> StationSearchResponse:
    factory = get_session_factory()
    if factory is not None and payload.persist:
        async with factory() as session:
            return await discovery_service.search(
                center_lat=payload.center.lat,
                center_lon=payload.center.lon,
                radius_km=payload.radius_km,
                station_type=payload.station_type,
                required_connectors=payload.required_connectors,
                required_fuels=payload.required_fuels,
                session=session,
                persist=True,
            )
    return await discovery_service.search(
        center_lat=payload.center.lat,
        center_lon=payload.center.lon,
        radius_km=payload.radius_km,
        station_type=payload.station_type,
        required_connectors=payload.required_connectors,
        required_fuels=payload.required_fuels,
        persist=False,
    )


@router.post("/stations/optimise", response_model=StationOptimiseResponse)
async def optimise_stations(
    payload: StationOptimiseRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    routing_service: Annotated[RoutingService, Depends(get_routing_service)],
) -> StationOptimiseResponse:
    spec = await _resolve_vehicle_spec(
        user=user,
        vehicle_id=payload.vehicle_id,
        vehicle_inline=payload.vehicle_inline,
        current_level_override=payload.current_energy_level,
        reserve_pct_override=payload.reserve_threshold_pct_override,
    )
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await routing_service.optimise_stops_for_trip(
                origin=payload.origin,
                destination=payload.destination,
                spec=spec,
                candidate_stations=payload.candidate_stations,
                search_radius_km=payload.search_radius_km,
                session=session,
            )
    return await routing_service.optimise_stops_for_trip(
        origin=payload.origin,
        destination=payload.destination,
        spec=spec,
        candidate_stations=payload.candidate_stations,
        search_radius_km=payload.search_radius_km,
    )
