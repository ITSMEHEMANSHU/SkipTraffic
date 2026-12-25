from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import Powertrain, VehicleCategory


class VehicleEnergyProfileInput(BaseModel):
    city_factor: float = Field(default=1.08, ge=0.5, le=2.5)
    highway_factor: float = Field(default=0.92, ge=0.5, le=2.5)
    traffic_factor_multiplier: float = Field(default=0.25, ge=0.0, le=1.5)
    gradient_uphill_factor: float = Field(default=0.08, ge=0.0, le=0.5)
    regen_efficiency: float = Field(default=0.0, ge=0.0, le=0.6)
    aux_load_kw: float = Field(default=0.0, ge=0.0, le=10.0)


class VehicleBase(BaseModel):
    nickname: str | None = Field(default=None, max_length=100)
    category: VehicleCategory
    powertrain: Powertrain
    manufacturer: str = Field(..., min_length=1, max_length=100)
    model_name: str = Field(..., min_length=1, max_length=120)
    fuel_type: str | None = Field(default=None, max_length=50)
    battery_type: str | None = Field(default=None, max_length=50)
    capacity: float = Field(..., gt=0, description="Tank litres (petrol) or battery kWh (EV)")
    current_level: float = Field(..., ge=0, description="Current litres (petrol) or kWh (EV)")
    efficiency_value: float = Field(
        ...,
        gt=0,
        description="Mileage in km/L (petrol) or energy consumption in kWh/km (EV)",
    )
    efficiency_unit: str | None = Field(default=None, max_length=20)
    reserve_threshold_pct: float = Field(default=15.0, ge=0.0, le=50.0)
    ev_connectors: list[str] = Field(default_factory=list)
    compatible_fuels: list[str] = Field(default_factory=list)
    max_charging_kw: float | None = Field(default=None, gt=0)
    is_default: bool = False

    @model_validator(mode="after")
    def validate_vehicle_consistency(self) -> "VehicleBase":
        if self.current_level > self.capacity:
            raise ValueError("current_level cannot exceed capacity")
        if self.powertrain in ("petrol", "diesel"):
            if self.efficiency_unit is None:
                self.efficiency_unit = "km/L"
            if not self.compatible_fuels:
                self.compatible_fuels = [self.fuel_type or self.powertrain]
        else:
            if self.efficiency_unit is None:
                self.efficiency_unit = "kWh/km"
            if self.category == "electric_two_wheeler" and not self.ev_connectors:
                self.ev_connectors = ["Type2", "Indian 15A"]
            elif self.category == "electric_car" and not self.ev_connectors:
                self.ev_connectors = ["CCS2", "Type2"]
        return self


class VehicleCreate(VehicleBase):
    energy_profile: VehicleEnergyProfileInput | None = None


class VehicleUpdate(BaseModel):
    nickname: str | None = Field(default=None, max_length=100)
    current_level: float | None = Field(default=None, ge=0)
    efficiency_value: float | None = Field(default=None, gt=0)
    reserve_threshold_pct: float | None = Field(default=None, ge=0.0, le=50.0)
    ev_connectors: list[str] | None = None
    compatible_fuels: list[str] | None = None
    max_charging_kw: float | None = Field(default=None, gt=0)
    is_default: bool | None = None
    energy_profile: VehicleEnergyProfileInput | None = None


class VehicleRangeSummary(BaseModel):
    energy_unit: str
    current_level: float
    reserve_level: float
    usable_energy: float
    estimated_total_range_km: float
    estimated_usable_range_km: float


class VehicleResponse(VehicleBase):
    id: UUID
    user_id: UUID
    efficiency_unit: str
    range_summary: VehicleRangeSummary
    energy_profile: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
