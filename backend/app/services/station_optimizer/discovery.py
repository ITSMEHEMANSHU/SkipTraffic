from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.integrations.overpass.client import DiscoveredStation, OverpassClient
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.valhalla.polyline import haversine_km
from app.models.station import Station, StationConnector, StationFuelType
from app.schemas.station import StationConnectorSchema, StationSchema, StationSearchResponse

logger = logging.getLogger(__name__)


def bbox_from_center(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    dlat = radius_km / 111.32
    cos_lat = max(0.2, math.cos(math.radians(lat)))
    dlon = radius_km / (111.32 * cos_lat)
    return (lat - dlat, lon - dlon, lat + dlat, lon + dlon)


def discovered_to_schema(
    station: DiscoveredStation,
    center_lat: float | None = None,
    center_lon: float | None = None,
) -> StationSchema:
    dist = None
    if center_lat is not None and center_lon is not None:
        dist = round(haversine_km(center_lat, center_lon, station.latitude, station.longitude), 3)
    return StationSchema(
        external_id=station.external_id,
        source=station.source,
        name=station.name,
        station_type=station.station_type,  # type: ignore[arg-type]
        latitude=station.latitude,
        longitude=station.longitude,
        brand=station.brand,
        operator=station.operator,
        address=station.address,
        opening_hours=station.opening_hours,
        verification_status=station.verification_status,  # type: ignore[arg-type]
        availability_status=station.availability_status,  # type: ignore[arg-type]
        connectors=[
            StationConnectorSchema(
                connector_type=c.connector_type,
                power_kw=c.power_kw,
                quantity=c.quantity,
                current_type=c.current_type,
            )
            for c in station.connectors
        ],
        fuel_types=list(station.fuel_types),
        distance_from_point_km=dist,
        fetched_at=station.fetched_at,
        availability_disclaimer=(
            "Live availability confirmed."
            if station.verification_status == "availability_confirmed"
            else "OSM-mapped station; live fuel/charger availability is not confirmed."
        ),
    )


def filter_compatible_stations(
    stations: list[StationSchema],
    *,
    powertrain: str | None = None,
    required_connectors: list[str] | None = None,
    required_fuels: list[str] | None = None,
) -> list[StationSchema]:
    """Filter candidate stations by powertrain and connector/fuel compatibility."""
    norm_conns = {c.lower().strip() for c in (required_connectors or []) if c.strip()}
    norm_fuels = {f.lower().strip() for f in (required_fuels or []) if f.strip()}

    compatible: list[StationSchema] = []
    for st in stations:
        if powertrain == "electric" and st.station_type not in ("ev", "mixed"):
            continue
        if powertrain in ("petrol", "diesel") and st.station_type not in ("petrol", "mixed"):
            continue

        if powertrain == "electric" and norm_conns:
            st_conns = {c.connector_type.lower().strip() for c in st.connectors}
            # If OSM station lacks socket tags, keep only if unknown (explicitly marked in disclaimer)
            if st_conns and st_conns.isdisjoint(norm_conns):
                continue

        if powertrain in ("petrol", "diesel") and norm_fuels:
            st_fuels = {f.lower().strip() for f in st.fuel_types}
            if st_fuels and st_fuels.isdisjoint(norm_fuels):
                continue

        compatible.append(st)
    return compatible


class StationDiscoveryService:
    """Discovers fuel/EV stations via Overpass, caches in Redis, and persists to PostGIS."""

    def __init__(
        self,
        overpass_client: OverpassClient | None = None,
        redis_client: UpstashRedisClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.overpass = overpass_client or OverpassClient(self.settings)
        self.redis = redis_client or UpstashRedisClient(self.settings)

    async def search(
        self,
        *,
        center_lat: float,
        center_lon: float,
        radius_km: float = 5.0,
        station_type: str = "all",
        required_connectors: list[str] | None = None,
        required_fuels: list[str] | None = None,
        session: AsyncSession | None = None,
        persist: bool = True,
    ) -> StationSearchResponse:
        cache_key = (
            f"stations:{station_type}:{round(center_lat, 2)}:{round(center_lon, 2)}:{round(radius_km, 1)}"
        )
        cached = await self.redis.get_json(cache_key)
        cache_hit = False
        source = "osm_overpass"
        freshness = "fresh"
        fetched_at: datetime | None = None
        stations: list[StationSchema] = []

        if isinstance(cached, dict) and isinstance(cached.get("stations"), list):
            cache_hit = True
            source = "redis_cache"
            freshness = "cached"
            fetched_at_str = cached.get("fetched_at")
            fetched_at = datetime.fromisoformat(fetched_at_str) if fetched_at_str else None
            stations = [StationSchema(**item) for item in cached["stations"]]
        else:
            min_lat, min_lon, max_lat, max_lon = bbox_from_center(center_lat, center_lon, radius_km)
            discovered = await self.overpass.discover_stations(
                min_lat, min_lon, max_lat, max_lon, station_type=station_type
            )
            fetched_at = datetime.now(timezone.utc)
            stations = [
                discovered_to_schema(st, center_lat=center_lat, center_lon=center_lon)
                for st in discovered
            ]
            # Filter strictly by radius
            stations = [
                s for s in stations if s.distance_from_point_km is None or s.distance_from_point_km <= radius_km
            ]
            stations.sort(key=lambda s: s.distance_from_point_km or 9999.0)

            if persist and session is not None and discovered:
                await self._upsert_stations(session, discovered)

            await self.redis.set_json(
                cache_key,
                {
                    "fetched_at": fetched_at.isoformat(),
                    "stations": [s.model_dump(mode="json") for s in stations],
                },
                ttl_seconds=self.settings.redis_station_ttl_seconds,
            )

        powertrain = "electric" if station_type == "ev" else ("petrol" if station_type == "petrol" else None)
        filtered = filter_compatible_stations(
            stations,
            powertrain=powertrain,
            required_connectors=required_connectors,
            required_fuels=required_fuels,
        )

        return StationSearchResponse(
            stations=filtered,
            count=len(filtered),
            source=source,
            cache_hit=cache_hit,
            freshness_status=freshness,
            fetched_at=fetched_at,
        )

    async def query_from_postgis(
        self,
        *,
        session: AsyncSession,
        center_lat: float,
        center_lon: float,
        radius_km: float = 6.0,
        station_type: str = "all",
        required_connectors: list[str] | None = None,
        required_fuels: list[str] | None = None,
        limit: int = 100,
    ) -> list[StationSchema]:
        """Query imported stations directly from PostGIS using ST_DWithin/ST_Distance.

        Used during route planning so route requests never call the Overpass API.
        """
        center_geog = func.ST_SetSRID(func.ST_MakePoint(center_lon, center_lat), 4326)
        distance_expr = func.ST_Distance(Station.location, center_geog, True)

        stmt = (
            select(Station, distance_expr.label("distance_m"))
            .options(selectinload(Station.connectors), selectinload(Station.fuel_types))
            .where(func.ST_DWithin(Station.location, center_geog, radius_km * 1000.0, True))
        )
        if station_type == "ev":
            stmt = stmt.where(Station.station_type.in_(("ev", "mixed")))
        elif station_type == "petrol":
            stmt = stmt.where(Station.station_type.in_(("petrol", "mixed")))
        elif station_type == "mixed":
            stmt = stmt.where(Station.station_type == "mixed")

        stmt = stmt.order_by(distance_expr.asc()).limit(limit)
        result = await session.execute(stmt)
        rows = result.all()

        stations: list[StationSchema] = []
        for st, dist_m in rows:
            stations.append(
                StationSchema(
                    id=st.id,
                    external_id=st.external_id,
                    source=st.source,
                    name=st.name,
                    station_type=st.station_type,  # type: ignore[arg-type]
                    latitude=st.latitude,
                    longitude=st.longitude,
                    brand=st.brand,
                    operator=st.operator,
                    address=st.address,
                    opening_hours=st.opening_hours,
                    verification_status=st.verification_status,  # type: ignore[arg-type]
                    availability_status=st.availability_status,  # type: ignore[arg-type]
                    connectors=[
                        StationConnectorSchema(
                            connector_type=c.connector_type,
                            power_kw=c.power_kw,
                            quantity=c.quantity,
                            current_type=c.current_type,
                        )
                        for c in st.connectors
                    ],
                    fuel_types=[f.fuel_type for f in st.fuel_types],
                    distance_from_point_km=round(float(dist_m) / 1000.0, 3) if dist_m is not None else None,
                    last_verified_at=st.last_verified_at,
                    fetched_at=st.fetched_at,
                    availability_disclaimer=(
                        "Live availability confirmed."
                        if st.verification_status == "availability_confirmed"
                        else (
                            "Verified station metadata; live availability not confirmed."
                            if st.verification_status == "verified"
                            else "OSM-mapped station; live fuel/charger availability is not confirmed."
                        )
                    ),
                )
            )

        powertrain = "electric" if station_type == "ev" else ("petrol" if station_type == "petrol" else None)
        return filter_compatible_stations(
            stations,
            powertrain=powertrain,
            required_connectors=required_connectors,
            required_fuels=required_fuels,
        )

    async def query_corridor_stations(
        self,
        *,
        center_lat: float,
        center_lon: float,
        radius_km: float = 6.0,
        station_type: str = "all",
        required_connectors: list[str] | None = None,
        required_fuels: list[str] | None = None,
        session: AsyncSession | None = None,
    ) -> list[StationSchema]:
        """Return candidate corridor stations from PostGIS ONLY (never calls Overpass)."""
        if session is None:
            logger.info("Skipping corridor station lookup: PostGIS session unavailable.")
            return []
        return await self.query_from_postgis(
            session=session,
            center_lat=center_lat,
            center_lon=center_lon,
            radius_km=radius_km,
            station_type=station_type,
            required_connectors=required_connectors,
            required_fuels=required_fuels,
        )

    async def upsert_stations(
        self,
        session: AsyncSession,
        discovered: list[DiscoveredStation],
    ) -> int:
        """Public helper used by the one-time Overpass -> PostGIS import script."""
        return await self._upsert_stations(session, discovered)

    async def _upsert_stations(
        self,
        session: AsyncSession,
        discovered: list[DiscoveredStation],
    ) -> int:
        upserted = 0
        try:
            for ds in discovered:
                result = await session.execute(
                    select(Station)
                    .where(Station.source == ds.source, Station.external_id == ds.external_id)
                    .options(selectinload(Station.connectors), selectinload(Station.fuel_types))
                )
                existing = result.scalar_one_or_none()
                point_wkt = f"SRID=4326;POINT({ds.longitude} {ds.latitude})"
                if existing is None:
                    st = Station(
                        source=ds.source,
                        external_id=ds.external_id,
                        name=ds.name,
                        brand=ds.brand,
                        operator=ds.operator,
                        address=ds.address,
                        station_type=ds.station_type,
                        latitude=ds.latitude,
                        longitude=ds.longitude,
                        location=point_wkt,
                        verification_status=ds.verification_status,
                        availability_status=ds.availability_status,
                        opening_hours=ds.opening_hours,
                        fetched_at=ds.fetched_at,
                        raw_tags=ds.raw_tags,
                    )
                    for c in ds.connectors:
                        st.connectors.append(
                            StationConnector(
                                connector_type=c.connector_type,
                                power_kw=c.power_kw,
                                quantity=c.quantity,
                                current_type=c.current_type,
                            )
                        )
                    for f in ds.fuel_types:
                        st.fuel_types.append(StationFuelType(fuel_type=f, is_available=None))
                    session.add(st)
                else:
                    existing.name = ds.name
                    existing.brand = ds.brand
                    existing.operator = ds.operator
                    existing.address = ds.address
                    existing.opening_hours = ds.opening_hours
                    existing.fetched_at = ds.fetched_at
                    existing.raw_tags = ds.raw_tags
                    # Preserve verified status when re-importing OSM metadata
                    if ds.verification_status == "verified":
                        existing.verification_status = "verified"
                upserted += 1
            await session.commit()
            return upserted
        except Exception as exc:
            await session.rollback()
            logger.warning("Failed to persist discovered stations to database: %s", exc)
            return 0
