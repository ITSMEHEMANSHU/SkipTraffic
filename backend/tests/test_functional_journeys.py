"""End-to-end API-level functional tests for core SkipTraffic user journeys.

Covers all 8 functional scenarios using FastAPI TestClient, mocked external
integrations, deterministic Pune coordinates, and numerical assertions.
No live external services or paid API keys are required.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.v1.routing import get_discovery_service, get_routing_service
from app.api.v1.trips import get_navigation_service
from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.integrations.overpass.client import DiscoveredConnector, DiscoveredStation
from app.integrations.valhalla.client import ValhallaManeuver, ValhallaRoute
from app.integrations.valhalla.polyline import encode_polyline6
from app.main import create_app
from app.services.navigation.service import TripNavigationService
from app.services.routing.service import RoutingService
from app.services.station_optimizer.discovery import StationDiscoveryService
from app.services.traffic.service import RouteTrafficSummary

# Deterministic Pune coordinates
SHIVAJINAGAR = (18.5308, 73.8475)
BANER = (18.5590, 73.7868)
WAKAD = (18.5975, 73.7580)
HINJAWADI = (18.5913, 73.7389)
TALEGAON = (18.7350, 73.6764)


# ---------------------------------------------------------------------------
# Reusable deterministic test doubles
# ---------------------------------------------------------------------------


class _DummyRedis:
    """In-memory Redis double that can also simulate total cache outage."""

    def __init__(self, *, fail_all: bool = False) -> None:
        self.fail_all = fail_all
        self._store: dict = {}

    async def get_json(self, key: str):
        if self.fail_all:
            return None
        return self._store.get(key)

    async def set_json(self, key: str, value, ttl_seconds: int | None = None) -> bool:
        if self.fail_all:
            return False
        self._store[key] = value
        return True

    async def delete(self, key: str) -> bool:
        if self.fail_all:
            return False
        self._store.pop(key, None)
        return True


class _StubValhalla:
    def __init__(
        self,
        routes: list[ValhallaRoute] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self._routes = routes
        self._error = error

    async def route(self, locations, *, costing="auto", alternates=0, shortest=False, **_kwargs):
        if self._error is not None:
            raise self._error
        if self._routes is not None:
            if alternates == 0:
                return [self._routes[0]]
            return list(self._routes)
        poly = encode_polyline6(list(locations))
        return [
            ValhallaRoute(
                route_index=0,
                distance_km=14.2,
                duration_s=1680.0,
                encoded_polyline=poly,
                coordinates=list(locations),
                maneuvers=[
                    ValhallaManeuver("Head northwest on University Rd", 7.1, 840.0, 0, 0),
                    ValhallaManeuver("Continue to destination", 7.1, 840.0, 0, 1),
                ],
            )
        ]


class _StubTraffic:
    def __init__(self, ratio: float | None = None, status: str = "unavailable") -> None:
        self.ratio = ratio
        self.status = status

    async def evaluate_route_traffic(self, _coords, **_kwargs) -> RouteTrafficSummary:
        return RouteTrafficSummary(
            status=self.status,
            avg_congestion_ratio=self.ratio,
            sample_count=2 if self.ratio is not None else 0,
            fetched_at=None,
            disclaimer=None if self.status == "live" else "Traffic unavailable; baseline used.",
        )


class _StubOverpass:
    def __init__(
        self,
        stations: list[DiscoveredStation] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self._stations = stations if stations is not None else _pune_stations()
        self._error = error

    async def discover_stations(self, *_args, **_kwargs) -> list[DiscoveredStation]:
        if self._error is not None:
            raise self._error
        return list(self._stations)


def _pune_stations() -> list[DiscoveredStation]:
    return [
        DiscoveredStation(
            external_id="osm:node:petrol-baner",
            name="HPCL Petrol Pump Baner",
            station_type="petrol",
            latitude=18.5970,
            longitude=73.7600,
            fuel_types=["petrol", "diesel"],
            verification_status="mapped",
            availability_status="unknown",
        ),
        DiscoveredStation(
            external_id="osm:node:cng-wakad",
            name="CNG Only Wakad",
            station_type="petrol",
            latitude=WAKAD[0],
            longitude=WAKAD[1],
            fuel_types=["cng"],
            verification_status="mapped",
            availability_status="unknown",
        ),
        DiscoveredStation(
            external_id="osm:node:ev-ccs2-wakad",
            name="Tata Power CCS2 Wakad",
            station_type="ev",
            latitude=WAKAD[0],
            longitude=WAKAD[1],
            connectors=[DiscoveredConnector("CCS2", power_kw=60.0, current_type="DC")],
            verification_status="mapped",
            availability_status="unknown",
        ),
        DiscoveredStation(
            external_id="osm:node:ev-chademo-baner",
            name="CHAdeMO Only Baner",
            station_type="ev",
            latitude=BANER[0],
            longitude=BANER[1],
            connectors=[DiscoveredConnector("CHAdeMO", power_kw=50.0, current_type="DC")],
            verification_status="mapped",
            availability_status="unknown",
        ),
        DiscoveredStation(
            external_id="osm:node:ev-type2-baner",
            name="Ather Grid Type2 Baner",
            station_type="ev",
            latitude=18.5985,
            longitude=73.7590,
            connectors=[DiscoveredConnector("Type2", power_kw=3.3, current_type="AC")],
            verification_status="mapped",
            availability_status="unknown",
        ),
    ]


class _StubPostgisDiscovery(StationDiscoveryService):
    """Simulates PostGIS-backed corridor station queries for route tests."""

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


def _make_client(
    *,
    valhalla: _StubValhalla | None = None,
    traffic: _StubTraffic | None = None,
    overpass: _StubOverpass | None = None,
    redis: _DummyRedis | None = None,
) -> TestClient:
    app = create_app()
    r = redis or _DummyRedis()
    discovery = _StubPostgisDiscovery(
        overpass_client=overpass or _StubOverpass(),  # type: ignore[arg-type]
        redis_client=r,  # type: ignore[arg-type]
    )
    routing = RoutingService(
        valhalla_client=valhalla or _StubValhalla(),  # type: ignore[arg-type]
        traffic_service=traffic or _StubTraffic(),  # type: ignore[arg-type]
        discovery_service=discovery,
        redis_client=r,  # type: ignore[arg-type]
    )
    nav = TripNavigationService(
        redis_client=r,  # type: ignore[arg-type]
        routing_service=routing,
    )
    app.dependency_overrides[get_discovery_service] = lambda: discovery
    app.dependency_overrides[get_routing_service] = lambda: routing
    app.dependency_overrides[get_navigation_service] = lambda: nav
    return TestClient(app)


def _petrol_2w_payload(current_level: float = 3.5) -> dict:
    return {
        "category": "petrol_two_wheeler",
        "powertrain": "petrol",
        "manufacturer": "Honda",
        "model_name": "Activa 6G",
        "capacity": 5.3,
        "current_level": current_level,
        "efficiency_value": 45.0,
        "reserve_threshold_pct": 15.0,
        "compatible_fuels": ["petrol"],
    }


def _ev_car_payload(current_level: float = 9.0, connectors: list[str] | None = None) -> dict:
    return {
        "category": "electric_car",
        "powertrain": "electric",
        "manufacturer": "Tata",
        "model_name": "Nexon EV",
        "capacity": 40.5,
        "current_level": current_level,
        "efficiency_value": 0.145,
        "reserve_threshold_pct": 15.0,
        "ev_connectors": connectors if connectors is not None else ["CCS2"],
        "max_charging_kw": 30.0,
    }


def _ev_2w_payload(current_level: float = 1.2) -> dict:
    return {
        "category": "electric_two_wheeler",
        "powertrain": "electric",
        "manufacturer": "Ather",
        "model_name": "450X",
        "capacity": 3.7,
        "current_level": current_level,
        "efficiency_value": 0.032,
        "reserve_threshold_pct": 15.0,
        "ev_connectors": ["Type2"],
        "max_charging_kw": 3.3,
    }


# ---------------------------------------------------------------------------
# 1. Petrol Vehicle Journey
# ---------------------------------------------------------------------------


def test_petrol_two_wheeler_direct_feasible_journey():
    client = _make_client()
    resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1], "label": "Shivajinagar"},
            "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1], "label": "Hinjawadi"},
            "vehicle_inline": _petrol_2w_payload(current_level=3.5),
            "preference": "energy_efficient",
        },
    )
    assert resp.status_code == 200, resp.text
    cand = resp.json()["candidates"][0]

    assert cand["feasibility_status"] == "feasible"
    assert cand["energy_unit"] == "L"
    assert cand["distance_km"] == pytest.approx(14.2, abs=0.05)
    assert cand["duration_s"] == pytest.approx(1680.0, abs=1.0)
    assert cand["reserve_energy"] == pytest.approx(5.3 * 0.15, abs=0.01)
    # Baseline = 14.2 / 45 = 0.3156 L; speed-adjusted should stay close to baseline
    assert 0.28 <= cand["estimated_energy"] <= 0.42
    assert cand["remaining_energy"] == pytest.approx(3.5 - cand["estimated_energy"], abs=0.02)
    assert cand["remaining_energy"] >= cand["reserve_energy"]
    assert cand["stops"] == []


def test_petrol_two_wheeler_requires_refuel_stop():
    long_poly = encode_polyline6([SHIVAJINAGAR, BANER, TALEGAON])
    valhalla = _StubValhalla(
        routes=[
            ValhallaRoute(
                route_index=0,
                distance_km=36.0,
                duration_s=3200.0,
                encoded_polyline=long_poly,
                coordinates=[SHIVAJINAGAR, BANER, TALEGAON],
                maneuvers=[
                    ValhallaManeuver("Baner Road", 12.0, 1100.0, 0, 1),
                    ValhallaManeuver("Mumbai-Pune Hwy", 24.0, 2100.0, 1, 2),
                ],
            )
        ]
    )
    client = _make_client(valhalla=valhalla)
    resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": TALEGAON[0], "lon": TALEGAON[1]},
            "vehicle_inline": _petrol_2w_payload(current_level=1.4),
            "auto_optimise_stops": True,
        },
    )
    assert resp.status_code == 200, resp.text
    cand = resp.json()["candidates"][0]

    assert cand["feasibility_status"] == "feasible_with_stops"
    assert len(cand["stops"]) == 1
    stop = cand["stops"][0]
    assert stop["station"]["name"] == "HPCL Petrol Pump Baner"
    assert "petrol" in stop["station"]["fuel_types"]
    assert stop["energy_on_arrival"] >= cand["reserve_energy"]
    assert stop["replenish_amount"] > 0
    assert cand["total_trip_duration_s"] > cand["traffic_adjusted_duration_s"]


# ---------------------------------------------------------------------------
# 2. EV Journey
# ---------------------------------------------------------------------------


def test_ev_car_journey_selects_ccs2_and_caps_charging_power():
    long_poly = encode_polyline6([SHIVAJINAGAR, WAKAD, TALEGAON])
    valhalla = _StubValhalla(
        routes=[
            ValhallaRoute(
                route_index=0,
                distance_km=36.0,
                duration_s=3100.0,
                encoded_polyline=long_poly,
                coordinates=[SHIVAJINAGAR, WAKAD, TALEGAON],
                maneuvers=[ValhallaManeuver("NH48", 36.0, 3100.0, 0, 2)],
            )
        ]
    )
    client = _make_client(valhalla=valhalla)
    resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": TALEGAON[0], "lon": TALEGAON[1]},
            "vehicle_inline": _ev_car_payload(current_level=9.0, connectors=["CCS2"]),
            "auto_optimise_stops": True,
        },
    )
    assert resp.status_code == 200, resp.text
    cand = resp.json()["candidates"][0]

    assert cand["energy_unit"] == "kWh"
    assert cand["feasibility_status"] == "feasible_with_stops"
    assert len(cand["stops"]) == 1
    stop = cand["stops"][0]
    assert stop["station"]["external_id"] == "osm:node:ev-ccs2-wakad"
    # Vehicle max_charging_kw=30 caps station 60kW connector
    assert stop["charging_power_kw_assumed"] == pytest.approx(30.0)
    assert stop["replenish_duration_s"] > 0
    assert cand["remaining_energy"] >= cand["reserve_energy"]


def test_ev_two_wheeler_selects_type2_only():
    long_poly = encode_polyline6([SHIVAJINAGAR, BANER, TALEGAON])
    valhalla = _StubValhalla(
        routes=[
            ValhallaRoute(
                route_index=0,
                distance_km=36.0,
                duration_s=3400.0,
                encoded_polyline=long_poly,
                coordinates=[SHIVAJINAGAR, BANER, TALEGAON],
                maneuvers=[ValhallaManeuver("Baner Hwy", 36.0, 3400.0, 0, 2)],
            )
        ]
    )
    client = _make_client(valhalla=valhalla)
    resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": TALEGAON[0], "lon": TALEGAON[1]},
            "vehicle_inline": _ev_2w_payload(current_level=1.2),
            "auto_optimise_stops": True,
        },
    )
    assert resp.status_code == 200, resp.text
    cand = resp.json()["candidates"][0]
    assert cand["feasibility_status"] == "feasible_with_stops"
    assert cand["stops"][0]["station"]["external_id"] == "osm:node:ev-type2-baner"


# ---------------------------------------------------------------------------
# 3. Low Energy / Infeasible Journey
# ---------------------------------------------------------------------------


def test_infeasible_low_fuel_and_ev_never_recommend_unreachable_stations():
    long_poly = encode_polyline6([SHIVAJINAGAR, BANER, TALEGAON])
    valhalla = _StubValhalla(
        routes=[
            ValhallaRoute(
                route_index=0,
                distance_km=36.0,
                duration_s=3200.0,
                encoded_polyline=long_poly,
                coordinates=[SHIVAJINAGAR, BANER, TALEGAON],
                maneuvers=[ValhallaManeuver("Main corridor", 36.0, 3200.0, 0, 2)],
            )
        ]
    )
    client = _make_client(valhalla=valhalla)

    # Petrol 2W below reserve (0.3L < 0.795L reserve)
    p_resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": TALEGAON[0], "lon": TALEGAON[1]},
            "vehicle_inline": _petrol_2w_payload(current_level=0.3),
        },
    )
    assert p_resp.status_code == 200
    p_cand = p_resp.json()["candidates"][0]
    assert p_cand["feasibility_status"] == "infeasible"
    assert p_cand["stops"] == []

    # EV feasibility endpoint reports positive shortfall
    f_resp = client.post(
        "/api/v1/routes/feasibility",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": TALEGAON[0], "lon": TALEGAON[1]},
            "vehicle_inline": _ev_car_payload(current_level=6.2),
        },
    )
    assert f_resp.status_code == 200
    f_data = f_resp.json()
    assert f_data["feasibility_status"] == "infeasible"
    assert f_data["shortfall_energy"] > 0


# ---------------------------------------------------------------------------
# 4. Station Optimisation & Search
# ---------------------------------------------------------------------------


def test_station_optimise_excludes_incompatible_and_handles_no_stations():
    long_poly = encode_polyline6([SHIVAJINAGAR, WAKAD, TALEGAON])
    valhalla = _StubValhalla(
        routes=[
            ValhallaRoute(
                route_index=0,
                distance_km=36.0,
                duration_s=3100.0,
                encoded_polyline=long_poly,
                coordinates=[SHIVAJINAGAR, WAKAD, TALEGAON],
                maneuvers=[ValhallaManeuver("NH48", 36.0, 3100.0, 0, 2)],
            )
        ]
    )
    client = _make_client(valhalla=valhalla)

    # No compatible GB/T DC station exists
    resp_empty = client.post(
        "/api/v1/stations/optimise",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": TALEGAON[0], "lon": TALEGAON[1]},
            "vehicle_inline": _ev_car_payload(current_level=8.5, connectors=["GB/T DC"]),
            "candidate_stations": [],
        },
    )
    assert resp_empty.status_code == 200
    data_empty = resp_empty.json()
    assert data_empty["feasible"] is False
    assert data_empty["feasibility_status"] == "infeasible"
    assert data_empty["stops"] == []


def test_station_search_filters_and_marks_unknown_availability():
    client = _make_client()
    resp = client.post(
        "/api/v1/stations/search",
        json={
            "center": {"lat": WAKAD[0], "lon": WAKAD[1]},
            "radius_km": 10.0,
            "station_type": "ev",
            "required_connectors": ["CCS2"],
            "persist": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 1
    st = data["stations"][0]
    assert st["external_id"] == "osm:node:ev-ccs2-wakad"
    assert st["verification_status"] == "mapped"
    assert st["availability_status"] == "unknown"


# ---------------------------------------------------------------------------
# 5. Traffic-Aware Routing
# ---------------------------------------------------------------------------


def test_traffic_impacts_eta_and_energy_with_unavailable_fallback():
    base_client = _make_client(traffic=_StubTraffic(ratio=None, status="unavailable"))
    live_client = _make_client(traffic=_StubTraffic(ratio=0.5, status="live"))
    payload = {
        "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
        "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1]},
        "vehicle_inline": _petrol_2w_payload(current_level=4.0),
    }

    r_base = base_client.post("/api/v1/routes/plan", json=payload).json()
    r_live = live_client.post("/api/v1/routes/plan", json=payload).json()

    c_base = r_base["candidates"][0]
    c_live = r_live["candidates"][0]

    assert c_base["traffic_status"] == "unavailable"
    assert c_base["traffic_disclaimer"] is not None
    assert c_live["traffic_status"] == "live"
    assert c_live["traffic_adjusted_duration_s"] == pytest.approx(c_base["duration_s"] / 0.5, rel=0.01)
    assert c_live["estimated_energy"] > c_base["estimated_energy"]


# ---------------------------------------------------------------------------
# 6. Alternative Routes & Preferences
# ---------------------------------------------------------------------------


def test_alternative_routes_respect_preference_selection():
    poly = encode_polyline6([SHIVAJINAGAR, HINJAWADI])
    routes = [
        # 0: shortest distance (slow crawl -> higher energy than #2)
        ValhallaRoute(0, 12.0, 2600.0, poly, [SHIVAJINAGAR, HINJAWADI], [ValhallaManeuver("City", 12.0, 2600.0, 0, 1)]),
        # 1: fastest duration (longer highway -> highest energy)
        ValhallaRoute(1, 18.0, 1100.0, poly, [SHIVAJINAGAR, HINJAWADI], [ValhallaManeuver("Bypass", 18.0, 1100.0, 0, 1)]),
        # 2: energy efficient (moderate distance & optimal steady speed)
        ValhallaRoute(2, 12.8, 1300.0, poly, [SHIVAJINAGAR, HINJAWADI], [ValhallaManeuver("Steady", 12.8, 1300.0, 0, 1)]),
    ]
    client = _make_client(valhalla=_StubValhalla(routes=routes))
    base_req = {
        "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
        "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1]},
        "vehicle_inline": _petrol_2w_payload(current_level=4.5),
        "include_alternatives": True,
    }

    r_short = client.post("/api/v1/routes/plan", json={**base_req, "preference": "shortest"}).json()
    r_fast = client.post("/api/v1/routes/plan", json={**base_req, "preference": "fastest"}).json()
    r_energy = client.post("/api/v1/routes/plan", json={**base_req, "preference": "energy_efficient"}).json()

    assert len(r_short["candidates"]) == 3
    assert r_short["selected_route_index"] == 0
    assert r_fast["selected_route_index"] == 1
    assert r_energy["selected_route_index"] == 2


# ---------------------------------------------------------------------------
# 7. Navigation & Trip Lifecycle
# ---------------------------------------------------------------------------


def test_full_navigation_lifecycle_and_unknown_trip_404():
    client = _make_client()
    poly = encode_polyline6([SHIVAJINAGAR, WAKAD, HINJAWADI])

    start = client.post(
        "/api/v1/trips/start",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1], "label": "Shivajinagar"},
            "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1], "label": "Hinjawadi"},
            "starting_energy_level": 15.0,
            "energy_unit": "kWh",
            "estimated_distance_km": 14.2,
            "estimated_duration_s": 1680.0,
            "estimated_energy_consumed": 2.1,
            "encoded_polyline": poly,
            "vehicle_snapshot": _ev_car_payload(current_level=15.0),
        },
    )
    assert start.status_code == 200
    trip_id = start.json()["trip_id"]

    # Active trip reflects started state
    active = client.get("/api/v1/trips/active")
    assert active.status_code == 200
    assert active.json()["trip_id"] == trip_id

    # On-route GPS update reduces remaining energy and distance
    loc_ok = client.post(
        "/api/v1/trips/location",
        json={"trip_id": trip_id, "location": {"lat": WAKAD[0], "lon": WAKAD[1]}, "speed_kmh": 32.0},
    )
    assert loc_ok.status_code == 200
    assert loc_ok.json()["on_route"] is True
    assert loc_ok.json()["should_reroute"] is False
    assert loc_ok.json()["estimated_energy_remaining"] < 15.0

    # Off-route GPS update triggers deviation detection
    loc_off = client.post(
        "/api/v1/trips/location",
        json={"trip_id": trip_id, "location": {"lat": 18.6100, "lon": 73.7700}, "speed_kmh": 25.0},
    )
    assert loc_off.status_code == 200
    assert loc_off.json()["on_route"] is False
    assert loc_off.json()["should_reroute"] is True
    assert loc_off.json()["deviation_distance_m"] > 120.0

    # Reroute increments reroute_count
    reroute = client.post(
        "/api/v1/trips/reroute",
        json={"trip_id": trip_id, "current_location": {"lat": 18.6100, "lon": 73.7700}, "reason": "deviation"},
    )
    assert reroute.status_code == 200
    assert client.get("/api/v1/trips/active").json()["reroute_count"] == 1

    # End trip clears active state and computes actual consumption
    end = client.post(
        "/api/v1/trips/end",
        json={"trip_id": trip_id, "ending_energy_level": 12.6, "actual_distance_km": 14.8},
    )
    assert end.status_code == 200
    assert end.json()["status"] == "completed"
    assert end.json()["actual_energy_consumed"] == pytest.approx(2.4, abs=0.01)
    assert client.get("/api/v1/trips/active").json() is None

    # Unknown trip ID returns clean 404
    missing = client.post(
        "/api/v1/trips/end",
        json={"trip_id": "00000000-0000-0000-0000-000000000099"},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "trip_not_found"


# ---------------------------------------------------------------------------
# 8. Resilience
# ---------------------------------------------------------------------------


def test_valhalla_outage_returns_503_structured_error():
    client = _make_client(
        valhalla=_StubValhalla(error=ExternalServiceError("valhalla", "connection refused"))
    )
    resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1]},
            "vehicle_inline": _petrol_2w_payload(),
        },
    )
    assert resp.status_code == 503
    assert resp.json()["code"] == "valhalla_unavailable"


def test_overpass_and_redis_outages_do_not_crash_routing_or_trips():
    client = _make_client(
        overpass=_StubOverpass(error=ExternalServiceError("overpass", "rate limited", status_code=429)),
        redis=_DummyRedis(fail_all=True),
    )
    # Direct reachable route still succeeds despite Overpass & Redis outage
    plan_ok = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1]},
            "vehicle_inline": _petrol_2w_payload(current_level=3.5),
        },
    )
    assert plan_ok.status_code == 200
    assert plan_ok.json()["candidates"][0]["feasibility_status"] == "feasible"

    # Trip start/active still works via in-memory fallback when Redis fails
    poly = encode_polyline6([SHIVAJINAGAR, HINJAWADI])
    start = client.post(
        "/api/v1/trips/start",
        json={
            "origin": {"lat": SHIVAJINAGAR[0], "lon": SHIVAJINAGAR[1]},
            "destination": {"lat": HINJAWADI[0], "lon": HINJAWADI[1]},
            "starting_energy_level": 3.5,
            "energy_unit": "L",
            "estimated_distance_km": 14.2,
            "estimated_duration_s": 1680.0,
            "estimated_energy_consumed": 0.35,
            "encoded_polyline": poly,
        },
    )
    assert start.status_code == 200
    assert client.get("/api/v1/trips/active").json()["trip_id"] == start.json()["trip_id"]
    # Clean up in-memory state
    client.post("/api/v1/trips/end", json={"trip_id": start.json()["trip_id"]})


def test_photon_outage_returns_503_cleanly(monkeypatch):
    from app.integrations.photon.client import PhotonClient

    async def _boom(self, *_args, **_kwargs):
        raise ExternalServiceError("photon", "upstream down")

    monkeypatch.setattr(PhotonClient, "search", _boom)
    client = _make_client()
    resp = client.get("/api/v1/geocode/search", params={"q": "Baner Pune"})
    assert resp.status_code == 503
    assert resp.json()["code"] == "photon_unavailable"
