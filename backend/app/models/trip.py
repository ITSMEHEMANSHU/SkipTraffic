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
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class Trip(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "trips"
    __table_args__ = (
        Index("ix_trips_user_status", "user_id", "status"),
        Index("ix_trips_origin_gist", "origin_geom", postgresql_using="gist"),
        Index("ix_trips_destination_gist", "destination_geom", postgresql_using="gist"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        Enum("planned", "active", "completed", "cancelled", name="trip_status_enum"),
        default="active",
        nullable=False,
    )
    origin_lat: Mapped[float] = mapped_column(Float, nullable=False)
    origin_lon: Mapped[float] = mapped_column(Float, nullable=False)
    origin_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    origin_geom: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    destination_lat: Mapped[float] = mapped_column(Float, nullable=False)
    destination_lon: Mapped[float] = mapped_column(Float, nullable=False)
    destination_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    destination_geom: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )

    route_preference: Mapped[str] = mapped_column(String(30), default="energy_efficient", nullable=False)
    starting_energy_level: Mapped[float] = mapped_column(Float, nullable=False)
    ending_energy_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_energy_consumed: Mapped[float] = mapped_column(Float, nullable=False)
    actual_energy_consumed: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    actual_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    actual_duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    energy_unit: Mapped[str] = mapped_column(String(10), nullable=False)  # L or kWh

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    user = relationship("User", back_populates="trips")
    vehicle = relationship("Vehicle", back_populates="trips")
    routes = relationship("Route", back_populates="trip", cascade="all, delete-orphan")
    stops = relationship("TripStop", back_populates="trip", cascade="all, delete-orphan")
    energy_records = relationship("EnergyRecord", back_populates="trip", cascade="all, delete-orphan")
    reroute_events = relationship("RerouteEvent", back_populates="trip", cascade="all, delete-orphan")


class Route(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "routes"
    __table_args__ = (
        Index("ix_routes_geometry_gist", "geometry", postgresql_using="gist"),
    )

    trip_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("trips.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    route_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    preference: Mapped[str] = mapped_column(String(30), nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    traffic_adjusted_duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_energy: Mapped[float] = mapped_column(Float, nullable=False)
    energy_unit: Mapped[str] = mapped_column(String(10), nullable=False)
    remaining_energy: Mapped[float] = mapped_column(Float, nullable=False)
    feasibility_status: Mapped[str] = mapped_column(
        Enum("feasible", "feasible_with_stops", "infeasible", name="feasibility_enum"),
        nullable=False,
    )
    estimation_method: Mapped[str] = mapped_column(String(60), nullable=False)
    traffic_status: Mapped[str] = mapped_column(String(40), default="unavailable", nullable=False)
    encoded_polyline: Mapped[str | None] = mapped_column(Text, nullable=True)
    geometry: Mapped[Any | None] = mapped_column(
        Geography(geometry_type="LINESTRING", srid=4326, spatial_index=False),
        nullable=True,
    )
    is_selected: Mapped[bool] = mapped_column(default=False, nullable=False)
    assumptions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    trip = relationship("Trip", back_populates="routes")
    segments = relationship("RouteSegment", back_populates="route", cascade="all, delete-orphan")


class RouteSegment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "route_segments"

    route_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("routes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    road_class: Mapped[str | None] = mapped_column(String(40), nullable=True)
    avg_speed_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    traffic_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    gradient_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_energy: Mapped[float] = mapped_column(Float, nullable=False)
    cumulative_energy: Mapped[float] = mapped_column(Float, nullable=False)
    instruction: Mapped[str | None] = mapped_column(String(300), nullable=True)

    route = relationship("Route", back_populates="segments")


class TripStop(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "trip_stops"

    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("trips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stations.id", ondelete="SET NULL"),
        nullable=True,
    )
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False)
    station_name: Mapped[str] = mapped_column(String(200), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    detour_distance_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    detour_duration_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    replenish_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    replenish_duration_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("planned", "arrived", "completed", "skipped", name="trip_stop_status_enum"),
        default="planned",
        nullable=False,
    )
    energy_on_arrival: Mapped[float | None] = mapped_column(Float, nullable=True)
    energy_on_departure: Mapped[float | None] = mapped_column(Float, nullable=True)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    trip = relationship("Trip", back_populates="stops")


class EnergyRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "energy_records"

    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("trips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    distance_km_from_start: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_energy_used: Mapped[float] = mapped_column(Float, nullable=False)
    actual_energy_used: Mapped[float | None] = mapped_column(Float, nullable=True)
    remaining_energy: Mapped[float] = mapped_column(Float, nullable=False)
    energy_unit: Mapped[str] = mapped_column(String(10), nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(60), nullable=True)
    features_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    trip = relationship("Trip", back_populates="energy_records")


class RerouteEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "reroute_events"

    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("trips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    reason: Mapped[str] = mapped_column(
        Enum("deviation", "traffic", "energy_shortfall", "manual", name="reroute_reason_enum"),
        nullable=False,
    )
    deviation_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    previous_route_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    new_route_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    stops_reevaluated: Mapped[bool] = mapped_column(default=False, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    trip = relationship("Trip", back_populates="reroute_events")
