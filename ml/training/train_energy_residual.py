"""Reproducible LightGBM residual energy-correction training pipeline.

Approach:
    Final energy estimate = Baseline formula estimate + Predicted residual error
    target_residual = actual_energy - baseline_energy

Usage (once real trip telemetry CSV/Parquet data has been collected):
    python ml/training/train_energy_residual.py \
        --data ml/datasets/trip_segments.csv \
        --version v2026_12_25 \
        --out-dir ml/models
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.model_selection import train_test_split

from schema import REQUIRED_FEATURE_COLUMNS, TARGET_COLUMN, validate_training_dataframe


def train_model(data_path: Path, version: str, out_dir: Path, test_size: float = 0.2) -> dict:
    if not data_path.exists():
        raise FileNotFoundError(
            f"Dataset not found at {data_path}. Real telemetry data is required; "
            "SkipTraffic does not fabricate synthetic datasets to claim accuracy."
        )

    if data_path.suffix.lower() == ".parquet":
        df = pd.read_parquet(data_path)
    else:
        df = pd.read_csv(data_path)

    clean = validate_training_dataframe(df)
    X = clean[REQUIRED_FEATURE_COLUMNS]
    y_residual = clean[TARGET_COLUMN] - clean["baseline_energy"]

    X_train, X_test, y_train, y_test, base_train, base_test, actual_train, actual_test = (
        train_test_split(
            X,
            y_residual,
            clean["baseline_energy"],
            clean[TARGET_COLUMN],
            test_size=test_size,
            random_state=42,
        )
    )

    model = lgb.LGBMRegressor(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=42,
        verbose=-1,
    )
    model.fit(X_train, y_train)

    pred_residual = model.predict(X_test)
    pred_total = np.clip(base_test.to_numpy() + pred_residual, 0.0, None)

    baseline_mae = float(mean_absolute_error(actual_test, base_test))
    hybrid_mae = float(mean_absolute_error(actual_test, pred_total))
    baseline_rmse = float(root_mean_squared_error(actual_test, base_test))
    hybrid_rmse = float(root_mean_squared_error(actual_test, pred_total))

    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / f"energy_residual_{version}.joblib"
    meta_path = out_dir / f"energy_residual_{version}.meta.json"

    joblib.dump(model, model_path)
    metadata = {
        "version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset_path": str(data_path),
        "train_rows": int(len(X_train)),
        "holdout_rows": int(len(X_test)),
        "features": REQUIRED_FEATURE_COLUMNS,
        "metrics_holdout": {
            "baseline_mae": round(baseline_mae, 5),
            "hybrid_mae": round(hybrid_mae, 5),
            "baseline_rmse": round(baseline_rmse, 5),
            "hybrid_rmse": round(hybrid_rmse, 5),
            "mae_improvement_pct": round(((baseline_mae - hybrid_mae) / max(baseline_mae, 1e-9)) * 100.0, 2),
        },
        "recommended_for_production": hybrid_mae < baseline_mae,
    }
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description="Train SkipTraffic LightGBM residual energy model.")
    parser.add_argument("--data", type=Path, required=True, help="Path to real telemetry CSV/Parquet.")
    parser.add_argument("--version", type=str, required=True, help="Model version tag.")
    parser.add_argument("--out-dir", type=Path, default=Path("ml/models"))
    args = parser.parse_args()
    report = train_model(args.data, args.version, args.out_dir)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
