from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.integrations.valhalla.client import ValhallaManeuver
from app.services.ml.predictor import EnergyResidualPredictor


@dataclass
class VehicleEnergySpec:
    """Normalized vehicle parameters consumed by the energy engine and station optimizer."""

    category: str
    powertrain: str  # petrol | electric
    capacity: float  # L (petrol) or kWh (EV)
    current_level: float  # L or kWh
    efficiency_value: float  # km/L (petrol) or kWh/km (EV)
    reserve_threshold_pct: float = 15.0
    ev_connectors: list[str] = field(default_factory=list)
    compatible_fuels: list[str] = field(default_factory=list)
    max_charging_kw: float | None = None
    # Calibration coefficients (extensible for ML/telemetry calibration)
    city_factor: float = 1.05
    highway_factor: float = 0.94
    traffic_factor_multiplier: float = 0.25
    gradient_uphill_factor: float = 0.08
    regen_efficiency: float = 0.0
    aux_load_kw: float = 0.0

    @property
    def energy_unit(self) -> str:
        return "kWh" if self.powertrain == "electric" else "L"

    @property
    def reserve_level(self) -> float:
        return round(self.capacity * (self.reserve_threshold_pct / 100.0), 4)

    @property
    def usable_energy(self) -> float:
        return max(0.0, self.current_level - self.reserve_level)


@dataclass
class SegmentEnergyResult:
    sequence_order: int
    distance_km: float
    duration_s: float
    traffic_adjusted_duration_s: float
    avg_speed_kmh: float
    traffic_ratio: float | None
    gradient_pct: float
    estimated_energy: float
    cumulative_energy: float
    instruction: str | None = None


@dataclass
class RouteEnergyEvaluation:
    total_energy: float
    baseline_energy: float
    ml_correction: float
    energy_unit: str
    starting_energy: float
    reserve_energy: float
    remaining_energy: float
    usable_remaining_energy: float
    feasibility_status: str  # feasible | feasible_with_stops | infeasible
    shortfall_energy: float
    estimation_method: str
    ml_model_version: str | None
    segments: list[SegmentEnergyResult]
    assumptions: dict[str, Any]


def estimate_base_segment_energy(
    spec: VehicleEnergySpec,
    distance_km: float,
) -> float:
    """Pure formula baseline:
    - Petrol: Fuel consumed (L) = Distance (km) / Mileage (km/L)
    - EV: Energy consumed (kWh) = Distance (km) * Consumption (kWh/km)
    """
    if distance_km <= 0.0:
        return 0.0
    if spec.powertrain in ("petrol", "diesel"):
        if spec.efficiency_value <= 0:
            raise ValueError("Petrol mileage (km/L) must be positive")
        return distance_km / spec.efficiency_value
    return distance_km * spec.efficiency_value


def _speed_efficiency_multiplier(spec: VehicleEnergySpec, avg_speed_kmh: float) -> float:
    """Lightweight physics-informed multiplier differentiating stop-go urban vs steady speeds."""
    if avg_speed_kmh <= 0:
        return spec.city_factor
    if spec.powertrain == "electric":
        # EVs are very efficient in moderate urban speeds (25-55 km/h), slightly higher draw at high highway speeds
        if avg_speed_kmh < 20:
            return 1.04
        if avg_speed_kmh <= 55:
            return 0.96
        if avg_speed_kmh <= 80:
            return 1.02
        return 1.15
    # Petrol engines burn more per km in slow urban crawl, peak around 50-80 km/h
    if avg_speed_kmh < 20:
        return max(spec.city_factor, 1.18)
    if avg_speed_kmh <= 40:
        return spec.city_factor
    if avg_speed_kmh <= 80:
        return spec.highway_factor
    return 1.06


