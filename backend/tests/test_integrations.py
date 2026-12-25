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
