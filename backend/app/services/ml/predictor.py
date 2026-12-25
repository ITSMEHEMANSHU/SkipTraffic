from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

ENERGY_FEATURE_COLUMNS = [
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


class EnergyResidualPredictor:
    """Formula-first ML residual predictor.

    Final energy = Baseline formula estimate + predicted estimation error.
    Safely returns 0.0 correction (pure formula baseline) unless ML is enabled
    and a valid versioned LightGBM model artifact is present on disk.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._model: Any = None
        self._version: str | None = None
        self._metadata: dict[str, Any] = {}
        if self.settings.ml_enabled:
            self._load_model()

    @property
    def is_active(self) -> bool:
        return self._model is not None

    @property
    def model_version(self) -> str | None:
        return self._version

    def _load_model(self) -> None:
        model_dir = Path(self.settings.ml_model_dir)
        version = self.settings.ml_energy_model_version.strip()
        if not version or not model_dir.exists():
            logger.info("ML enabled but no model version/dir configured; using formula baseline.")
            return

        model_path = model_dir / f"energy_residual_{version}.joblib"
        meta_path = model_dir / f"energy_residual_{version}.meta.json"
        if not model_path.exists():
            logger.warning("ML model artifact %s not found; falling back to formula baseline.", model_path)
            return

        try:
            import joblib  # Local import keeps startup fast when ML is disabled

            self._model = joblib.load(model_path)
            self._version = version
            if meta_path.exists():
                self._metadata = json.loads(meta_path.read_text(encoding="utf-8"))
            logger.info("Loaded LightGBM energy residual model version=%s", version)
        except Exception as exc:
            logger.warning("Failed to load ML model %s: %s; using formula baseline.", model_path, exc)
            self._model = None
            self._version = None

    def predict_residual(self, features: dict[str, float]) -> float:
        """Predict additive residual energy correction (L or kWh)."""
        if self._model is None:
            return 0.0
        try:
            row = [[float(features.get(col, 0.0)) for col in ENERGY_FEATURE_COLUMNS]]
            pred = float(self._model.predict(row)[0])
            # Clamp correction to avoid wild extrapolation (+/- 40% of baseline)
            baseline = abs(float(features.get("baseline_energy", 0.0)))
            max_delta = max(0.05, baseline * 0.4)
            return max(-max_delta, min(max_delta, pred))
        except Exception as exc:
            logger.warning("ML residual prediction failed: %s; returning 0.0", exc)
            return 0.0
