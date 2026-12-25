from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import (
    FeasibilityStatus,
    GeoPoint,
    RoutePreference,
    TrafficStatus,
)
from app.schemas.station import StationSchema, StopPlanSchema
from app.schemas.vehicle import VehicleCreate


class RouteSegmentSchema(BaseModel):
    sequence_order: int
    distance_km: float
    duration_s: float
    traffic_adjusted_duration_s: float | None = None
    avg_speed_kmh: float
    traffic_ratio: float | None = None
    gradient_pct: float = 0.0
    estimated_energy: float
    cumulative_energy: float
    instruction: str | None = None


class RouteCandidateSchema(BaseModel):
    route_index: int
    label: str
    distance_km: float
    duration_s: float
    traffic_adjusted_duration_s: float
    estimated_energy: float
    energy_unit: str
    starting_energy: float
    reserve_energy: float
    remaining_energy: float
    usable_remaining_energy: float
    feasibility_status: FeasibilityStatus
    estimation_method: str
    ml_model_version: str | None = None
    traffic_status: TrafficStatus
    traffic_disclaimer: str | None = None
    encoded_polyline: str
    stops: list[StopPlanSchema] = Field(default_factory=list)
    total_detour_distance_km: float = 0.0
    total_stop_duration_s: float = 0.0
    total_trip_duration_s: float = 0.0
    segments: list[RouteSegmentSchema] = Field(default_factory=list)
    assumptions: dict[str, Any] = Field(default_factory=dict)


class RoutePlanRequest(BaseModel):
    origin: GeoPoint
    destination: GeoPoint
    vehicle_id: UUID | None = None
    vehicle_inline: VehicleCreate | None = None
    current_energy_level: float | None = Field(default=None, ge=0)
    preference: RoutePreference = "energy_efficient"
    reserve_threshold_pct_override: float | None = Field(default=None, ge=0.0, le=50.0)
    include_alternatives: bool = True
    auto_optimise_stops: bool = True


class RoutePlanResponse(BaseModel):
    origin: GeoPoint
    destination: GeoPoint
    preference: RoutePreference
    selected_route_index: int
    candidates: list[RouteCandidateSchema]
    traffic_status: TrafficStatus
    traffic_fetched_at: datetime | None = None
    valhalla_status: str = "healthy"
    notes: list[str] = Field(default_factory=list)


class RouteFeasibilityRequest(BaseModel):
    origin: GeoPoint
    destination: GeoPoint
    vehicle_id: UUID | None = None
    vehicle_inline: VehicleCreate | None = None
    current_energy_level: float | None = Field(default=None, ge=0)
    reserve_threshold_pct_override: float | None = Field(default=None, ge=0.0, le=50.0)


class RouteFeasibilityResponse(BaseModel):
    distance_km: float
    duration_s: float
    estimated_energy: float
    energy_unit: str
    starting_energy: float
    reserve_energy: float
    remaining_energy: float
    feasibility_status: FeasibilityStatus
    shortfall_energy: float = 0.0
    estimation_method: str
    traffic_status: TrafficStatus
    assumptions: dict[str, Any] = Field(default_factory=dict)


class StationOptimiseRequest(BaseModel):
    origin: GeoPoint
    destination: GeoPoint
    vehicle_id: UUID | None = None
    vehicle_inline: VehicleCreate | None = None
    current_energy_level: float | None = Field(default=None, ge=0)
    reserve_threshold_pct_override: float | None = Field(default=None, ge=0.0, le=50.0)
    candidate_stations: list[StationSchema] | None = None
    search_radius_km: float = Field(default=6.0, gt=0.5, le=25.0)


class StationOptimiseResponse(BaseModel):
    algorithm: str
    feasible: bool
    feasibility_status: FeasibilityStatus
    stops: list[StopPlanSchema]
    total_distance_km: float
    total_drive_duration_s: float
    total_replenish_duration_s: float
    estimated_total_energy: float
    remaining_energy_at_destination: float
    energy_unit: str
    notes: list[str] = Field(default_factory=list)
    encoded_polyline: str | None = None
