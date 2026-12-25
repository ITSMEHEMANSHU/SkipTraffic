from __future__ import annotations

from app.schemas.station import StationConnectorSchema, StationSchema
from app.services.energy.engine import VehicleEnergySpec
from app.services.station_optimizer.discovery import filter_compatible_stations
from app.services.station_optimizer.optimizer import optimise_station_stops

# Pune coordinates: Shivajinagar -> Talegaon Dabhade (~36 km road approx)
SHIVAJINAGAR = (18.5308, 73.8475)
TALEGAON = (18.7350, 73.6764)


def _sample_stations() -> list[StationSchema]:
    return [
        StationSchema(
            external_id="osm:node:1",
            name="HPCL Petrol Pump Baner",
            station_type="petrol",
            latitude=18.5590,
            longitude=73.7868,
            fuel_types=["petrol", "diesel"],
            verification_status="mapped",
            availability_status="unknown",
        ),
        StationSchema(
            external_id="osm:node:2",
            name="CNG Only Station Wakad",
            station_type="petrol",
            latitude=18.5987,
            longitude=73.7611,
            fuel_types=["cng"],
            verification_status="mapped",
            availability_status="unknown",
        ),
        StationSchema(
            external_id="osm:node:3",
            name="Tata Power EV Wakad (CCS2)",
            station_type="ev",
            latitude=18.5975,
            longitude=73.7580,
            connectors=[StationConnectorSchema(connector_type="CCS2", power_kw=30.0, current_type="DC")],
            verification_status="mapped",
            availability_status="unknown",
        ),
        StationSchema(
            external_id="osm:node:4",
            name="CHAdeMO Only Charger",
            station_type="ev",
            latitude=18.5800,
            longitude=73.7700,
            connectors=[StationConnectorSchema(connector_type="CHAdeMO", power_kw=50.0, current_type="DC")],
            verification_status="mapped",
            availability_status="unknown",
        ),
        StationSchema(
            external_id="osm:node:5",
            name="Ather Grid Baner (Type2)",
            station_type="ev",
            latitude=18.5620,
            longitude=73.7810,
            connectors=[StationConnectorSchema(connector_type="Type2", power_kw=3.3, current_type="AC")],
            verification_status="mapped",
            availability_status="unknown",
        ),
    ]


def test_filter_compatibility_petrol_and_ev():
    stations = _sample_stations()
    petrol_ok = filter_compatible_stations(stations, powertrain="petrol", required_fuels=["petrol"])
    assert [s.external_id for s in petrol_ok] == ["osm:node:1"]

    ev_car_ok = filter_compatible_stations(stations, powertrain="electric", required_connectors=["CCS2"])
    assert [s.external_id for s in ev_car_ok] == ["osm:node:3"]

    ev_2w_ok = filter_compatible_stations(stations, powertrain="electric", required_connectors=["Type2"])
    assert [s.external_id for s in ev_2w_ok] == ["osm:node:5"]


def test_journey_reachable_without_stops():
    car = VehicleEnergySpec(
        category="petrol_car",
        powertrain="petrol",
        capacity=40.0,
        current_level=30.0,
        efficiency_value=16.0,
        reserve_threshold_pct=15.0,
        compatible_fuels=["petrol"],
    )
    res = optimise_station_stops(
        origin=SHIVAJINAGAR,
        destination=TALEGAON,
        spec=car,
        candidate_stations=_sample_stations(),
    )
    assert res.feasible is True
    assert res.feasibility_status == "feasible"
    assert res.stops == []


def test_petrol_two_wheeler_adds_compatible_stop():
    bike = VehicleEnergySpec(
        category="petrol_two_wheeler",
        powertrain="petrol",
        capacity=5.3,
        current_level=1.4,  # reserve ~ 0.795L, usable ~ 0.605L (~27 km), trip ~36 km -> needs stop
        efficiency_value=45.0,
        reserve_threshold_pct=15.0,
        compatible_fuels=["petrol"],
    )
    res = optimise_station_stops(
        origin=SHIVAJINAGAR,
        destination=TALEGAON,
        spec=bike,
        candidate_stations=_sample_stations(),
    )
    assert res.feasible is True
    assert res.feasibility_status == "feasible_with_stops"
    assert len(res.stops) == 1
    assert res.stops[0].station.external_id == "osm:node:1"
    assert res.stops[0].energy_on_arrival >= bike.reserve_level


def test_ev_car_adds_ccs2_stop_and_ignores_chademo():
    ev = VehicleEnergySpec(
        category="electric_car",
        powertrain="electric",
        capacity=40.5,
        current_level=9.0,  # reserve ~ 6.075 kWh, usable ~ 2.925 kWh (~20 km), trip ~36 km
        efficiency_value=0.145,
        reserve_threshold_pct=15.0,
        ev_connectors=["CCS2"],
        max_charging_kw=30.0,
    )
    res = optimise_station_stops(
        origin=SHIVAJINAGAR,
        destination=TALEGAON,
        spec=ev,
        candidate_stations=_sample_stations(),
    )
    assert res.feasible is True
    assert res.feasibility_status == "feasible_with_stops"
    assert len(res.stops) == 1
    assert res.stops[0].station.external_id == "osm:node:3"
    assert res.stops[0].charging_power_kw_assumed == 30.0
    assert res.stops[0].replenish_duration_s > 0


def test_no_compatible_station_returns_infeasible():
    ev = VehicleEnergySpec(
        category="electric_car",
        powertrain="electric",
        capacity=40.5,
        current_level=8.5,
        efficiency_value=0.145,
        reserve_threshold_pct=15.0,
        ev_connectors=["GB/T DC"],
    )
    res = optimise_station_stops(
        origin=SHIVAJINAGAR,
        destination=TALEGAON,
        spec=ev,
        candidate_stations=_sample_stations(),
    )
    assert res.feasible is False
    assert res.feasibility_status == "infeasible"
    assert any("No compatible" in n for n in res.notes)
