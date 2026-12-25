"""Initial SkipTraffic PostGIS schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-25
"""
from __future__ import annotations

from typing import Sequence, Union

import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Ensure PostGIS extension is enabled (required on Supabase PostgreSQL)
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    vehicle_category_enum = postgresql.ENUM(
        "petrol_two_wheeler",
        "electric_two_wheeler",
        "petrol_car",
        "electric_car",
        "other",
        name="vehicle_category_enum",
        create_type=False,
    )
    powertrain_enum = postgresql.ENUM("petrol", "electric", name="powertrain_enum", create_type=False)
    station_type_enum = postgresql.ENUM("petrol", "ev", "mixed", name="station_type_enum", create_type=False)
    station_verification_enum = postgresql.ENUM(
        "mapped",
        "verified",
        "availability_confirmed",
        "unknown_availability",
        name="station_verification_enum",
        create_type=False,
    )
    station_availability_enum = postgresql.ENUM(
        "available",
        "busy",
        "offline",
        "unknown",
        name="station_availability_enum",
        create_type=False,
    )
    trip_status_enum = postgresql.ENUM(
        "planned", "active", "completed", "cancelled", name="trip_status_enum", create_type=False
    )
    feasibility_enum = postgresql.ENUM(
        "feasible", "feasible_with_stops", "infeasible", name="feasibility_enum", create_type=False
    )
    trip_stop_status_enum = postgresql.ENUM(
        "planned", "arrived", "completed", "skipped", name="trip_stop_status_enum", create_type=False
    )
    reroute_reason_enum = postgresql.ENUM(
        "deviation", "traffic", "energy_shortfall", "manual", name="reroute_reason_enum", create_type=False
    )

    for enum in (
        vehicle_category_enum,
        powertrain_enum,
        station_type_enum,
        station_verification_enum,
        station_availability_enum,
        trip_status_enum,
        feasibility_enum,
        trip_stop_status_enum,
        reroute_reason_enum,
    ):
        enum.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("full_name", sa.String(150), nullable=True),
        sa.Column("phone_number", sa.String(30), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("preferred_city", sa.String(80), nullable=False, server_default="Pune"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "vehicles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nickname", sa.String(100), nullable=True),
        sa.Column("category", vehicle_category_enum, nullable=False),
        sa.Column("powertrain", powertrain_enum, nullable=False),
        sa.Column("manufacturer", sa.String(100), nullable=False),
        sa.Column("model_name", sa.String(120), nullable=False),
        sa.Column("fuel_type", sa.String(50), nullable=True),
        sa.Column("battery_type", sa.String(50), nullable=True),
        sa.Column("capacity", sa.Float(), nullable=False),
        sa.Column("current_level", sa.Float(), nullable=False),
        sa.Column("efficiency_value", sa.Float(), nullable=False),
        sa.Column("efficiency_unit", sa.String(20), nullable=False),
        sa.Column("reserve_threshold_pct", sa.Float(), nullable=False, server_default="15.0"),
        sa.Column("ev_connectors", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("compatible_fuels", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("max_charging_kw", sa.Float(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("capacity > 0", name="ck_vehicles_capacity_positive"),
        sa.CheckConstraint("current_level >= 0 AND current_level <= capacity", name="ck_vehicles_current_level_bounds"),
        sa.CheckConstraint("reserve_threshold_pct >= 0 AND reserve_threshold_pct <= 50", name="ck_vehicles_reserve_pct_bounds"),
    )
    op.create_index("ix_vehicles_user_id", "vehicles", ["user_id"])
    op.create_index("ix_vehicles_user_category", "vehicles", ["user_id", "category"])

    op.create_table(
        "vehicle_energy_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("city_factor", sa.Float(), nullable=False, server_default="1.08"),
        sa.Column("highway_factor", sa.Float(), nullable=False, server_default="0.92"),
        sa.Column("traffic_factor_multiplier", sa.Float(), nullable=False, server_default="0.25"),
        sa.Column("gradient_uphill_factor", sa.Float(), nullable=False, server_default="0.08"),
        sa.Column("regen_efficiency", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("aux_load_kw", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("calibration_metadata", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "stations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("source", sa.String(40), nullable=False, server_default="osm_overpass"),
        sa.Column("external_id", sa.String(120), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("brand", sa.String(120), nullable=True),
        sa.Column("operator", sa.String(120), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("station_type", station_type_enum, nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("verification_status", station_verification_enum, nullable=False, server_default="mapped"),
        sa.Column("availability_status", station_availability_enum, nullable=False, server_default="unknown"),
        sa.Column("opening_hours", sa.String(200), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_tags", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("source", "external_id", name="uq_stations_source_external_id"),
    )
    op.create_index("ix_stations_location_gist", "stations", ["location"], postgresql_using="gist")
    op.create_index("ix_stations_type_verification", "stations", ["station_type", "verification_status"])

    op.create_table(
        "station_connectors",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connector_type", sa.String(60), nullable=False),
        sa.Column("power_kw", sa.Float(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("current_type", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_station_connectors_station_id", "station_connectors", ["station_id"])

    op.create_table(
        "station_fuel_types",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fuel_type", sa.String(50), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_station_fuel_types_station_id", "station_fuel_types", ["station_id"])

    op.create_table(
        "traffic_observations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("source", sa.String(40), nullable=False, server_default="tomtom"),
        sa.Column("corridor_key", sa.String(120), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("current_speed_kmh", sa.Float(), nullable=False),
        sa.Column("free_flow_speed_kmh", sa.Float(), nullable=False),
        sa.Column("congestion_ratio", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("road_closure", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_metadata", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_traffic_obs_corridor_key", "traffic_observations", ["corridor_key"])
    op.create_index("ix_traffic_obs_location_gist", "traffic_observations", ["location"], postgresql_using="gist")
    op.create_index("ix_traffic_obs_observed_at", "traffic_observations", ["observed_at"])

    op.create_table(
        "trips",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", trip_status_enum, nullable=False, server_default="active"),
        sa.Column("origin_lat", sa.Float(), nullable=False),
        sa.Column("origin_lon", sa.Float(), nullable=False),
        sa.Column("origin_label", sa.String(255), nullable=True),
        sa.Column("origin_geom", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("destination_lat", sa.Float(), nullable=False),
        sa.Column("destination_lon", sa.Float(), nullable=False),
        sa.Column("destination_label", sa.String(255), nullable=True),
        sa.Column("destination_geom", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("route_preference", sa.String(30), nullable=False, server_default="energy_efficient"),
        sa.Column("starting_energy_level", sa.Float(), nullable=False),
        sa.Column("ending_energy_level", sa.Float(), nullable=True),
        sa.Column("estimated_energy_consumed", sa.Float(), nullable=False),
        sa.Column("actual_energy_consumed", sa.Float(), nullable=True),
        sa.Column("estimated_distance_km", sa.Float(), nullable=False),
        sa.Column("actual_distance_km", sa.Float(), nullable=True),
        sa.Column("estimated_duration_s", sa.Float(), nullable=False),
        sa.Column("actual_duration_s", sa.Float(), nullable=True),
        sa.Column("energy_unit", sa.String(10), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_metadata", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_trips_user_id", "trips", ["user_id"])
    op.create_index("ix_trips_vehicle_id", "trips", ["vehicle_id"])
    op.create_index("ix_trips_user_status", "trips", ["user_id", "status"])
    op.create_index("ix_trips_origin_gist", "trips", ["origin_geom"], postgresql_using="gist")
    op.create_index("ix_trips_destination_gist", "trips", ["destination_geom"], postgresql_using="gist")

    op.create_table(
        "routes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("trips.id", ondelete="CASCADE"), nullable=True),
        sa.Column("route_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("preference", sa.String(30), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=False),
        sa.Column("traffic_adjusted_duration_s", sa.Float(), nullable=True),
        sa.Column("estimated_energy", sa.Float(), nullable=False),
        sa.Column("energy_unit", sa.String(10), nullable=False),
        sa.Column("remaining_energy", sa.Float(), nullable=False),
        sa.Column("feasibility_status", feasibility_enum, nullable=False),
        sa.Column("estimation_method", sa.String(60), nullable=False),
        sa.Column("traffic_status", sa.String(40), nullable=False, server_default="unavailable"),
        sa.Column("encoded_polyline", sa.Text(), nullable=True),
        sa.Column("geometry", geoalchemy2.Geography(geometry_type="LINESTRING", srid=4326, spatial_index=False), nullable=True),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("assumptions", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_routes_trip_id", "routes", ["trip_id"])
    op.create_index("ix_routes_geometry_gist", "routes", ["geometry"], postgresql_using="gist")

    op.create_table(
        "route_segments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("route_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("routes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence_order", sa.Integer(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=False),
        sa.Column("road_class", sa.String(40), nullable=True),
        sa.Column("avg_speed_kmh", sa.Float(), nullable=True),
        sa.Column("traffic_ratio", sa.Float(), nullable=True),
        sa.Column("gradient_pct", sa.Float(), nullable=True),
        sa.Column("estimated_energy", sa.Float(), nullable=False),
        sa.Column("cumulative_energy", sa.Float(), nullable=False),
        sa.Column("instruction", sa.String(300), nullable=True),
    )
    op.create_index("ix_route_segments_route_id", "route_segments", ["route_id"])

    op.create_table(
        "trip_stops",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sequence_order", sa.Integer(), nullable=False),
        sa.Column("station_name", sa.String(200), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("detour_distance_km", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("detour_duration_s", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("replenish_amount", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("replenish_duration_s", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", trip_stop_status_enum, nullable=False, server_default="planned"),
        sa.Column("energy_on_arrival", sa.Float(), nullable=True),
        sa.Column("energy_on_departure", sa.Float(), nullable=True),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("departed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_trip_stops_trip_id", "trip_stops", ["trip_id"])

    op.create_table(
        "energy_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("distance_km_from_start", sa.Float(), nullable=False),
        sa.Column("estimated_energy_used", sa.Float(), nullable=False),
        sa.Column("actual_energy_used", sa.Float(), nullable=True),
        sa.Column("remaining_energy", sa.Float(), nullable=False),
        sa.Column("energy_unit", sa.String(10), nullable=False),
        sa.Column("model_version", sa.String(60), nullable=True),
        sa.Column("features_snapshot", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_energy_records_trip_id", "energy_records", ["trip_id"])

    op.create_table(
        "reroute_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reason", reroute_reason_enum, nullable=False),
        sa.Column("deviation_distance_m", sa.Float(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("previous_route_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("new_route_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("stops_reevaluated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("details", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_reroute_events_trip_id", "reroute_events", ["trip_id"])


def downgrade() -> None:
    op.drop_table("reroute_events")
    op.drop_table("energy_records")
    op.drop_table("trip_stops")
    op.drop_table("route_segments")
    op.drop_table("routes")
    op.drop_table("trips")
    op.drop_table("traffic_observations")
    op.drop_table("station_fuel_types")
    op.drop_table("station_connectors")
    op.drop_table("stations")
    op.drop_table("vehicle_energy_profiles")
    op.drop_table("vehicles")
    op.drop_table("users")

    for name in (
        "reroute_reason_enum",
        "trip_stop_status_enum",
        "feasibility_enum",
        "trip_status_enum",
        "station_availability_enum",
        "station_verification_enum",
        "station_type_enum",
        "powertrain_enum",
        "vehicle_category_enum",
    ):
        op.execute(f"DROP TYPE IF EXISTS {name};")
