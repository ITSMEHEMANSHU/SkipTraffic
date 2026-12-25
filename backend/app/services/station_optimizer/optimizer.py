from __future__ import annotations

from dataclasses import dataclass, field

from app.integrations.valhalla.polyline import haversine_km
from app.schemas.station import StationSchema, StopPlanSchema
from app.services.energy.engine import (
    VehicleEnergySpec,
    classify_direct_feasibility,
    estimate_base_segment_energy,
)
from app.services.station_optimizer.discovery import filter_compatible_stations

# Assumed road detour multiplier when estimating station access via haversine distance
ROAD_DETOUR_FACTOR = 1.28
# Conservative city speed fallback for detour time estimate (km/h)
DEFAULT_URBAN_SPEED_KMH = 26.0
# Assumed petrol pump replenishment stop duration (seconds)
DEFAULT_PETROL_STOP_DURATION_S = 300.0
# Default EV target SOC after charging stop (80% avoids slow CC/CV tail)
DEFAULT_EV_TARGET_SOC_RATIO = 0.85
DEFAULT_PETROL_TARGET_RATIO = 0.95
MAX_STOPS = 5


@dataclass
class OptimizationResult:
    algorithm: str
    feasible: bool
    feasibility_status: str  # feasible | feasible_with_stops | infeasible
    stops: list[StopPlanSchema] = field(default_factory=list)
    total_distance_km: float = 0.0
    total_drive_duration_s: float = 0.0
    total_replenish_duration_s: float = 0.0
    estimated_total_energy: float = 0.0
    remaining_energy_at_destination: float = 0.0
    energy_unit: str = "kWh"
    notes: list[str] = field(default_factory=list)


def _road_distance_estimate_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    return haversine_km(lat1, lon1, lat2, lon2) * ROAD_DETOUR_FACTOR


def _assumed_charging_power_kw(station: StationSchema, spec: VehicleEnergySpec) -> float:
    """Pick the best compatible charging power capped by the vehicle's max charging kW."""
    connector_powers = [c.power_kw for c in station.connectors if c.power_kw and c.power_kw > 0]
    if connector_powers:
        station_kw = max(connector_powers)
    elif spec.category == "electric_two_wheeler":
        station_kw = 3.3
    else:
        station_kw = 22.0

    if spec.max_charging_kw and spec.max_charging_kw > 0:
        return min(station_kw, spec.max_charging_kw)
    if spec.category == "electric_two_wheeler":
        return min(station_kw, 4.0)
    return station_kw


def _estimate_replenish(
    spec: VehicleEnergySpec,
    station: StationSchema,
    energy_on_arrival: float,
    energy_needed_for_rest: float,
) -> tuple[float, float, float, float | None]:
    """Return (replenish_amount, energy_on_departure, duration_s, charging_kw_assumed)."""
    if spec.powertrain in ("petrol", "diesel"):
        target = min(spec.capacity, max(spec.capacity * DEFAULT_PETROL_TARGET_RATIO, energy_needed_for_rest + spec.reserve_level))
        replenish = max(0.0, target - energy_on_arrival)
        return replenish, energy_on_arrival + replenish, DEFAULT_PETROL_STOP_DURATION_S, None

    # EV: charge to at least what's needed + reserve, capped at 85% (or 100% if trip strictly requires it)
    default_target = spec.capacity * DEFAULT_EV_TARGET_SOC_RATIO
    required_target = energy_needed_for_rest + spec.reserve_level
    target = min(spec.capacity, max(default_target, required_target))
    replenish = max(0.0, target - energy_on_arrival)
    kw = _assumed_charging_power_kw(station, spec)
    # Apply 0.90 charging efficiency factor
    effective_kw = max(1.0, kw * 0.90)
    duration_s = (replenish / effective_kw) * 3600.0
    return replenish, energy_on_arrival + replenish, duration_s, kw