def evaluate_segment_energy(
    spec: VehicleEnergySpec,
    *,
    distance_km: float,
    duration_s: float,
    traffic_ratio: float | None = None,
    gradient_pct: float = 0.0,
    predictor: EnergyResidualPredictor | None = None,
) -> tuple[float, float, float, float]:
    """Compute segment energy consumption returning (final, baseline, ml_delta, avg_speed_kmh)."""
    baseline = estimate_base_segment_energy(spec, distance_km)
    if distance_km <= 0.0:
        return 0.0, 0.0, 0.0, 0.0

    # Traffic adjustment: traffic_ratio = current_speed / free_flow_speed (<= 1.0 means congestion)
    effective_duration_s = duration_s
    congestion_penalty = 0.0
    if traffic_ratio is not None and 0.05 <= traffic_ratio < 1.0:
        effective_duration_s = duration_s / traffic_ratio
        # Congestion increases consumption (stronger for ICE idling than EV)
        severity = 1.0 - traffic_ratio
        multiplier = spec.traffic_factor_multiplier * (0.55 if spec.powertrain == "electric" else 1.0)
        congestion_penalty = severity * multiplier

    avg_speed_kmh = (distance_km / (effective_duration_s / 3600.0)) if effective_duration_s > 0 else 30.0
    speed_factor = _speed_efficiency_multiplier(spec, avg_speed_kmh)

    gradient_factor = 1.0
    if gradient_pct > 0.0:
        gradient_factor += gradient_pct * spec.gradient_uphill_factor
    elif gradient_pct < 0.0 and spec.powertrain == "electric":
        gradient_factor -= min(0.25, abs(gradient_pct) * spec.regen_efficiency * 0.1)

    adjusted = baseline * speed_factor * (1.0 + congestion_penalty) * max(0.5, gradient_factor)

    # Auxiliary load (e.g. EV AC/heater) scaled by travel time
    if spec.powertrain == "electric" and spec.aux_load_kw > 0.0 and effective_duration_s > 0.0:
        adjusted += spec.aux_load_kw * (effective_duration_s / 3600.0)

    ml_delta = 0.0
    if predictor is not None and predictor.is_active:
        features = {
            "distance_km": distance_km,
            "duration_s": effective_duration_s,
            "avg_speed_kmh": avg_speed_kmh,
            "traffic_ratio": traffic_ratio if traffic_ratio is not None else 1.0,
            "gradient_pct": gradient_pct,
            "efficiency_value": spec.efficiency_value,
            "is_electric": 1.0 if spec.powertrain == "electric" else 0.0,
            "is_two_wheeler": 1.0 if "two_wheeler" in spec.category else 0.0,
            "baseline_energy": adjusted,
        }
        ml_delta = predictor.predict_residual(features)

    final_energy = max(0.0, adjusted + ml_delta)
    return final_energy, baseline, ml_delta, avg_speed_kmh


def classify_direct_feasibility(
    starting_energy: float,
    reserve_energy: float,
    estimated_energy: float,
) -> tuple[str, float, float]:
    """Determine if a route is reachable directly while respecting reserve threshold.

    Returns (status, remaining_energy, shortfall_energy).
    Status here is 'feasible' if remaining >= reserve, otherwise 'infeasible'
    (caller upgrades to 'feasible_with_stops' only after station optimizer finds valid stops).
    """
    remaining = starting_energy - estimated_energy
    usable_remaining = remaining - reserve_energy
    if usable_remaining >= 0.0:
        return "feasible", remaining, 0.0
    return "infeasible", remaining, abs(usable_remaining)


