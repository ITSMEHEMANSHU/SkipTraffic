from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import AvailabilityStatus, GeoPoint, StationType, VerificationStatus


class StationConnectorSchema(BaseModel):
    connector_type: str
    power_kw: float | None = None
    quantity: int = 1
    current_type: str | None = None


class StationSchema(BaseModel):
    id: UUID | None = None
    external_id: str
    source: str = "osm_overpass"
    name: str
    station_type: StationType
    latitude: float
    longitude: float
    brand: str | None = None
    operator: str | None = None
    address: str | None = None
    opening_hours: str | None = None
    verification_status: VerificationStatus = "mapped"
    availability_status: AvailabilityStatus = "unknown"
    connectors: list[StationConnectorSchema] = Field(default_factory=list)
    fuel_types: list[str] = Field(default_factory=list)
    distance_from_point_km: float | None = None
    last_verified_at: datetime | None = None
    fetched_at: datetime | None = None
    availability_disclaimer: str = (
        "OSM-mapped station; live fuel/charger availability is not confirmed."
    )


class StationSearchRequest(BaseModel):
    center: GeoPoint
    radius_km: float = Field(default=5.0, gt=0.2, le=50.0)
    station_type: str = Field(default="all", pattern="^(all|petrol|ev|mixed)$")
    required_connectors: list[str] = Field(default_factory=list)
    required_fuels: list[str] = Field(default_factory=list)
    persist: bool = True


class StationSearchResponse(BaseModel):
    stations: list[StationSchema]
    count: int
    source: str
    cache_hit: bool = False
    freshness_status: str = "fresh"
    fetched_at: datetime | None = None


class StopPlanSchema(BaseModel):
    sequence_order: int
    station: StationSchema
    detour_distance_km: float
    detour_duration_s: float
    energy_on_arrival: float
    energy_on_departure: float
    replenish_amount: float
    replenish_duration_s: float
    energy_unit: str
    reason: str
    charging_power_kw_assumed: float | None = None
