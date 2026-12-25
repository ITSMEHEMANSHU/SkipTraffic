from __future__ import annotations

from datetime import datetime
from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import DateTime, Float, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin, utc_now


class TrafficObservation(UUIDPrimaryKeyMixin, Base):
    """Cached persistent traffic observation mapped to a road coordinate / corridor."""

    __tablename__ = "traffic_observations"
    __table_args__ = (
        Index("ix_traffic_obs_location_gist", "location", postgresql_using="gist"),
        Index("ix_traffic_obs_observed_at", "observed_at"),
    )

    source: Mapped[str] = mapped_column(String(40), default="tomtom", nullable=False)
    corridor_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    current_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    free_flow_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    congestion_ratio: Mapped[float] = mapped_column(Float, nullable=False)  # current / free_flow
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    road_closure: Mapped[bool] = mapped_column(default=False, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
