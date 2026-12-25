from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.models.user import User
from app.models.vehicle import Vehicle, VehicleEnergyProfile
from app.schemas.vehicle import (
    VehicleCreate,
    VehicleRangeSummary,
    VehicleResponse,
    VehicleUpdate,
)
from app.services.energy.engine import VehicleEnergySpec, estimate_max_range_km


def vehicle_model_to_spec(
    vehicle: Vehicle,
    *,
    current_level_override: float | None = None,
    reserve_pct_override: float | None = None,
) -> VehicleEnergySpec:
    profile = vehicle.energy_profile
    level = (
        min(vehicle.capacity, current_level_override)
        if current_level_override is not None
        else vehicle.current_level
    )
    reserve_pct = (
        reserve_pct_override
        if reserve_pct_override is not None
        else vehicle.reserve_threshold_pct
    )
    return VehicleEnergySpec(
        category=vehicle.category,
        powertrain=vehicle.powertrain,
        capacity=vehicle.capacity,
        current_level=level,
        efficiency_value=vehicle.efficiency_value,
        reserve_threshold_pct=reserve_pct,
        ev_connectors=list(vehicle.ev_connectors or []),
        compatible_fuels=list(vehicle.compatible_fuels or []),
        max_charging_kw=vehicle.max_charging_kw,
        city_factor=profile.city_factor if profile else 1.05,
        highway_factor=profile.highway_factor if profile else 0.94,
        traffic_factor_multiplier=profile.traffic_factor_multiplier if profile else 0.25,
        gradient_uphill_factor=profile.gradient_uphill_factor if profile else 0.08,
        regen_efficiency=profile.regen_efficiency if profile else 0.0,
        aux_load_kw=profile.aux_load_kw if profile else 0.0,
    )


def inline_vehicle_to_spec(
    vehicle: VehicleCreate,
    *,
    current_level_override: float | None = None,
    reserve_pct_override: float | None = None,
) -> VehicleEnergySpec:
    prof = vehicle.energy_profile
    level = (
        min(vehicle.capacity, current_level_override)
        if current_level_override is not None
        else vehicle.current_level
    )
    reserve_pct = (
        reserve_pct_override
        if reserve_pct_override is not None
        else vehicle.reserve_threshold_pct
    )
    return VehicleEnergySpec(
        category=vehicle.category,
        powertrain=vehicle.powertrain,
        capacity=vehicle.capacity,
        current_level=level,
        efficiency_value=vehicle.efficiency_value,
        reserve_threshold_pct=reserve_pct,
        ev_connectors=list(vehicle.ev_connectors),
        compatible_fuels=list(vehicle.compatible_fuels),
        max_charging_kw=vehicle.max_charging_kw,
        city_factor=prof.city_factor if prof else 1.05,
        highway_factor=prof.highway_factor if prof else 0.94,
        traffic_factor_multiplier=prof.traffic_factor_multiplier if prof else 0.25,
        gradient_uphill_factor=prof.gradient_uphill_factor if prof else 0.08,
        regen_efficiency=prof.regen_efficiency if prof else 0.0,
        aux_load_kw=prof.aux_load_kw if prof else 0.0,
    )


def vehicle_to_response(vehicle: Vehicle) -> VehicleResponse:
    spec = vehicle_model_to_spec(vehicle)
    rng = estimate_max_range_km(spec)
    profile_dict = None
    if vehicle.energy_profile is not None:
        p = vehicle.energy_profile
        profile_dict = {
            "city_factor": p.city_factor,
            "highway_factor": p.highway_factor,
            "traffic_factor_multiplier": p.traffic_factor_multiplier,
            "gradient_uphill_factor": p.gradient_uphill_factor,
            "regen_efficiency": p.regen_efficiency,
            "aux_load_kw": p.aux_load_kw,
        }
    return VehicleResponse(
        id=vehicle.id,
        user_id=vehicle.user_id,
        nickname=vehicle.nickname,
        category=vehicle.category,  # type: ignore[arg-type]
        powertrain=vehicle.powertrain,  # type: ignore[arg-type]
        manufacturer=vehicle.manufacturer,
        model_name=vehicle.model_name,
        fuel_type=vehicle.fuel_type,
        battery_type=vehicle.battery_type,
        capacity=vehicle.capacity,
        current_level=vehicle.current_level,
        efficiency_value=vehicle.efficiency_value,
        efficiency_unit=vehicle.efficiency_unit,
        reserve_threshold_pct=vehicle.reserve_threshold_pct,
        ev_connectors=list(vehicle.ev_connectors or []),
        compatible_fuels=list(vehicle.compatible_fuels or []),
        max_charging_kw=vehicle.max_charging_kw,
        is_default=vehicle.is_default,
        range_summary=VehicleRangeSummary(**rng),  # type: ignore[arg-type]
        energy_profile=profile_dict,
        created_at=vehicle.created_at,
        updated_at=vehicle.updated_at,
    )


