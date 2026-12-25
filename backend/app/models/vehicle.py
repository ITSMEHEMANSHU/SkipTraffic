from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    Float,
    ForeignKey,
    Index,
    JSON,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Vehicle(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-owned vehicle supporting petrol and EV two-wheelers, cars, and future categories."""

    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_vehicles_capacity_positive"),
        CheckConstraint(
            "current_level >= 0 AND current_level <= capacity",
            name="ck_vehicles_current_level_bounds",
        ),
        CheckConstraint(
            "reserve_threshold_pct >= 0 AND reserve_threshold_pct <= 50",
            name="ck_vehicles_reserve_pct_bounds",
        ),
        Index("ix_vehicles_user_category", "user_id", "category"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    nickname: Mapped[str | None] = mapped_column(String(100), nullable=True)
    category: Mapped[str] = mapped_column(
        Enum(
            "petrol_two_wheeler",
            "electric_two_wheeler",
            "petrol_car",
            "diesel_car",
            "electric_car",
            "other",
            name="vehicle_category_enum",
        ),
        nullable=False,
    )
    powertrain: Mapped[str] = mapped_column(
        Enum("petrol", "diesel", "electric", name="powertrain_enum"),
        nullable=False,
    )
    manufacturer: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    fuel_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    battery_type: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Litres for petrol, kWh for electric
    capacity: Mapped[float] = mapped_column(Float, nullable=False)
    current_level: Mapped[float] = mapped_column(Float, nullable=False)

    # km/L for petrol, kWh/km for electric
    efficiency_value: Mapped[float] = mapped_column(Float, nullable=False)
    efficiency_unit: Mapped[str] = mapped_column(String(20), nullable=False)

    reserve_threshold_pct: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    ev_connectors: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    compatible_fuels: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    max_charging_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user = relationship("User", back_populates="vehicles")
    energy_profile = relationship(
        "VehicleEnergyProfile",
        back_populates="vehicle",
        uselist=False,
        cascade="all, delete-orphan",
    )
    trips = relationship("Trip", back_populates="vehicle")


class VehicleEnergyProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Detailed calibration & speed/traffic adjustment coefficients for a vehicle."""

    __tablename__ = "vehicle_energy_profiles"

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    city_factor: Mapped[float] = mapped_column(Float, default=1.08, nullable=False)
    highway_factor: Mapped[float] = mapped_column(Float, default=0.92, nullable=False)
    traffic_factor_multiplier: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    gradient_uphill_factor: Mapped[float] = mapped_column(Float, default=0.08, nullable=False)
    regen_efficiency: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    aux_load_kw: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    calibration_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    vehicle = relationship("Vehicle", back_populates="energy_profile")
