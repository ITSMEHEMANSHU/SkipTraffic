from __future__ import annotations

import httpx
import pytest
import respx

from app.core.config import Settings
from app.integrations.overpass.client import OverpassClient
from app.integrations.photon.client import PhotonClient
from app.integrations.redis.client import UpstashRedisClient
from app.integrations.tomtom.client import TomTomTrafficClient
from app.integrations.valhalla.client import ValhallaClient
from app.integrations.valhalla.polyline import (
    decode_polyline6,
    encode_polyline6,
    min_distance_to_polyline_m,
)
from app.services.traffic.service import TrafficService


def test_polyline6_roundtrip_and_deviation():
    coords = [(18.5308, 73.8475), (18.5590, 73.7868), (18.5913, 73.7389)]
    encoded = encode_polyline6(coords)
    decoded = decode_polyline6(encoded)
    assert len(decoded) == len(coords)
    for (la1, lo1), (la2, lo2) in zip(coords, decoded):
        assert abs(la1 - la2) < 1e-5
        assert abs(lo1 - lo2) < 1e-5

    # On the route point -> ~0m
    assert min_distance_to_polyline_m(18.5590, 73.7868, decoded) < 2.0
    # ~500m north off route
    assert min_distance_to_polyline_m(18.5635, 73.7868, decoded) > 400.0


@pytest.mark.asyncio
async def test_valhalla_route_adapter_with_alternates():
    poly = encode_polyline6([(18.5308, 73.8475), (18.5913, 73.7389)])
    mock_response = {
        "trip": {
            "summary": {"length": 14.2, "time": 1680},
            "legs": [
                {
                    "shape": poly,
                    "maneuvers": [
                        {
                            "instruction": "Drive northwest on University Road.",
                            "length": 14.2,
                            "time": 1680,
                            "begin_shape_index": 0,
                            "end_shape_index": 1,
                        }
                    ],
                }
            ],
        },
        "alternates": [
            {
                "trip": {
                    "summary": {"length": 15.8, "time": 1750},
                    "legs": [{"shape": poly, "maneuvers": []}],
                }
            }
        ],
    }
    settings = Settings(valhalla_url="http://valhalla.test:8002", http_max_retries=0)
    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.post("http://valhalla.test:8002/route").mock(
                return_value=httpx.Response(200, json=mock_response)
            )
            routes = await ValhallaClient(settings, http_client=client).route(
                [(18.5308, 73.8475), (18.5913, 73.7389)],
                costing="auto",
                alternates=1,
            )
    assert len(routes) == 2
    assert routes[0].distance_km == pytest.approx(14.2)
    assert len(routes[0].maneuvers) == 1


@pytest.mark.asyncio
async def test_overpass_parses_osm_stations_as_mapped_unknown():
    mock_osm = {
        "elements": [
            {
                "type": "node",
                "id": 1001,
                "lat": 18.56,
                "lon": 73.78,
                "tags": {
                    "amenity": "charging_station",
                    "name": "Pune EV Hub",
                    "socket:type2_combo": "2",
                    "socket:type2_combo:output": "60 kW",
                },
            },
            {
                "type": "node",
                "id": 1002,
                "lat": 18.55,
                "lon": 73.80,
                "tags": {
                    "amenity": "fuel",
                    "brand": "IOCL",
                    "fuel:octane_91": "yes",
                    "fuel:diesel": "yes",
                },
            },
        ]
    }
    settings = Settings(overpass_url="https://overpass.test/api/interpreter", http_max_retries=0)
    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.post("https://overpass.test/api/interpreter").mock(
                return_value=httpx.Response(200, json=mock_osm)
            )
            stations = await OverpassClient(settings, http_client=client).discover_stations(
                18.50, 73.70, 18.60, 73.90
            )
    assert len(stations) == 2
    ev = stations[0]
    assert ev.station_type == "ev"
    assert ev.verification_status == "mapped"
    assert ev.availability_status == "unknown"
    assert ev.connectors[0].connector_type == "CCS2"
    assert ev.connectors[0].power_kw == 60.0

    fuel = stations[1]
    assert fuel.station_type == "petrol"
    assert "petrol" in fuel.fuel_types
    assert fuel.availability_status == "unknown"


@pytest.mark.asyncio
async def test_photon_geocoding():
    settings = Settings(photon_url="https://photon.test", http_max_retries=0)
    mock_geo = {
        "features": [
            {
                "geometry": {"coordinates": [73.8475, 18.5308]},
                "properties": {"name": "Shivajinagar", "city": "Pune", "state": "Maharashtra"},
            }
        ]
    }
    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.get("https://photon.test/api").mock(return_value=httpx.Response(200, json=mock_geo))
            places = await PhotonClient(settings, http_client=client).search("Shivajinagar")
    assert len(places) == 1
    assert places[0].latitude == pytest.approx(18.5308)