def optimise_station_stops(
    *,
    origin: tuple[float, float],
    destination: tuple[float, float],
    spec: VehicleEnergySpec,
    candidate_stations: list[StationSchema],
    base_distance_km: float | None = None,
    base_duration_s: float | None = None,
    base_energy: float | None = None,
) -> OptimizationResult:
    """Heuristic greedy forward-progress station stop optimizer.

    Algorithm:
    1. Check direct reachability (respecting reserve threshold).
    2. Filter candidate stations by powertrain and connector/fuel compatibility.
    3. Repeatedly evaluate all reachable unvisited stations that reduce remaining
       distance to the destination without dipping below the reserve threshold.
    4. Score candidates by forward progress per unit detour distance, pick best.
    5. Estimate replenishment amount & duration, update vehicle energy state, and
       recheck destination reachability until reachable or MAX_STOPS / no valid station.

    Note: This is a documented heuristic algorithm, not globally optimal RCSPP.
    """
    notes: list[str] = [
        "Heuristic greedy forward-progress stop optimisation (not globally optimal RCSPP)."
    ]
    direct_dist = (
        base_distance_km
        if base_distance_km is not None
        else _road_distance_estimate_km(origin[0], origin[1], destination[0], destination[1])
    )
    direct_dur = (
        base_duration_s
        if base_duration_s is not None
        else (direct_dist / DEFAULT_URBAN_SPEED_KMH) * 3600.0
    )
    direct_energy = (
        base_energy
        if base_energy is not None
        else estimate_base_segment_energy(spec, direct_dist)
    )

    reserve = spec.reserve_level
    status, rem, _ = classify_direct_feasibility(spec.current_level, reserve, direct_energy)
    if status == "feasible":
        return OptimizationResult(
            algorithm="greedy_forward_heuristic_v1",
            feasible=True,
            feasibility_status="feasible",
            stops=[],
            total_distance_km=round(direct_dist, 3),
            total_drive_duration_s=round(direct_dur, 1),
            total_replenish_duration_s=0.0,
            estimated_total_energy=round(direct_energy, 4),
            remaining_energy_at_destination=round(rem, 4),
            energy_unit=spec.energy_unit,
            notes=["Destination is reachable without refuelling/charging stops."],
        )

    compatible = filter_compatible_stations(
        candidate_stations,
        powertrain=spec.powertrain,
        required_connectors=spec.ev_connectors if spec.powertrain == "electric" else None,
        required_fuels=spec.compatible_fuels if spec.powertrain in ("petrol", "diesel") else None,
    )
    if not compatible:
        notes.append(
            f"No compatible {spec.powertrain} stations found for vehicle requirements."
        )
        return OptimizationResult(
            algorithm="greedy_forward_heuristic_v1",
            feasible=False,
            feasibility_status="infeasible",
            total_distance_km=round(direct_dist, 3),
            total_drive_duration_s=round(direct_dur, 1),
            estimated_total_energy=round(direct_energy, 4),
            remaining_energy_at_destination=round(rem, 4),
            energy_unit=spec.energy_unit,
            notes=notes,
        )

    cur_lat, cur_lon = origin
    cur_energy = spec.current_level
    visited_ids: set[str] = set()
    selected_stops: list[StopPlanSchema] = []
    accum_dist = 0.0
    accum_drive_s = 0.0
    accum_replenish_s = 0.0
    accum_energy = 0.0

    # Calibration multiplier between pure formula and route's adjusted energy rate
    base_formula_direct = max(1e-6, estimate_base_segment_energy(spec, direct_dist))
    energy_scale = direct_energy / base_formula_direct if base_energy is not None else 1.0
    energy_scale = max(0.7, min(1.8, energy_scale))

    for step in range(1, MAX_STOPS + 1):
        rem_dist_to_dest = _road_distance_estimate_km(cur_lat, cur_lon, destination[0], destination[1])
        rem_energy_to_dest = estimate_base_segment_energy(spec, rem_dist_to_dest) * energy_scale
        cur_status, cur_rem_after_dest, _ = classify_direct_feasibility(
            cur_energy, reserve, rem_energy_to_dest
        )
        if cur_status == "feasible":
            accum_dist += rem_dist_to_dest
            accum_drive_s += (rem_dist_to_dest / DEFAULT_URBAN_SPEED_KMH) * 3600.0
            accum_energy += rem_energy_to_dest
            notes.append(f"Feasible with {len(selected_stops)} planned stop(s).")
            return OptimizationResult(
                algorithm="greedy_forward_heuristic_v1",
                feasible=True,
                feasibility_status="feasible_with_stops" if selected_stops else "feasible",
                stops=selected_stops,
                total_distance_km=round(accum_dist, 3),
                total_drive_duration_s=round(accum_drive_s, 1),
                total_replenish_duration_s=round(accum_replenish_s, 1),
                estimated_total_energy=round(accum_energy, 4),
                remaining_energy_at_destination=round(cur_rem_after_dest, 4),
                energy_unit=spec.energy_unit,
                notes=notes,
            )

        best_candidate: tuple[float, StationSchema, float, float, float, float] | None = None
        for st in compatible:
            if st.external_id in visited_ids:
                continue
            leg_to_st_km = _road_distance_estimate_km(cur_lat, cur_lon, st.latitude, st.longitude)
            leg_to_st_energy = estimate_base_segment_energy(spec, leg_to_st_km) * energy_scale
            # Must reach station strictly at or above reserve threshold
            if cur_energy - leg_to_st_energy < reserve:
                continue

            st_to_dest_km = _road_distance_estimate_km(st.latitude, st.longitude, destination[0], destination[1])
            detour_km = max(0.0, (leg_to_st_km + st_to_dest_km) - rem_dist_to_dest)
            # Require either genuine forward progress OR first-stop lifeline if very low energy
            makes_progress = st_to_dest_km < rem_dist_to_dest - 0.1
            if not makes_progress and detour_km > max(3.0, rem_dist_to_dest * 0.25):
                continue

            # Prefer stations closer to destination with low detour
            score = st_to_dest_km + (detour_km * 1.6)
            if best_candidate is None or score < best_candidate[0]:
                best_candidate = (score, st, leg_to_st_km, leg_to_st_energy, st_to_dest_km, detour_km)

        if best_candidate is None:
            notes.append(
                f"Unable to reach any compatible station from ({cur_lat:.4f}, {cur_lon:.4f}) "
                f"while maintaining {reserve:.2f} {spec.energy_unit} reserve."
            )
            return OptimizationResult(
                algorithm="greedy_forward_heuristic_v1",
                feasible=False,
                feasibility_status="infeasible",
                stops=selected_stops,
                total_distance_km=round(accum_dist + rem_dist_to_dest, 3),
                total_drive_duration_s=round(accum_drive_s + (rem_dist_to_dest / DEFAULT_URBAN_SPEED_KMH) * 3600.0, 1),
                total_replenish_duration_s=round(accum_replenish_s, 1),
                estimated_total_energy=round(accum_energy + rem_energy_to_dest, 4),
                remaining_energy_at_destination=round(cur_rem_after_dest, 4),
                energy_unit=spec.energy_unit,
                notes=notes,
            )

        _, chosen_st, leg_km, leg_energy, st_to_dest_km, detour_km = best_candidate
        energy_on_arrival = cur_energy - leg_energy
        energy_needed_after = estimate_base_segment_energy(spec, st_to_dest_km) * energy_scale
        replenish_amt, energy_on_dep, replenish_s, kw_assumed = _estimate_replenish(
            spec, chosen_st, energy_on_arrival, energy_needed_after
        )
        detour_s = (detour_km / DEFAULT_URBAN_SPEED_KMH) * 3600.0

        reason = (
            f"Reachable with {energy_on_arrival:.2f} {spec.energy_unit} remaining "
            f"(>= {reserve:.2f} {spec.energy_unit} reserve); adds ~{detour_km:.1f} km detour "
            f"to replenish {replenish_amt:.2f} {spec.energy_unit}."
        )
        if chosen_st.availability_status == "unknown":
            reason += " Availability unconfirmed (OSM-mapped)."

        selected_stops.append(
            StopPlanSchema(
                sequence_order=step,
                station=chosen_st,
                detour_distance_km=round(detour_km, 2),
                detour_duration_s=round(detour_s, 1),
                energy_on_arrival=round(energy_on_arrival, 3),
                energy_on_departure=round(energy_on_dep, 3),
                replenish_amount=round(replenish_amt, 3),
                replenish_duration_s=round(replenish_s, 1),
                energy_unit=spec.energy_unit,
                reason=reason,
                charging_power_kw_assumed=kw_assumed,
            )
        )
        visited_ids.add(chosen_st.external_id)
        accum_dist += leg_km
        accum_drive_s += (leg_km / DEFAULT_URBAN_SPEED_KMH) * 3600.0
        accum_replenish_s += replenish_s
        accum_energy += leg_energy
        cur_lat, cur_lon = chosen_st.latitude, chosen_st.longitude
        cur_energy = energy_on_dep

    notes.append(f"Reached maximum stop limit ({MAX_STOPS}) without reaching destination.")
    final_rem_km = _road_distance_estimate_km(cur_lat, cur_lon, destination[0], destination[1])
    final_rem_energy = estimate_base_segment_energy(spec, final_rem_km) * energy_scale
    return OptimizationResult(
        algorithm="greedy_forward_heuristic_v1",
        feasible=False,
        feasibility_status="infeasible",
        stops=selected_stops,
        total_distance_km=round(accum_dist + final_rem_km, 3),
        total_drive_duration_s=round(accum_drive_s + (final_rem_km / DEFAULT_URBAN_SPEED_KMH) * 3600.0, 1),
        total_replenish_duration_s=round(accum_replenish_s, 1),
        estimated_total_energy=round(accum_energy + final_rem_energy, 4),
        remaining_energy_at_destination=round(cur_energy - final_rem_energy, 4),
        energy_unit=spec.energy_unit,
        notes=notes,
    )
