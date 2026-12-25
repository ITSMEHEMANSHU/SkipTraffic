"""One-time importer: Overpass OSM petrol/EV stations (+ optional hand-checked Pune JSON) -> PostGIS.

Route planning reads stations from PostGIS ONLY, never from Overpass.

Usage (from backend/ venv with DATABASE_URL configured in .env):
    python ../infrastructure/scripts/import_pune_stations.py
    python ../infrastructure/scripts/import_pune_stations.py \
        --verified-json ../infrastructure/scripts/pune_verified_stations.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.core.config import get_settings
from app.core.database import close_database, get_session_factory, init_database
from app.integrations.openchargemap.client import OpenChargeMapClient
from app.integrations.overpass.client import (
    DiscoveredConnector,
    DiscoveredStation,
    OverpassClient,
)
from app.integrations.valhalla.polyline import haversine_km
from app.services.station_optimizer.discovery import StationDiscoveryService


def _station_priority(st: DiscoveredStation) -> tuple[int, int, int]:
    """Higher tuple wins when deduplicating stations within 50 meters."""
    ver_rank = 2 if st.verification_status == "verified" else 1
    src_rank = 2 if st.source == "open_charge_map" else (3 if st.verification_status == "verified" else 1)
    detail_rank = len(st.connectors) + len(st.fuel_types)
    return (ver_rank, src_rank, detail_rank)


def deduplicate_stations(
    stations: list[DiscoveredStation],
    *,
    threshold_m: float = 50.0,
) -> list[DiscoveredStation]:
    """Deduplicate stations of compatible type located within threshold_m meters."""
    kept: list[DiscoveredStation] = []
    threshold_km = threshold_m / 1000.0
    for candidate in stations:
        match_idx: int | None = None
        for idx, existing in enumerate(kept):
            same_bucket = (
                existing.station_type == candidate.station_type
                or existing.station_type == "mixed"
                or candidate.station_type == "mixed"
            )
            if not same_bucket:
                continue
            dist_km = haversine_km(
                existing.latitude, existing.longitude, candidate.latitude, candidate.longitude
            )
            if dist_km <= threshold_km:
                match_idx = idx
                break
        if match_idx is None:
            kept.append(candidate)
        elif _station_priority(candidate) > _station_priority(kept[match_idx]):
            kept[match_idx] = candidate
    return kept


def load_verified_stations(json_path: Path) -> list[DiscoveredStation]:
    """Load manually verified Pune stations JSON into DiscoveredStation records."""
    raw_items = json.loads(json_path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    stations: list[DiscoveredStation] = []
    for item in raw_items:
        connectors = [
            DiscoveredConnector(
                connector_type=c["connector_type"],
                power_kw=c.get("power_kw"),
                quantity=int(c.get("quantity", 1)),
                current_type=c.get("current_type"),
            )
            for c in item.get("connectors", [])
        ]
        stations.append(
            DiscoveredStation(
                external_id=item["external_id"],
                source=item.get("source", "manual_verified_pune"),
                name=item["name"],
                station_type=item["station_type"],
                latitude=float(item["latitude"]),
                longitude=float(item["longitude"]),
                brand=item.get("brand"),
                operator=item.get("operator"),
                address=item.get("address"),
                opening_hours=item.get("opening_hours"),
                verification_status="verified",
                availability_status="unknown",
                connectors=connectors,
                fuel_types=list(item.get("fuel_types", [])),
                fetched_at=now,
                raw_tags={"source": "hand_checked_pune_list"},
            )
        )
    return stations


async def run_import(
    *,
    station_type: str = "all",
    verified_json: Path | None = None,
    skip_overpass: bool = False,
    skip_ocm: bool = False,
) -> None:
    settings = get_settings()
    if not settings.is_database_configured:
        raise RuntimeError("DATABASE_URL is not configured in .env.")

    init_database(settings)
    factory = get_session_factory()
    if factory is None:
        raise RuntimeError("Failed to initialize database session factory.")

    discovered: list[DiscoveredStation] = []
    try:
        if not skip_overpass:
            overpass = OverpassClient(settings)
            print(
                f"Fetching OSM {station_type} stations for Pune bbox "
                f"({settings.default_bbox_min_lat},{settings.default_bbox_min_lon},"
                f"{settings.default_bbox_max_lat},{settings.default_bbox_max_lon})..."
            )
            osm_stations = await overpass.discover_stations(
                settings.default_bbox_min_lat,
                settings.default_bbox_min_lon,
                settings.default_bbox_max_lat,
                settings.default_bbox_max_lon,
                station_type=station_type,
            )
            print(f"Fetched {len(osm_stations)} stations from Overpass.")
            discovered.extend(osm_stations)

        if not skip_ocm and station_type in ("all", "ev"):
            ocm = OpenChargeMapClient(settings)
            if ocm.is_configured:
                print("Fetching EV charging stations from Open Charge Map...")
                ocm_stations = await ocm.discover_ev_stations(
                    settings.default_bbox_min_lat,
                    settings.default_bbox_min_lon,
                    settings.default_bbox_max_lat,
                    settings.default_bbox_max_lon,
                )
                print(f"Fetched {len(ocm_stations)} EV stations from Open Charge Map.")
                discovered.extend(ocm_stations)
            else:
                print(
                    "Skipping Open Charge Map (OPEN_CHARGE_MAP_API_KEY not set in .env)."
                )

        if verified_json is not None:
            if not verified_json.exists():
                raise FileNotFoundError(f"Verified JSON not found: {verified_json}")
            verified = load_verified_stations(verified_json)
            print(f"Loaded {len(verified)} manually verified stations from {verified_json}.")
            discovered.extend(verified)

        if not discovered:
            print("No stations to import.")
            return

        before_dedup = len(discovered)
        discovered = deduplicate_stations(discovered, threshold_m=50.0)
        removed = before_dedup - len(discovered)
        if removed > 0:
            print(f"Deduplicated {removed} duplicate station(s) within 50m.")

        async with factory() as session:
            service = StationDiscoveryService(settings=settings)
            count = await service.upsert_stations(session, discovered)
            print(f"Upserted {count} station records into PostGIS.")
    finally:
        await close_database()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import Pune petrol/EV stations from Overpass + verified JSON into PostGIS."
    )
    parser.add_argument("--station-type", choices=("all", "petrol", "ev"), default="all")
    parser.add_argument("--verified-json", type=Path, default=None)
    parser.add_argument("--skip-overpass", action="store_true")
    parser.add_argument("--skip-ocm", action="store_true")
    args = parser.parse_args()
    asyncio.run(
        run_import(
            station_type=args.station_type,
            verified_json=args.verified_json,
            skip_overpass=args.skip_overpass,
            skip_ocm=args.skip_ocm,
        )
    )


if __name__ == "__main__":
    main()
