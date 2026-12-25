from __future__ import annotations

import pytest

from app.integrations.valhalla.client import ValhallaManeuver
from app.services.energy.engine import (
    VehicleEnergySpec,
    classify_direct_feasibility,
    estimate_base_segment_energy,
    estimate_max_range_km,
    evaluate_route_energy,
)


def _petrol_2w(level: float = 4.0) -> VehicleEnergySpec:
    return VehicleEnergySpec(
        category="petrol_two_wheeler",
        powertrain="petrol",
        capacity=5.3,
        current_level=level,
        efficiency_value=45.0,  # km/L
        reserve_threshold_pct=15.0,
        compatible_fuels=["petrol"],
    )


def _ev_2w(level: float = 3.0) -> VehicleEnergySpec:
    return VehicleEnergySpec(
        category="electric_two_wheeler",
        powertrain="electric",
        capacity=3.7,
        current_level=level,
        efficiency_value=0.032,  # kWh/km
        reserve_threshold_pct=15.0,
        ev_connectors=["Type2", "Indian 15A"],
        max_charging_kw=3.3,
        regen_efficiency=0.15,
    )


def _petrol_car(level: float = 10.0) -> VehicleEnergySpec:
    return VehicleEnergySpec(
        category="petrol_car",
        powertrain="petrol",
        capacity=40.0,
        current_level=level,
        efficiency_value=16.0,  # km/L
        reserve_threshold_pct=15.0,
        compatible_fuels=["petrol"],
    )


def _ev_car(level: float = 20.0) -> VehicleEnergySpec:
    return VehicleEnergySpec(
        category="electric_car",
        powertrain="electric",
        capacity=40.5,
        current_level=level,
        efficiency_value=0.145,  # kWh/km
        reserve_threshold_pct=15.0,
        ev_connectors=["CCS2", "Type2"],
        max_charging_kw=50.0,
        regen_efficiency=0.20,
        aux_load_kw=0.7,
    )


def test_base_formulas_petrol_and_ev():
    assert estimate_base_segment_energy(_petrol_2w(), 45.0) == pytest.approx(1.0)
    assert estimate_base_segment_energy(_petrol_car(), 32.0) == pytest.approx(2.0)
    assert estimate_base_segment_energy(_ev_2w(), 100.0) == pytest.approx(3.2)
    assert estimate_base_segment_energy(_ev_car(), 100.0) == pytest.approx(14.5)


def test_reserve_constraint_prevents_false_feasible():
    # Starting 10.0, reserve 2.0, consumption 8.5 -> remaining 1.5 (< reserve 2.0!)
    status, remaining, shortfall = classify_direct_feasibility(10.0, 2.0, 8.5)
    assert status == "infeasible"
    assert remaining == pytest.approx(1.5)
    assert shortfall == pytest.approx(0.5)

    # Exactly at reserve -> feasible
    status2, _, shortfall2 = classify_direct_feasibility(10.0, 2.0, 8.0)
    assert status2 == "feasible"
    assert shortfall2 == pytest.approx(0.0)


def test_segment_evaluation_and_traffic_penalty():
    car = _petrol_car(level=15.0)
    maneuvers = [
        ValhallaManeuver("Turn onto JM Road", 5.0, 450.0, 0, 10),
        ValhallaManeuver("Continue to Wakad", 12.0, 900.0, 10, 30),
    ]
    clear = evaluate_route_energy(car, total_distance_km=17.0, total_duration_s=1350.0, maneuvers=maneuvers)
    congested = evaluate_route_energy(
        car,
        total_distance_km=17.0,
        total_duration_s=1350.0,
        maneuvers=maneuvers,
        traffic_ratio=0.45,
    )
    assert len(clear.segments) == 2
    assert congested.total_energy > clear.total_energy
    assert clear.estimation_method == "formula_segment_v1"
    assert congested.assumptions["traffic_applied"] is True


def test_ev_regen_and_range_summary():
    ev = _ev_car(level=20.0)
    rng = estimate_max_range_km(ev)
    assert rng["energy_unit"] == "kWh"
    assert rng["reserve_level"] == pytest.approx(6.075, abs=0.01)
    assert rng["estimated_usable_range_km"] < rng["estimated_total_range_km"]

    uphill = evaluate_route_energy(ev, total_distance_km=20.0, total_duration_s=1800.0, gradient_pct=4.0)
    downhill = evaluate_route_energy(ev, total_distance_km=20.0, total_duration_s=1800.0, gradient_pct=-4.0)
    assert uphill.total_energy > downhill.total_energy


def test_low_fuel_two_wheeler_is_infeasible_directly():
    bike = _petrol_2w(level=1.0)  # reserve ~ 0.795L, usable ~ 0.205L (~9 km)
    ev = evaluate_route_energy(bike, total_distance_km=25.0, total_duration_s=2400.0)
    assert ev.feasibility_status == "infeasible"
    assert ev.shortfall_energy > 0.0