@pytest.mark.asyncio
async def test_tomtom_traffic_fallback_when_unconfigured():
    settings = Settings(tomtom_api_key="", redis_url="", upstash_redis_rest_url="", upstash_redis_rest_token="")
    svc = TrafficService(
        tomtom_client=TomTomTrafficClient(settings),
        redis_client=UpstashRedisClient(settings),
        settings=settings,
    )
    summary = await svc.evaluate_route_traffic([(18.53, 73.84), (18.59, 73.74)])
    assert summary.status == "unavailable"
    assert summary.avg_congestion_ratio is None
    assert "TOMTOM_API_KEY" in (summary.disclaimer or "")


@pytest.mark.asyncio
async def test_tomtom_traffic_live_and_api_failure_fallback():
    settings = Settings(
        tomtom_api_key="test-key",
        tomtom_base_url="https://tomtom.test",
        http_max_retries=0,
        redis_url="",
        upstash_redis_rest_url="",
        upstash_redis_rest_token="",
    )
    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.get("https://tomtom.test/traffic/services/4/flowSegmentData/absolute/12/json").mock(
                return_value=httpx.Response(
                    200,
                    json={"flowSegmentData": {"currentSpeed": 20, "freeFlowSpeed": 40, "confidence": 0.9}},
                )
            )
            svc = TrafficService(
                tomtom_client=TomTomTrafficClient(settings, http_client=client),
                redis_client=UpstashRedisClient(settings),
                settings=settings,
            )
            summary = await svc.evaluate_route_traffic([(18.53, 73.84), (18.59, 73.74)])
            assert summary.status == "live"
            assert summary.avg_congestion_ratio == pytest.approx(0.5)

        with respx.mock:
            respx.get("https://tomtom.test/traffic/services/4/flowSegmentData/absolute/12/json").mock(
                return_value=httpx.Response(503, text="Service unavailable")
            )
            svc = TrafficService(
                tomtom_client=TomTomTrafficClient(settings, http_client=client),
                redis_client=UpstashRedisClient(settings),
                settings=settings,
            )
            failed_summary = await svc.evaluate_route_traffic([(18.53, 73.84), (18.59, 73.74)])
            assert failed_summary.status == "unavailable"
            assert failed_summary.avg_congestion_ratio is None


@pytest.mark.asyncio
async def test_tomtom_traffic_never_caches_or_reads_redis():
    class _SpyRedis:
        def __init__(self):
            self.calls: list[str] = []

        async def get_json(self, key: str):
            self.calls.append(f"GET:{key}")
            return {"congestion_ratio": 0.1, "observed_at": "2026-12-25T00:00:00+00:00"}

        async def set_json(self, key: str, value, ttl_seconds=None):
            self.calls.append(f"SET:{key}")
            return True

    settings = Settings(
        tomtom_api_key="test-key",
        tomtom_base_url="https://tomtom.test",
        http_max_retries=0,
    )
    spy_redis = _SpyRedis()
    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.get("https://tomtom.test/traffic/services/4/flowSegmentData/absolute/12/json").mock(
                return_value=httpx.Response(
                    200,
                    json={"flowSegmentData": {"currentSpeed": 30, "freeFlowSpeed": 40, "confidence": 0.95}},
                )
            )
            svc = TrafficService(
                tomtom_client=TomTomTrafficClient(settings, http_client=client),
                redis_client=spy_redis,  # type: ignore[arg-type]
                settings=settings,
            )
            summary = await svc.evaluate_route_traffic([(18.53, 73.84), (18.59, 73.74)])

    assert summary.status == "live"
    assert summary.avg_congestion_ratio == pytest.approx(0.75)
    assert spy_redis.calls == []


@pytest.mark.asyncio
async def test_corridor_station_lookup_never_calls_overpass_without_postgis_session():
    from app.services.station_optimizer.discovery import StationDiscoveryService

    class _FailIfCalledOverpass:
        async def discover_stations(self, *_args, **_kwargs):
            raise AssertionError("Overpass must never be called during route corridor lookup")

    discovery = StationDiscoveryService(overpass_client=_FailIfCalledOverpass())  # type: ignore[arg-type]
    stations = await discovery.query_corridor_stations(
        center_lat=18.55,
        center_lon=73.78,
        radius_km=6.0,
        station_type="ev",
        session=None,
    )
    assert stations == []


