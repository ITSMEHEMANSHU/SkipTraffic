from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import FeasibilityStatus, GeoPoint, RoutePreference, TrafficStatus
from app.schemas.station import StopPlanSchema


class TripStartRequest(BaseModel):
    vehicle_id: UUID | None = None
    origin: GeoPoint
    destination: GeoPoint
    route_preference: RoutePreference = "energy_efficient"
    starting_energy_level: float = Field(..., ge=0)
    energy_unit: str = Field(default="kWh", max_length=10)
    estimated_distance_km: float = Field(..., gt=0)
    estimated_duration_s: float = Field(..., gt=0)
    estimated_energy_consumed: float = Field(..., ge=0)
    reserve_energy: float = Field(default=0.0, ge=0)
    encoded_polyline: str = ""
    stops: list[StopPlanSchema] = Field(default_factory=list)
    vehicle_snapshot: dict[str, Any] = Field(default_factory=dict)


class TripLocationUpdateRequest(BaseModel):
    trip_id: UUID
    location: GeoPoint
    speed_kmh: float | None = Field(default=None, ge=0)
    reported_energy_level: float | None = Field(default=None, ge=0)
    timestamp: datetime | None = None


class TripLocationUpdateResponse(BaseModel):
    trip_id: UUID
    on_route: bool
    deviation_distance_m: float
    should_reroute: bool
    distance_remaining_km: float
    eta_seconds: float
    estimated_energy_remaining: float
    energy_unit: str
    next_instruction: str | None = None
    next_stop: StopPlanSchema | None = None
    traffic_status: TrafficStatus = "unavailable"


class TripRerouteRequest(BaseModel):
    trip_id: UUID
    current_location: GeoPoint
    current_energy_level: float | None = Field(default=None, ge=0)
    reason: str = Field(default="deviation", pattern="^(deviation|traffic|energy_shortfall|manual)$")


class TripRerouteResponse(BaseModel):
    trip_id: UUID
    reason: str
    distance_km: float
    duration_s: float
    estimated_energy: float
    remaining_energy: float
    energy_unit: str
    feasibility_status: FeasibilityStatus
    stops: list[StopPlanSchema]
    encoded_polyline: str
    traffic_status: TrafficStatus
    notes: list[str] = Field(default_factory=list)


class TripEndRequest(BaseModel):
    trip_id: UUID
    ending_energy_level: float | None = Field(default=None, ge=0)
    actual_distance_km: float | None = Field(default=None, ge=0)
    actual_duration_s: float | None = Field(default=None, ge=0)
    status: str = Field(default="completed", pattern="^(completed|cancelled)$")


class TripStateResponse(BaseModel):
    trip_id: UUID
    user_id: str
    vehicle_id: str | None = None
    status: str
    origin: GeoPoint
    destination: GeoPoint
    route_preference: RoutePreference
    starting_energy_level: float
    current_energy_level: float
    ending_energy_level: float | None = None
    estimated_energy_consumed: float
    actual_energy_consumed: float | None = None
    estimated_distance_km: float
    actual_distance_km: float | None = None
    estimated_duration_s: float
    actual_duration_s: float | None = None
    energy_unit: str
    encoded_polyline: str
    stops: list[StopPlanSchema] = Field(default_factory=list)
    reroute_count: int = 0
    started_at: datetime
    ended_at: datetime | None = None
    storage_backend: str = "postgres"
