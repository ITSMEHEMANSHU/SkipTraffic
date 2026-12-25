from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.valhalla.client import ValhallaClient, costing_for_vehicle_category
from app.schemas.common import GeoPoint, RoutePreference
from app.schemas.routing import (
    RouteCandidateSchema,
    RouteFeasibilityResponse,
    RoutePlanResponse,
    RouteSegmentSchema,
    StationOptimiseResponse,
)
from app.schemas.station import StationSchema
from app.services.energy.engine import VehicleEnergySpec, evaluate_route_energy
from app.services.ml.predictor import EnergyResidualPredictor
from app.services.station_optimizer.discovery import StationDiscoveryService
from app.services.station_optimizer.optimizer import optimise_station_stops
from app.services.traffic.service import TrafficService

logger = logging.getLogger(__name__)


class RoutingService:
    """Orchestrates Valhalla routing, TomTom traffic, energy engine, and station optimization."""

    def __init__(
        self,
        *,
        valhalla_client: ValhallaClient | None = None,
        traffic_service: TrafficService | None = None,
        discovery_service: StationDiscoveryService | None = None,
        redis_client: UpstashRedisClient | None = None,
        predictor: EnergyResidualPredictor | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.redis = redis_client or UpstashRedisClient(self.settings)
        self.valhalla = valhalla_client or ValhallaClient(self.settings)
        self.traffic = traffic_service or TrafficService(redis_client=self.redis, settings=self.settings)
        self.discovery = discovery_service or StationDiscoveryService(
            redis_client=self.redis, settings=self.settings
        )
        self.predictor = predictor or EnergyResidualPredictor(self.settings)

    async def plan_routes(
        self,
        *,
        origin: GeoPoint,
        destination: GeoPoint,
        spec: VehicleEnergySpec,
        preference: RoutePreference = "energy_efficient",
        include_alternatives: bool = True,
        auto_optimise_stops: bool = True,
        session: AsyncSession | None = None,
    ) -> RoutePlanResponse:
        costing = costing_for_vehicle_category(spec.category)
        v_routes = await self.valhalla.route(
            [(origin.lat, origin.lon), (destination.lat, destination.lon)],
            costing=costing,
            alternates=2 if include_alternatives else 0,
            shortest=(preference == "shortest"),
        )

        candidates: list[RouteCandidateSchema] = []
        notes: list[str] = []
        overall_traffic_status = "unavailable"
        latest_traffic_ts: datetime | None = None
        station_cache: list[StationSchema] | None = None

        for v_route in v_routes:
            traffic_summary = await self.traffic.evaluate_route_traffic(v_route.coordinates)
            if traffic_summary.status in ("live", "cached", "partial"):
                overall_traffic_status = traffic_summary.status
            if traffic_summary.fetched_at and (
                latest_traffic_ts is None or traffic_summary.fetched_at > latest_traffic_ts
            ):
                latest_traffic_ts = traffic_summary.fetched_at

            energy_eval = evaluate_route_energy(
                spec,
                total_distance_km=v_route.distance_km,
                total_duration_s=v_route.duration_s,
                maneuvers=v_route.maneuvers,
                traffic_ratio=traffic_summary.avg_congestion_ratio,
                predictor=self.predictor,
            )

            adj_duration_s = v_route.duration_s
            if traffic_summary.avg_congestion_ratio and traffic_summary.avg_congestion_ratio < 1.0:
                adj_duration_s = v_route.duration_s / traffic_summary.avg_congestion_ratio

            stops = []
            total_detour_km = 0.0
            total_stop_s = 0.0
            feasibility = energy_eval.feasibility_status
            remaining_energy = energy_eval.remaining_energy

            if feasibility == "infeasible" and auto_optimise_stops:
                if station_cache is None:
                    station_cache = await self._discover_corridor_stations(
                        origin, destination, spec, session=session
                    )
                opt = optimise_station_stops(
                    origin=(origin.lat, origin.lon),
                    destination=(destination.lat, destination.lon),
                    spec=spec,
                    candidate_stations=station_cache,
                    base_distance_km=v_route.distance_km,
                    base_duration_s=adj_duration_s,
                    base_energy=energy_eval.total_energy,
                )
                stops = opt.stops
                feasibility = opt.feasibility_status
                remaining_energy = opt.remaining_energy_at_destination
                total_detour_km = sum(s.detour_distance_km for s in stops)
                total_stop_s = sum(s.replenish_duration_s + s.detour_duration_s for s in stops)
                notes.extend(opt.notes)

            label = "Primary" if v_route.route_index == 0 else f"Alternative {v_route.route_index}"
            candidates.append(
                RouteCandidateSchema(
                    route_index=v_route.route_index,
                    label=label,
                    distance_km=round(v_route.distance_km, 3),
                    duration_s=round(v_route.duration_s, 1),
                    traffic_adjusted_duration_s=round(adj_duration_s, 1),
                    estimated_energy=energy_eval.total_energy,
                    energy_unit=energy_eval.energy_unit,
                    starting_energy=energy_eval.starting_energy,
                    reserve_energy=energy_eval.reserve_energy,
                    remaining_energy=round(remaining_energy, 3),
                    usable_remaining_energy=round(remaining_energy - energy_eval.reserve_energy, 3),
                    feasibility_status=feasibility,  # type: ignore[arg-type]
                    estimation_method=energy_eval.estimation_method,
                    ml_model_version=energy_eval.ml_model_version,
                    traffic_status=traffic_summary.status,  # type: ignore[arg-type]
                    traffic_disclaimer=traffic_summary.disclaimer,
                    encoded_polyline=v_route.encoded_polyline,
                    stops=stops,
                    total_detour_distance_km=round(total_detour_km, 2),
                    total_stop_duration_s=round(total_stop_s, 1),
                    total_trip_duration_s=round(adj_duration_s + total_stop_s, 1),
                    segments=[
                        RouteSegmentSchema(
                            sequence_order=s.sequence_order,
                            distance_km=s.distance_km,
                            duration_s=s.duration_s,
                            traffic_adjusted_duration_s=s.traffic_adjusted_duration_s,
                            avg_speed_kmh=s.avg_speed_kmh,
                            traffic_ratio=s.traffic_ratio,
                            gradient_pct=s.gradient_pct,
                            estimated_energy=s.estimated_energy,
                            cumulative_energy=s.cumulative_energy,
                            instruction=s.instruction,
                        )
                        for s in energy_eval.segments
                    ],
                    assumptions=energy_eval.assumptions,
                )
            )

        selected_idx = self._select_best_route(candidates, preference)
        if overall_traffic_status == "unavailable":
            notes.append("Live traffic unavailable; travel times and energy use baseline Valhalla speeds.")

        # Deduplicate notes preserving order
        dedup_notes = list(dict.fromkeys(notes))

        return RoutePlanResponse(
            origin=origin,
            destination=destination,
            preference=preference,
            selected_route_index=selected_idx,
            candidates=candidates,
            traffic_status=overall_traffic_status,  # type: ignore[arg-type]
            traffic_fetched_at=latest_traffic_ts,
            valhalla_status="healthy",
            notes=dedup_notes,
        )

    async def check_feasibility(
        self,
        *,
        origin: GeoPoint,
        destination: GeoPoint,
        spec: VehicleEnergySpec,
    ) -> RouteFeasibilityResponse:
        costing = costing_for_vehicle_category(spec.category)
        routes = await self.valhalla.route(
            [(origin.lat, origin.lon), (destination.lat, destination.lon)],
            costing=costing,
            alternates=0,
        )
        primary = routes[0]
        traffic_summary = await self.traffic.evaluate_route_traffic(primary.coordinates)
        energy_eval = evaluate_route_energy(
            spec,
            total_distance_km=primary.distance_km,
            total_duration_s=primary.duration_s,
            maneuvers=primary.maneuvers,
            traffic_ratio=traffic_summary.avg_congestion_ratio,
            predictor=self.predictor,
        )
        return RouteFeasibilityResponse(
            distance_km=round(primary.distance_km, 3),
            duration_s=round(primary.duration_s, 1),
            estimated_energy=energy_eval.total_energy,
            energy_unit=energy_eval.energy_unit,
            starting_energy=energy_eval.starting_energy,
            reserve_energy=energy_eval.reserve_energy,
            remaining_energy=energy_eval.remaining_energy,
            feasibility_status=energy_eval.feasibility_status,  # type: ignore[arg-type]
            shortfall_energy=energy_eval.shortfall_energy,
            estimation_method=energy_eval.estimation_method,
            traffic_status=traffic_summary.status,  # type: ignore[arg-type]
            assumptions=energy_eval.assumptions,
        )

    async def optimise_stops_for_trip(
        self,
        *,
        origin: GeoPoint,
        destination: GeoPoint,
        spec: VehicleEnergySpec,
        candidate_stations: list[StationSchema] | None = None,
        search_radius_km: float = 6.0,
        session: AsyncSession | None = None,
    ) -> StationOptimiseResponse:
        costing = costing_for_vehicle_category(spec.category)
        v_route = (
            await self.valhalla.route(
                [(origin.lat, origin.lon), (destination.lat, destination.lon)],
                costing=costing,
                alternates=0,
            )
        )[0]
        energy_eval = evaluate_route_energy(
            spec,
            total_distance_km=v_route.distance_km,
            total_duration_s=v_route.duration_s,
            maneuvers=v_route.maneuvers,
            predictor=self.predictor,
        )

        stations = candidate_stations
        if stations is None:
            stations = await self._discover_corridor_stations(
                origin, destination, spec, radius_km=search_radius_km, session=session
            )

        opt = optimise_station_stops(
            origin=(origin.lat, origin.lon),
            destination=(destination.lat, destination.lon),
            spec=spec,
            candidate_stations=stations,
            base_distance_km=v_route.distance_km,
            base_duration_s=v_route.duration_s,
            base_energy=energy_eval.total_energy,
        )

        # If stops were selected, fetch actual multi-waypoint Valhalla polyline when possible
        polyline = v_route.encoded_polyline
        if opt.stops:
            try:
                waypoints = [(origin.lat, origin.lon)]
                waypoints.extend((s.station.latitude, s.station.longitude) for s in opt.stops)
                waypoints.append((destination.lat, destination.lon))
                with_stops = (
                    await self.valhalla.route(waypoints, costing=costing, alternates=0)
                )[0]
                polyline = with_stops.encoded_polyline
                opt.total_distance_km = round(with_stops.distance_km, 3)
                opt.total_drive_duration_s = round(with_stops.duration_s, 1)
            except Exception as exc:
                logger.warning("Failed to compute multi-waypoint Valhalla route: %s", exc)

        return StationOptimiseResponse(
            algorithm=opt.algorithm,
            feasible=opt.feasible,
            feasibility_status=opt.feasibility_status,  # type: ignore[arg-type]
            stops=opt.stops,
            total_distance_km=opt.total_distance_km,
            total_drive_duration_s=opt.total_drive_duration_s,
            total_replenish_duration_s=opt.total_replenish_duration_s,
            estimated_total_energy=opt.estimated_total_energy,
            remaining_energy_at_destination=opt.remaining_energy_at_destination,
            energy_unit=opt.energy_unit,
            notes=opt.notes,
            encoded_polyline=polyline,
        )

    async def _discover_corridor_stations(
        self,
        origin: GeoPoint,
        destination: GeoPoint,
        spec: VehicleEnergySpec,
        *,
        radius_km: float = 6.0,
        session: AsyncSession | None = None,
    ) -> list[StationSchema]:
        """Load candidate stations strictly from PostGIS (never calls Overpass)."""
        mid_lat = (origin.lat + destination.lat) / 2.0
        mid_lon = (origin.lon + destination.lon) / 2.0
        station_type = "ev" if spec.powertrain == "electric" else "petrol"
        try:
            return await self.discovery.query_corridor_stations(
                center_lat=mid_lat,
                center_lon=mid_lon,
                radius_km=max(radius_km, 5.0),
                station_type=station_type,
                required_connectors=spec.ev_connectors if spec.powertrain == "electric" else None,
                required_fuels=spec.compatible_fuels if spec.powertrain in ("petrol", "diesel") else None,
                session=session,
            )
        except Exception as exc:
            logger.warning("PostGIS corridor station lookup failed: %s", exc)
            return []

    @staticmethod
    def _select_best_route(
        candidates: list[RouteCandidateSchema],
        preference: RoutePreference,
    ) -> int:
        if not candidates:
            return 0
        feasibility_rank = {"feasible": 0, "feasible_with_stops": 1, "infeasible": 2}
        if preference == "fastest":
            best = min(
                candidates,
                key=lambda c: (feasibility_rank[c.feasibility_status], c.total_trip_duration_s),
            )
        elif preference == "shortest":
            best = min(
                candidates,
                key=lambda c: (feasibility_rank[c.feasibility_status], c.distance_km),
            )
        else:
            best = min(
                candidates,
                key=lambda c: (feasibility_rank[c.feasibility_status], c.estimated_energy, c.total_trip_duration_s),
            )
        return best.route_index
