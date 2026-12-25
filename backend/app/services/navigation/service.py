from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import NotFoundError
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.valhalla.polyline import (
    decode_polyline6,
    haversine_km,
    min_distance_to_polyline_m,
)
from app.models.trip import EnergyRecord, RerouteEvent, Trip, TripStop
from app.schemas.common import GeoPoint
from app.schemas.station import StopPlanSchema
from app.schemas.trip import (
    TripEndRequest,
    TripLocationUpdateRequest,
    TripLocationUpdateResponse,
    TripRerouteRequest,
    TripRerouteResponse,
    TripStartRequest,
    TripStateResponse,
)
from app.services.energy.engine import VehicleEnergySpec
from app.services.routing.service import RoutingService
from app.services.vehicles.service import ensure_user_exists

logger = logging.getLogger(__name__)

# Trigger reroute when vehicle moves more than 120 meters off planned route polyline
DEVIATION_THRESHOLD_M = 120.0
# In-process fallback store used only when neither PostgreSQL nor Redis is configured
_IN_MEMORY_TRIPS: dict[str, dict[str, Any]] = {}


def _trip_cache_key(user_id: str) -> str:
    return f"trip:active:{user_id}"


class TripNavigationService:
    """Manages active trip tracking, deviation detection, rerouting, and history."""

    def __init__(
        self,
        *,
        redis_client: UpstashRedisClient | None = None,
        routing_service: RoutingService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.redis = redis_client or UpstashRedisClient(self.settings)
        self.routing = routing_service or RoutingService(redis_client=self.redis, settings=self.settings)

    async def start_trip(
        self,
        *,
        user_id: str,
        email: str | None,
        req: TripStartRequest,
        session: AsyncSession | None = None,
    ) -> TripStateResponse:
        trip_id = uuid4()
        now = datetime.now(timezone.utc)
        storage_backend = "memory_fallback"

        if session is not None and req.vehicle_id is not None:
            await ensure_user_exists(session, UUID(user_id), email)
            trip_row = Trip(
                id=trip_id,
                user_id=UUID(user_id),
                vehicle_id=req.vehicle_id,
                status="active",
                origin_lat=req.origin.lat,
                origin_lon=req.origin.lon,
                origin_label=req.origin.label,
                origin_geom=f"SRID=4326;POINT({req.origin.lon} {req.origin.lat})",
                destination_lat=req.destination.lat,
                destination_lon=req.destination.lon,
                destination_label=req.destination.label,
                destination_geom=f"SRID=4326;POINT({req.destination.lon} {req.destination.lat})",
                route_preference=req.route_preference,
                starting_energy_level=req.starting_energy_level,
                estimated_energy_consumed=req.estimated_energy_consumed,
                estimated_distance_km=req.estimated_distance_km,
                estimated_duration_s=req.estimated_duration_s,
                energy_unit=req.energy_unit,
                started_at=now,
                summary_metadata={
                    "encoded_polyline": req.encoded_polyline,
                    "vehicle_snapshot": req.vehicle_snapshot,
                    "reserve_energy": req.reserve_energy,
                },
            )
            for stop in req.stops:
                trip_row.stops.append(
                    TripStop(
                        sequence_order=stop.sequence_order,
                        station_name=stop.station.name,
                        latitude=stop.station.latitude,
                        longitude=stop.station.longitude,
                        detour_distance_km=stop.detour_distance_km,
                        detour_duration_s=stop.detour_duration_s,
                        replenish_amount=stop.replenish_amount,
                        replenish_duration_s=stop.replenish_duration_s,
                        reason=stop.reason,
                        energy_on_arrival=stop.energy_on_arrival,
                        energy_on_departure=stop.energy_on_departure,
                    )
                )
            session.add(trip_row)
            await session.commit()
            storage_backend = "postgres"

        state = TripStateResponse(
            trip_id=trip_id,
            user_id=user_id,
            vehicle_id=str(req.vehicle_id) if req.vehicle_id else None,
            status="active",
            origin=req.origin,
            destination=req.destination,
            route_preference=req.route_preference,
            starting_energy_level=req.starting_energy_level,
            current_energy_level=req.starting_energy_level,
            estimated_energy_consumed=req.estimated_energy_consumed,
            estimated_distance_km=req.estimated_distance_km,
            estimated_duration_s=req.estimated_duration_s,
            energy_unit=req.energy_unit,
            encoded_polyline=req.encoded_polyline,
            stops=req.stops,
            reroute_count=0,
            started_at=now,
            storage_backend=storage_backend,
        )
        await self._save_active_state(user_id, state, vehicle_snapshot=req.vehicle_snapshot)
        return state

    async def get_active_trip(self, user_id: str) -> TripStateResponse | None:
        raw = await self.redis.get_json(_trip_cache_key(user_id))
        if isinstance(raw, dict) and "state" in raw:
            return TripStateResponse(**raw["state"])
        mem = _IN_MEMORY_TRIPS.get(user_id)
        if mem is not None:
            return TripStateResponse(**mem["state"])
        return None

    async def update_location(
        self,
        *,
        user_id: str,
        req: TripLocationUpdateRequest,
        session: AsyncSession | None = None,
    ) -> TripLocationUpdateResponse:
        bundle = await self._load_active_bundle(user_id)
        if bundle is None or bundle["state"]["trip_id"] != str(req.trip_id):
            raise NotFoundError(f"Active trip {req.trip_id} not found", code="trip_not_found")

        state = TripStateResponse(**bundle["state"])
        coords = decode_polyline6(state.encoded_polyline)
        deviation_m = min_distance_to_polyline_m(req.location.lat, req.location.lon, coords)
        on_route = deviation_m <= DEVIATION_THRESHOLD_M

        dist_rem_km = haversine_km(
            req.location.lat, req.location.lon, state.destination.lat, state.destination.lon
        ) * 1.25
        speed_kmh = req.speed_kmh if (req.speed_kmh and req.speed_kmh > 3.0) else 28.0
        eta_s = (dist_rem_km / speed_kmh) * 3600.0

        # Estimate energy remaining from distance ratio or reported sensor/user level
        if req.reported_energy_level is not None:
            est_remaining = req.reported_energy_level
        else:
            progress = max(0.0, min(1.0, 1.0 - (dist_rem_km / max(0.1, state.estimated_distance_km))))
            est_used = state.estimated_energy_consumed * progress
            est_remaining = max(0.0, state.starting_energy_level - est_used)

        state.current_energy_level = round(est_remaining, 3)
        await self._save_active_state(user_id, state, vehicle_snapshot=bundle.get("vehicle_snapshot", {}))

        if session is not None:
            try:
                dist_from_start = max(0.0, state.estimated_distance_km - dist_rem_km)
                session.add(
                    EnergyRecord(
                        trip_id=state.trip_id,
                        distance_km_from_start=round(dist_from_start, 3),
                        estimated_energy_used=round(max(0.0, state.starting_energy_level - est_remaining), 4),
                        actual_energy_used=(
                            round(max(0.0, state.starting_energy_level - req.reported_energy_level), 4)
                            if req.reported_energy_level is not None
                            else None
                        ),
                        remaining_energy=round(est_remaining, 4),
                        energy_unit=state.energy_unit,
                        features_snapshot={
                            "lat": req.location.lat,
                            "lon": req.location.lon,
                            "speed_kmh": req.speed_kmh,
                        },
                    )
                )
                await session.commit()
            except Exception as exc:
                await session.rollback()
                logger.warning("Failed to record energy telemetry: %s", exc)

        next_stop: StopPlanSchema | None = state.stops[0] if state.stops else None
        next_instruction = (
            f"Head toward {next_stop.station.name}"
            if next_stop is not None
            else f"Continue toward {state.destination.label or 'destination'}"
        )

        return TripLocationUpdateResponse(
            trip_id=state.trip_id,
            on_route=on_route,
            deviation_distance_m=round(deviation_m, 1) if deviation_m != float("inf") else 0.0,
            should_reroute=not on_route,
            distance_remaining_km=round(dist_rem_km, 2),
            eta_seconds=round(eta_s, 0),
            estimated_energy_remaining=round(est_remaining, 3),
            energy_unit=state.energy_unit,
            next_instruction=next_instruction,
            next_stop=next_stop,
            traffic_status="unavailable",
        )

    async def reroute_trip(
        self,
        *,
        user_id: str,
        req: TripRerouteRequest,
        session: AsyncSession | None = None,
    ) -> TripRerouteResponse:
        bundle = await self._load_active_bundle(user_id)
        if bundle is None or bundle["state"]["trip_id"] != str(req.trip_id):
            raise NotFoundError(f"Active trip {req.trip_id} not found", code="trip_not_found")

        state = TripStateResponse(**bundle["state"])
        snap = bundle.get("vehicle_snapshot") or {}
        current_level = (
            req.current_energy_level
            if req.current_energy_level is not None
            else state.current_energy_level
        )
        spec = VehicleEnergySpec(
            category=snap.get("category", "electric_car" if state.energy_unit == "kWh" else "petrol_car"),
            powertrain=snap.get("powertrain", "electric" if state.energy_unit == "kWh" else "petrol"),
            capacity=float(snap.get("capacity", max(current_level, 40.0))),
            current_level=current_level,
            efficiency_value=float(snap.get("efficiency_value", 0.15 if state.energy_unit == "kWh" else 18.0)),
            reserve_threshold_pct=float(snap.get("reserve_threshold_pct", 15.0)),
            ev_connectors=list(snap.get("ev_connectors", [])),
            compatible_fuels=list(snap.get("compatible_fuels", [])),
            max_charging_kw=snap.get("max_charging_kw"),
        )

        plan = await self.routing.plan_routes(
            origin=req.current_location,
            destination=state.destination,
            spec=spec,
            preference=state.route_preference,
            include_alternatives=False,
            auto_optimise_stops=True,
            session=session,
        )
        chosen = plan.candidates[0]
        state.encoded_polyline = chosen.encoded_polyline
        state.stops = chosen.stops
        state.estimated_distance_km = chosen.distance_km
        state.estimated_duration_s = chosen.traffic_adjusted_duration_s
        state.estimated_energy_consumed = chosen.estimated_energy
        state.current_energy_level = current_level
        state.reroute_count += 1
        await self._save_active_state(user_id, state, vehicle_snapshot=snap)

        if session is not None:
            try:
                session.add(
                    RerouteEvent(
                        trip_id=state.trip_id,
                        reason=req.reason,
                        latitude=req.current_location.lat,
                        longitude=req.current_location.lon,
                        stops_reevaluated=True,
                        details={"new_feasibility": chosen.feasibility_status, "stops": len(chosen.stops)},
                    )
                )
                await session.commit()
            except Exception as exc:
                await session.rollback()
                logger.warning("Failed to persist reroute event: %s", exc)

        return TripRerouteResponse(
            trip_id=state.trip_id,
            reason=req.reason,
            distance_km=chosen.distance_km,
            duration_s=chosen.traffic_adjusted_duration_s,
            estimated_energy=chosen.estimated_energy,
            remaining_energy=chosen.remaining_energy,
            energy_unit=chosen.energy_unit,
            feasibility_status=chosen.feasibility_status,
            stops=chosen.stops,
            encoded_polyline=chosen.encoded_polyline,
            traffic_status=chosen.traffic_status,
            notes=plan.notes,
        )

    async def end_trip(
        self,
        *,
        user_id: str,
        req: TripEndRequest,
        session: AsyncSession | None = None,
    ) -> TripStateResponse:
        bundle = await self._load_active_bundle(user_id)
        if bundle is None or bundle["state"]["trip_id"] != str(req.trip_id):
            raise NotFoundError(f"Active trip {req.trip_id} not found", code="trip_not_found")

        state = TripStateResponse(**bundle["state"])
        now = datetime.now(timezone.utc)
        state.status = req.status
        state.ended_at = now
        state.ending_energy_level = req.ending_energy_level
        state.actual_distance_km = req.actual_distance_km
        state.actual_duration_s = req.actual_duration_s or (now - state.started_at).total_seconds()
        if req.ending_energy_level is not None:
            state.actual_energy_consumed = round(
                max(0.0, state.starting_energy_level - req.ending_energy_level), 4
            )

        if session is not None:
            try:
                res = await session.execute(select(Trip).where(Trip.id == req.trip_id))
                row = res.scalar_one_or_none()
                if row is not None:
                    row.status = req.status
                    row.ended_at = now
                    row.ending_energy_level = req.ending_energy_level
                    row.actual_distance_km = state.actual_distance_km
                    row.actual_duration_s = state.actual_duration_s
                    row.actual_energy_consumed = state.actual_energy_consumed
                    await session.commit()
            except Exception as exc:
                await session.rollback()
                logger.warning("Failed to finalize trip row in DB: %s", exc)

        await self.redis.delete(_trip_cache_key(user_id))
        _IN_MEMORY_TRIPS.pop(user_id, None)
        return state

    async def get_history(
        self,
        *,
        user_id: str,
        session: AsyncSession | None = None,
        limit: int = 25,
    ) -> list[TripStateResponse]:
        if session is None:
            return []
        result = await session.execute(
            select(Trip)
            .where(Trip.user_id == UUID(user_id))
            .order_by(Trip.started_at.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
        items: list[TripStateResponse] = []
        for r in rows:
            meta = r.summary_metadata or {}
            items.append(
                TripStateResponse(
                    trip_id=r.id,
                    user_id=str(r.user_id),
                    vehicle_id=str(r.vehicle_id),
                    status=r.status,
                    origin=GeoPoint(lat=r.origin_lat, lon=r.origin_lon, label=r.origin_label),
                    destination=GeoPoint(lat=r.destination_lat, lon=r.destination_lon, label=r.destination_label),
                    route_preference=r.route_preference,  # type: ignore[arg-type]
                    starting_energy_level=r.starting_energy_level,
                    current_energy_level=r.ending_energy_level if r.ending_energy_level is not None else r.starting_energy_level,
                    ending_energy_level=r.ending_energy_level,
                    estimated_energy_consumed=r.estimated_energy_consumed,
                    actual_energy_consumed=r.actual_energy_consumed,
                    estimated_distance_km=r.estimated_distance_km,
                    actual_distance_km=r.actual_distance_km,
                    estimated_duration_s=r.estimated_duration_s,
                    actual_duration_s=r.actual_duration_s,
                    energy_unit=r.energy_unit,
                    encoded_polyline=meta.get("encoded_polyline", ""),
                    stops=[],
                    started_at=r.started_at,
                    ended_at=r.ended_at,
                    storage_backend="postgres",
                )
            )
        return items

    async def _save_active_state(
        self,
        user_id: str,
        state: TripStateResponse,
        *,
        vehicle_snapshot: dict[str, Any],
    ) -> None:
        payload = {
            "state": state.model_dump(mode="json"),
            "vehicle_snapshot": vehicle_snapshot,
        }
        saved = await self.redis.set_json(
            _trip_cache_key(user_id),
            payload,
            ttl_seconds=self.settings.redis_active_trip_ttl_seconds,
        )
        if not saved:
            _IN_MEMORY_TRIPS[user_id] = payload

    async def _load_active_bundle(self, user_id: str) -> dict[str, Any] | None:
        raw = await self.redis.get_json(_trip_cache_key(user_id))
        if isinstance(raw, dict) and "state" in raw:
            return raw
        return _IN_MEMORY_TRIPS.get(user_id)
