from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.v1.routing import get_discovery_service, get_routing_service
from app.api.v1.trips import get_navigation_service
from app.integrations.overpass.client import DiscoveredConnector, DiscoveredStation
from app.integrations.valhalla.client import ValhallaManeuver, ValhallaRoute
from app.integrations.valhalla.polyline import encode_polyline6
from app.main import create_app
from app.services.navigation.service import TripNavigationService
from app.services.routing.service import RoutingService
from app.services.station_optimizer.discovery import StationDiscoveryService
from app.services.traffic.service import RouteTrafficSummary


class _FakeValhalla:
    def __init__(self, distance_km: float = 36.0, duration_s: float = 3200.0):
        self.distance_km = distance_km
        self.duration_s = duration_s
        self.polyline = encode_polyline6([(18.5308, 73.8475), (18.5975, 73.7580), (18.7350, 73.6764)])

    async def route(self, locations, **_kwargs):
        return [
            ValhallaRoute(
                route_index=0,
                distance_km=self.distance_km,
                duration_s=self.duration_s,
                encoded_polyline=self.polyline,
                coordinates=[(18.5308, 73.8475), (18.5975, 73.7580), (18.7350, 73.6764)],
                maneuvers=[
                    ValhallaManeuver("Head northwest on Baner Road", self.distance_km / 2, self.duration_s / 2, 0, 1),
                    ValhallaManeuver("Continue onto Mumbai-Pune Hwy", self.distance_km / 2, self.duration_s / 2, 1, 2),
                ],
            )
        ]


class _FakeTraffic:
    async def evaluate_route_traffic(self, _coords, **_kwargs):
        return RouteTrafficSummary(
            status="unavailable",
            avg_congestion_ratio=None,
            sample_count=0,
            fetched_at=None,
            disclaimer="Mocked traffic unavailable",
        )


class _FakeOverpass:
    async def discover_stations(self, *_args, **_kwargs):
        return [
            DiscoveredStation(
                external_id="osm:node:900",
                name="Wakad EV Fast Charge",
                station_type="ev",
                latitude=18.5975,
                longitude=73.7580,
                connectors=[DiscoveredConnector("CCS2", power_kw=30.0, current_type="DC")],
                verification_status="mapped",
                availability_status="unknown",
            ),
            DiscoveredStation(
                external_id="osm:node:901",
                name="Wakad Fuel Station",
                station_type="petrol",
                latitude=18.5980,
                longitude=73.7600,
                fuel_types=["petrol"],
                verification_status="mapped",
                availability_status="unknown",
            ),
        ]


class _FakeDiscovery(StationDiscoveryService):
    """Simulates stations already imported into PostGIS for route planning tests."""

    async def query_corridor_stations(
        self,
        *,
        center_lat: float,
        center_lon: float,
        radius_km: float = 6.0,
        station_type: str = "all",
        required_connectors: list[str] | None = None,
        required_fuels: list[str] | None = None,
        session=None,
    ):
        resp = await self.search(
            center_lat=center_lat,
            center_lon=center_lon,
            radius_km=radius_km,
            station_type=station_type,
            required_connectors=required_connectors,
            required_fuels=required_fuels,
            persist=False,
        )
        return resp.stations


def _build_test_client() -> TestClient:
    app = create_app()
    fake_discovery = _FakeDiscovery(overpass_client=_FakeOverpass())  # type: ignore[arg-type]
    fake_routing = RoutingService(
        valhalla_client=_FakeValhalla(),  # type: ignore[arg-type]
        traffic_service=_FakeTraffic(),  # type: ignore[arg-type]
        discovery_service=fake_discovery,
    )
    fake_nav = TripNavigationService(routing_service=fake_routing)

    app.dependency_overrides[get_discovery_service] = lambda: fake_discovery
    app.dependency_overrides[get_routing_service] = lambda: fake_routing
    app.dependency_overrides[get_navigation_service] = lambda: fake_nav
    return TestClient(app)


def test_health_endpoints():
    client = _build_test_client()
    r1 = client.get("/health")
    assert r1.status_code == 200
    assert r1.json()["status"] == "ok"

    r2 = client.get("/api/v1/health")
    assert r2.status_code == 200
    services = r2.json()["services"]
    assert "supabase_postgres" in services
    assert "upstash_redis" in services
    assert "valhalla" in services
    assert "tomtom_traffic" in services


