from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Station(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Refuelling or EV charging station discovered from OSM/Overpass or verified sources."""

    __tablename__ = "stations"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_stations_source_external_id"),
        Index("ix_stations_location_gist", "location", postgresql_using="gist"),
        Index("ix_stations_type_verification", "station_type", "verification_status"),
    )

    source: Mapped[str] = mapped_column(String(40), default="osm_overpass", nullable=False)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(120), nullable=True)
    operator: Mapped[str | None] = mapped_column(String(120), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    station_type: Mapped[str] = mapped_column(
        Enum("petrol", "ev", "mixed", name="station_type_enum"),
        nullable=False,
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    verification_status: Mapped[str] = mapped_column(
        Enum(
            "mapped",
            "verified",
            "availability_confirmed",
            "unknown_availability",
            name="station_verification_enum",
        ),
        default="mapped",
        nullable=False,
    )
    availability_status: Mapped[str] = mapped_column(
        Enum(
            "available",
            "busy",
            "offline",
            "unknown",
            name="station_availability_enum",
        ),
        default="unknown",
        nullable=False,
    )
    opening_hours: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_tags: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    connectors = relationship(
        "StationConnector",
        back_populates="station",
        cascade="all, delete-orphan",
    )
    fuel_types = relationship(
        "StationFuelType",
        back_populates="station",
        cascade="all, delete-orphan",
    )


class StationConnector(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "station_connectors"

    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connector_type: Mapped[str] = mapped_column(String(60), nullable=False)
    power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    current_type: Mapped[str | None] = mapped_column(String(20), nullable=True)  # AC / DC

    station = relationship("Station", back_populates="connectors")


class StationFuelType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "station_fuel_types"

    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fuel_type: Mapped[str] = mapped_column(String(50), nullable=False)
    is_available: Mapped[bool | None] = mapped_column(nullable=True)  # None = unknown

    station = relationship("Station", back_populates="fuel_types")
