from __future__ import annotations

import pandas as pd

REQUIRED_FEATURE_COLUMNS = [
    "distance_km",
    "duration_s",
    "avg_speed_kmh",
    "traffic_ratio",
    "gradient_pct",
    "efficiency_value",
    "is_electric",
    "is_two_wheeler",
    "baseline_energy",
]
TARGET_COLUMN = "actual_energy"


def validate_training_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Validate real trip telemetry dataset before LightGBM residual training."""
    missing = [c for c in [*REQUIRED_FEATURE_COLUMNS, TARGET_COLUMN] if c not in df.columns]
    if missing:
        raise ValueError(f"Training dataset missing required columns: {missing}")

    clean = df.dropna(subset=[*REQUIRED_FEATURE_COLUMNS, TARGET_COLUMN]).copy()
    if clean.empty:
        raise ValueError("Training dataset contains zero valid rows after dropping nulls.")

    if (clean["distance_km"] <= 0).any():
        raise ValueError("distance_km must be strictly positive for all training rows.")
    if (clean[TARGET_COLUMN] < 0).any():
        raise ValueError("actual_energy cannot be negative.")
    if len(clean) < 30:
        raise ValueError(
            f"Insufficient real training rows ({len(clean)} < 30). "
            "Collect more trip logs before training; keep formula baseline active."
        )
    return clean