def evaluate_route_energy(
    spec: VehicleEnergySpec,
    *,
    total_distance_km: float,
    total_duration_s: float,
    maneuvers: list[ValhallaManeuver] | None = None,
    traffic_ratio: float | None = None,
    gradient_pct: float = 0.0,
    predictor: EnergyResidualPredictor | None = None,
) -> RouteEnergyEvaluation:
    """Evaluate energy consumption across all route segments and check reserve constraints."""
    segments: list[SegmentEnergyResult] = []
    cumulative = 0.0
    total_baseline = 0.0
    total_ml_delta = 0.0

    valid_maneuvers = [m for m in (maneuvers or []) if m.distance_km > 0.0]
    if valid_maneuvers:
        for idx, m in enumerate(valid_maneuvers):
            adj_dur = m.duration_s
            if traffic_ratio is not None and 0.05 <= traffic_ratio < 1.0:
                adj_dur = m.duration_s / traffic_ratio
            seg_energy, seg_base, seg_ml, avg_speed = evaluate_segment_energy(
                spec,
                distance_km=m.distance_km,
                duration_s=m.duration_s,
                traffic_ratio=traffic_ratio,
                gradient_pct=gradient_pct,
                predictor=predictor,
            )
            cumulative += seg_energy
            total_baseline += seg_base
            total_ml_delta += seg_ml
            segments.append(
                SegmentEnergyResult(
                    sequence_order=idx,
                    distance_km=round(m.distance_km, 4),
                    duration_s=round(m.duration_s, 1),
                    traffic_adjusted_duration_s=round(adj_dur, 1),
                    avg_speed_kmh=round(avg_speed, 1),
                    traffic_ratio=traffic_ratio,
                    gradient_pct=gradient_pct,
                    estimated_energy=round(seg_energy, 4),
                    cumulative_energy=round(cumulative, 4),
                    instruction=m.instruction,
                )
            )
    else:
        adj_dur = total_duration_s
        if traffic_ratio is not None and 0.05 <= traffic_ratio < 1.0:
            adj_dur = total_duration_s / traffic_ratio
        seg_energy, seg_base, seg_ml, avg_speed = evaluate_segment_energy(
            spec,
            distance_km=total_distance_km,
            duration_s=total_duration_s,
            traffic_ratio=traffic_ratio,
            gradient_pct=gradient_pct,
            predictor=predictor,
        )
        cumulative = seg_energy
        total_baseline = seg_base
        total_ml_delta = seg_ml
        segments.append(
            SegmentEnergyResult(
                sequence_order=0,
                distance_km=round(total_distance_km, 4),
                duration_s=round(total_duration_s, 1),
                traffic_adjusted_duration_s=round(adj_dur, 1),
                avg_speed_kmh=round(avg_speed, 1),
                traffic_ratio=traffic_ratio,
                gradient_pct=gradient_pct,
                estimated_energy=round(seg_energy, 4),
                cumulative_energy=round(cumulative, 4),
                instruction="Follow route to destination",
            )
        )

    reserve_energy = spec.reserve_level
    status, remaining, shortfall = classify_direct_feasibility(
        starting_energy=spec.current_level,
        reserve_energy=reserve_energy,
        estimated_energy=cumulative,
    )

    ml_version = predictor.model_version if (predictor is not None and predictor.is_active) else None
    method = (
        f"formula_segment_v1+lightgbm_residual:{ml_version}"
        if ml_version
        else "formula_segment_v1"
    )

    return RouteEnergyEvaluation(
        total_energy=round(cumulative, 4),
        baseline_energy=round(total_baseline, 4),
        ml_correction=round(total_ml_delta, 4),
        energy_unit=spec.energy_unit,
        starting_energy=round(spec.current_level, 4),
        reserve_energy=round(reserve_energy, 4),
        remaining_energy=round(remaining, 4),
        usable_remaining_energy=round(remaining - reserve_energy, 4),
        feasibility_status=status,
        shortfall_energy=round(shortfall, 4),
        estimation_method=method,
        ml_model_version=ml_version,
        segments=segments,
        assumptions={
            "powertrain": spec.powertrain,
            "formula": "distance / mileage" if spec.powertrain in ("petrol", "diesel") else "distance * consumption_per_km",
            "efficiency_value": spec.efficiency_value,
            "reserve_threshold_pct": spec.reserve_threshold_pct,
            "speed_adjustment": True,
            "traffic_applied": traffic_ratio is not None,
            "traffic_ratio": traffic_ratio,
            "elevation_data_source": "flat_default_0pct",
            "ml_active": ml_version is not None,
        },
    )


def estimate_max_range_km(spec: VehicleEnergySpec) -> dict[str, float | str]:
    """Calculate total and usable range from current energy level under baseline formula."""
    if spec.powertrain in ("petrol", "diesel"):
        total_km = spec.current_level * spec.efficiency_value
        usable_km = spec.usable_energy * spec.efficiency_value
    else:
        total_km = spec.current_level / spec.efficiency_value if spec.efficiency_value > 0 else 0.0
        usable_km = spec.usable_energy / spec.efficiency_value if spec.efficiency_value > 0 else 0.0

    return {
        "energy_unit": spec.energy_unit,
        "current_level": round(spec.current_level, 3),
        "reserve_level": round(spec.reserve_level, 3),
        "usable_energy": round(spec.usable_energy, 3),
        "estimated_total_range_km": round(total_km, 2),
        "estimated_usable_range_km": round(usable_km, 2),
    }