async def ensure_user_exists(
    session: AsyncSession,
    user_id: UUID,
    email: str | None = None,
) -> User:
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(id=user_id, email=email or f"{user_id}@users.skiptraffic.local")
        session.add(user)
        await session.flush()
    return user


class VehicleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_vehicle(self, user_id: UUID, email: str | None, data: VehicleCreate) -> Vehicle:
        await ensure_user_exists(self.session, user_id, email)
        vehicle = Vehicle(
            user_id=user_id,
            nickname=data.nickname,
            category=data.category,
            powertrain=data.powertrain,
            manufacturer=data.manufacturer,
            model_name=data.model_name,
            fuel_type=data.fuel_type,
            battery_type=data.battery_type,
            capacity=data.capacity,
            current_level=data.current_level,
            efficiency_value=data.efficiency_value,
            efficiency_unit=data.efficiency_unit or ("kWh/km" if data.powertrain == "electric" else "km/L"),
            reserve_threshold_pct=data.reserve_threshold_pct,
            ev_connectors=data.ev_connectors,
            compatible_fuels=data.compatible_fuels,
            max_charging_kw=data.max_charging_kw,
            is_default=data.is_default,
        )
        prof = data.energy_profile
        vehicle.energy_profile = VehicleEnergyProfile(
            city_factor=prof.city_factor if prof else 1.08,
            highway_factor=prof.highway_factor if prof else 0.92,
            traffic_factor_multiplier=prof.traffic_factor_multiplier if prof else 0.25,
            gradient_uphill_factor=prof.gradient_uphill_factor if prof else 0.08,
            regen_efficiency=prof.regen_efficiency if prof else (0.15 if data.powertrain == "electric" else 0.0),
            aux_load_kw=prof.aux_load_kw if prof else (0.8 if data.category == "electric_car" else 0.0),
        )
        self.session.add(vehicle)
        await self.session.commit()
        return await self.get_vehicle(user_id, vehicle.id)

    async def list_vehicles(self, user_id: UUID) -> list[Vehicle]:
        result = await self.session.execute(
            select(Vehicle)
            .where(Vehicle.user_id == user_id)
            .options(selectinload(Vehicle.energy_profile))
            .order_by(Vehicle.is_default.desc(), Vehicle.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_vehicle(self, user_id: UUID, vehicle_id: UUID) -> Vehicle:
        result = await self.session.execute(
            select(Vehicle)
            .where(Vehicle.id == vehicle_id, Vehicle.user_id == user_id)
            .options(selectinload(Vehicle.energy_profile))
        )
        vehicle = result.scalar_one_or_none()
        if vehicle is None:
            raise NotFoundError(f"Vehicle {vehicle_id} not found", code="vehicle_not_found")
        return vehicle

    async def update_vehicle(
        self,
        user_id: UUID,
        vehicle_id: UUID,
        data: VehicleUpdate,
    ) -> Vehicle:
        vehicle = await self.get_vehicle(user_id, vehicle_id)
        payload = data.model_dump(exclude_unset=True, exclude={"energy_profile"})
        if "current_level" in payload and payload["current_level"] > vehicle.capacity:
            raise ValueError("current_level cannot exceed vehicle capacity")
        for key, value in payload.items():
            setattr(vehicle, key, value)
        if data.energy_profile is not None:
            if vehicle.energy_profile is None:
                vehicle.energy_profile = VehicleEnergyProfile(vehicle_id=vehicle.id)
            for key, value in data.energy_profile.model_dump().items():
                setattr(vehicle.energy_profile, key, value)
        await self.session.commit()
        return await self.get_vehicle(user_id, vehicle.id)

    async def delete_vehicle(self, user_id: UUID, vehicle_id: UUID) -> None:
        vehicle = await self.get_vehicle(user_id, vehicle_id)
        await self.session.delete(vehicle)
        await self.session.commit()
