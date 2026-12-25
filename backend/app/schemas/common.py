from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class GeoPoint(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0, description="Latitude in WGS84 degrees")
    lon: float = Field(..., ge=-180.0, le=180.0, description="Longitude in WGS84 degrees")
    label: str | None = Field(default=None, max_length=255)


class ErrorResponse(BaseModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)


RoutePreference = Literal["fastest", "shortest", "energy_efficient"]
FeasibilityStatus = Literal["feasible", "feasible_with_stops", "infeasible"]
VehicleCategory = Literal[
    "petrol_two_wheeler",
    "electric_two_wheeler",
    "petrol_car",
    "diesel_car",
    "electric_car",
    "other",
]
Powertrain = Literal["petrol", "diesel", "electric"]
StationType = Literal["petrol", "ev", "mixed"]
VerificationStatus = Literal[
    "mapped",
    "verified",
    "availability_confirmed",
    "unknown_availability",
]
AvailabilityStatus = Literal["available", "busy", "offline", "unknown"]
TrafficStatus = Literal["live", "cached", "partial", "unavailable"]