@pytest.mark.asyncio
async def test_open_charge_map_parses_ev_station_and_connectors():
    from app.integrations.openchargemap.client import OpenChargeMapClient

    mock_pois = [
        {
            "ID": 77123,
            "AddressInfo": {
                "Title": "Tata Power Charging Baner",
                "AddressLine1": "Baner Road",
                "Town": "Pune",
                "StateOrProvince": "Maharashtra",
                "Latitude": 18.559,
                "Longitude": 73.7868,
            },
            "OperatorInfo": {"Title": "Tata Power"},
            "Connections": [
                {
                    "ConnectionType": {"Title": "CCS (Type 2)"},
                    "PowerKW": 30,
                    "Quantity": 2,
                    "CurrentType": {"Title": "DC"},
                },
                {
                    "ConnectionType": {"Title": "Type 2 (Socket Only)"},
                    "PowerKW": 7.4,
                    "Quantity": 1,
                    "CurrentType": {"Title": "AC (Single-Phase)"},
                },
            ],
        }
    ]
    settings = Settings(
        open_charge_map_api_key="test-ocm-key",
        open_charge_map_url="https://ocm.test/v3/poi",
        http_max_retries=0,
    )
    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.get("https://ocm.test/v3/poi").mock(
                return_value=httpx.Response(200, json=mock_pois)
            )
            stations = await OpenChargeMapClient(settings, http_client=client).discover_ev_stations(
                18.35, 73.65, 18.75, 74.05
            )
    assert len(stations) == 1
    st = stations[0]
    assert st.external_id == "ocm:77123"
    assert st.source == "open_charge_map"
    assert st.station_type == "ev"
    assert st.verification_status == "mapped"
    assert st.availability_status == "unknown"
    assert [c.connector_type for c in st.connectors] == ["CCS2", "Type2"]
    assert st.connectors[0].power_kw == pytest.approx(30.0)
    assert st.connectors[0].current_type == "DC"


@pytest.mark.asyncio
async def test_open_charge_map_missing_key_raises_not_configured():
    from app.core.exceptions import ServiceNotConfiguredError
    from app.integrations.openchargemap.client import OpenChargeMapClient

    settings = Settings(open_charge_map_api_key="")
    with pytest.raises(ServiceNotConfiguredError):
        await OpenChargeMapClient(settings).discover_ev_stations(18.35, 73.65, 18.75, 74.05)


def test_overpass_broad_tags_private_filter_and_operator_inference():
    from datetime import datetime, timezone

    from app.integrations.overpass.client import _parse_osm_element

    now = datetime.now(timezone.utc)

    # Petrol pump with fuel:electricity=yes -> mixed
    mixed = _parse_osm_element(
        {
            "type": "way",
            "id": 2001,
            "center": {"lat": 18.59, "lon": 73.76},
            "tags": {"amenity": "fuel", "brand": "Tata Power", "fuel:electricity": "yes"},
        },
        now,
    )
    assert mixed is not None
    assert mixed.station_type == "mixed"
    assert "petrol" in mixed.fuel_types
    assert {c.connector_type for c in mixed.connectors} == {"Type2", "CCS2"}
    assert mixed.raw_tags.get("_connectors_inferred") is True

    # Private charger -> filtered out
    private = _parse_osm_element(
        {
            "type": "node",
            "id": 2002,
            "lat": 18.59,
            "lon": 73.74,
            "tags": {"amenity": "charging_station", "access": "private"},
        },
        now,
    )
    assert private is None

    # Standalone socket:ccs2 node without amenity=charging_station -> detected as EV
    socket_only = _parse_osm_element(
        {
            "type": "node",
            "id": 2003,
            "lat": 18.56,
            "lon": 73.78,
            "tags": {"socket:ccs2": "2", "socket:ccs2:output": "60 kW"},
        },
        now,
    )
    assert socket_only is not None
    assert socket_only.station_type == "ev"
    assert socket_only.connectors[0].connector_type == "CCS2"
    assert socket_only.connectors[0].power_kw == pytest.approx(60.0)

    # Ather without socket tags -> inferred 2W connectors
    ather = _parse_osm_element(
        {
            "type": "node",
            "id": 2004,
            "lat": 18.53,
            "lon": 73.84,
            "tags": {"amenity": "charging_station", "operator": "Ather Energy"},
        },
        now,
    )
    assert ather is not None
    assert {c.connector_type for c in ather.connectors} == {"Type2", "Indian 15A"}
    assert ather.raw_tags.get("_connectors_inferred") is True


def test_import_deduplicate_stations_within_50m():
    import sys
    from pathlib import Path

    from app.integrations.overpass.client import DiscoveredConnector, DiscoveredStation

    scripts_dir = str(Path(__file__).resolve().parents[2] / "infrastructure" / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from import_pune_stations import deduplicate_stations

    osm_station = DiscoveredStation(
        external_id="osm:node:1",
        source="osm_overpass",
        name="EV Point",
        station_type="ev",
        latitude=18.55900,
        longitude=73.78680,
        verification_status="mapped",
        connectors=[],
    )
    # ~11m away with verified metadata & connectors -> should win
    verified_station = DiscoveredStation(
        external_id="pune:verified:1",
        source="manual_verified_pune",
        name="Tata Power Baner",
        station_type="ev",
        latitude=18.55910,
        longitude=73.78680,
        verification_status="verified",
        connectors=[DiscoveredConnector("CCS2", power_kw=30.0, current_type="DC")],
    )
    # ~2km away -> kept separately
    far_station = DiscoveredStation(
        external_id="osm:node:2",
        source="osm_overpass",
        name="Wakad EV",
        station_type="ev",
        latitude=18.57900,
        longitude=73.78680,
        verification_status="mapped",
    )

    result = deduplicate_stations([osm_station, verified_station, far_station], threshold_m=50.0)
    assert len(result) == 2
    assert {s.external_id for s in result} == {"pune:verified:1", "osm:node:2"}