def test_route_plan_ev_car_adds_charging_stop():
    client = _build_test_client()
    payload = {
        "origin": {"lat": 18.5308, "lon": 73.8475, "label": "Shivajinagar"},
        "destination": {"lat": 18.7350, "lon": 73.6764, "label": "Talegaon"},
        "vehicle_inline": {
            "category": "electric_car",
            "powertrain": "electric",
            "manufacturer": "Tata",
            "model_name": "Nexon EV",
            "capacity": 40.5,
            "current_level": 9.0,
            "efficiency_value": 0.145,
            "reserve_threshold_pct": 15.0,
            "ev_connectors": ["CCS2"],
            "max_charging_kw": 30.0,
        },
        "preference": "energy_efficient",
        "auto_optimise_stops": True,
    }
    resp = client.post("/api/v1/routes/plan", json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    cand = data["candidates"][0]
    assert cand["feasibility_status"] == "feasible_with_stops"
    assert len(cand["stops"]) == 1
    assert cand["stops"][0]["station"]["name"] == "Wakad EV Fast Charge"
    assert cand["traffic_status"] == "unavailable"


def test_trip_lifecycle_deviation_and_reroute():
    client = _build_test_client()
    poly = encode_polyline6([(18.5308, 73.8475), (18.5975, 73.7580), (18.7350, 73.6764)])

    start_resp = client.post(
        "/api/v1/trips/start",
        json={
            "origin": {"lat": 18.5308, "lon": 73.8475, "label": "Shivajinagar"},
            "destination": {"lat": 18.7350, "lon": 73.6764, "label": "Talegaon"},
            "starting_energy_level": 12.0,
            "energy_unit": "kWh",
            "estimated_distance_km": 36.0,
            "estimated_duration_s": 3200.0,
            "estimated_energy_consumed": 5.2,
            "encoded_polyline": poly,
            "vehicle_snapshot": {
                "category": "electric_car",
                "powertrain": "electric",
                "capacity": 40.5,
                "efficiency_value": 0.145,
                "reserve_threshold_pct": 15.0,
                "ev_connectors": ["CCS2"],
                "max_charging_kw": 30.0,
            },
        },
    )
    assert start_resp.status_code == 200, start_resp.text
    trip_id = start_resp.json()["trip_id"]

    # Active trip check
    active_resp = client.get("/api/v1/trips/active")
    assert active_resp.status_code == 200
    assert active_resp.json()["trip_id"] == trip_id

    # On-route location update
    on_route = client.post(
        "/api/v1/trips/location",
        json={
            "trip_id": trip_id,
            "location": {"lat": 18.5975, "lon": 73.7580},
            "speed_kmh": 35.0,
        },
    )
    assert on_route.status_code == 200
    assert on_route.json()["on_route"] is True
    assert on_route.json()["should_reroute"] is False

    # Deviated location (~800m off route)
    off_route = client.post(
        "/api/v1/trips/location",
        json={
            "trip_id": trip_id,
            "location": {"lat": 18.6050, "lon": 73.7650},
            "speed_kmh": 30.0,
        },
    )
    assert off_route.status_code == 200
    assert off_route.json()["on_route"] is False
    assert off_route.json()["should_reroute"] is True

    # Trigger reroute
    reroute = client.post(
        "/api/v1/trips/reroute",
        json={
            "trip_id": trip_id,
            "current_location": {"lat": 18.6050, "lon": 73.7650},
            "reason": "deviation",
        },
    )
    assert reroute.status_code == 200
    assert reroute.json()["reason"] == "deviation"

    # End trip
    end_resp = client.post(
        "/api/v1/trips/end",
        json={"trip_id": trip_id, "ending_energy_level": 6.5, "actual_distance_km": 35.4},
    )
    assert end_resp.status_code == 200
    assert end_resp.json()["status"] == "completed"
    assert end_resp.json()["actual_energy_consumed"] == pytest.approx(5.5)


def test_vehicles_returns_503_when_db_unconfigured():
    client = _build_test_client()
    resp = client.get("/api/v1/vehicles")
    assert resp.status_code == 503
    assert resp.json()["code"] == "supabase_database_not_configured"
