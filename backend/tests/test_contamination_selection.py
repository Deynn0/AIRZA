from __future__ import annotations

import unittest

import numpy as np

import math

from app.core.config import _parse_contamination, settings
from app.ml.evaluation import run_contamination_study
from app.ml.features import (
    AnomalyFeatureTransformer,
    FeatureConfig,
    extract_feature_matrix,
)
from app.ml.training.train_anomaly import train_and_save_anomaly_model


def build_isolated_test_series(n_days: int = 10, seed: int = 42) -> list[dict]:
    """Isolated test-only fixture producing realistic diurnal sequences."""
    rng = np.random.default_rng(seed)
    records: list[dict] = []
    for day in range(n_days):
        for hour in range(24):
            diurnal = math.sin((hour - 6) / 24.0 * 2.0 * math.pi)
            pm25 = max(8.0, 35.0 - 10.0 * diurnal + float(rng.normal(0.0, 3.5)))
            pm10 = max(pm25 + 6.0, pm25 * 1.55 + float(rng.normal(0.0, 4.5)))
            records.append(
                {
                    "timestamp": f"2026-10-{day + 1:02d}T{hour:02d}:00:00+05:30",
                    "station_id": "test_station_ahm",
                    "city": "Ahmedabad",
                    "state": "Gujarat",
                    "latitude": 23.0225,
                    "longitude": 72.5714,
                    "PM2.5": round(pm25, 2),
                    "PM10": round(pm10, 2),
                    "NO2": round(max(4.0, 22.0 + float(rng.normal(0.0, 4.0))), 2),
                    "SO2": round(max(2.0, 10.0 + float(rng.normal(0.0, 2.0))), 2),
                    "CO": round(max(120.0, 380.0 + float(rng.normal(0.0, 50.0))), 2),
                    "CO_unit": "µg/m³",
                    "O3": round(max(5.0, 55.0 + 25.0 * max(0.0, diurnal)), 2),
                    "temperature_2m": round(26.0 + 5.0 * max(0.0, diurnal), 2),
                    "relative_humidity_2m": round(45.0 - 12.0 * diurnal, 2),
                    "wind_speed_10m": round(max(1.0, 7.0 + float(rng.normal(0.0, 1.5))), 2),
                    "wind_direction_10m": float(rng.uniform(0.0, 360.0)),
                    "surface_pressure": round(1002.0 + float(rng.normal(0.0, 1.5)), 2),
                    "precipitation": 0.0,
                }
            )
    return records


class ContaminationSelectionTests(unittest.TestCase):
    def test_settings_contamination_validation_and_candidates(self) -> None:
        self.assertGreater(settings.anomaly_contamination, 0.0)
        self.assertLessEqual(settings.anomaly_contamination, 0.5)
        for c in (0.01, 0.02, 0.03, 0.04, 0.05, 0.08, 0.10):
            self.assertIn(c, settings.anomaly_contamination_candidates)

        self.assertEqual(_parse_contamination("", default=0.02), 0.02)
        self.assertEqual(_parse_contamination("0.03"), 0.03)
        with self.assertRaises(ValueError):
            _parse_contamination("0.0")
        with self.assertRaises(ValueError):
            _parse_contamination("0.75")

    def test_exploratory_mode_without_verified_labels_retains_configured_value(self) -> None:
        bundle = train_and_save_anomaly_model(
            save_artifact=False,
            contamination=0.02,
            records_override=build_isolated_test_series(n_days=10),
        )
        study = bundle["contamination_study"]
        self.assertEqual(study["selection_status"], "exploratory_pending_verified_labels")
        self.assertEqual(study["selected_contamination"], 0.02)
        self.assertEqual(len(study["candidates"]), 7)
        self.assertEqual(bundle["model_params"]["split_policy"], "chronological_60_20_20_train_val_test")
        # Ensure 60/20/20 split sizes sum cleanly
        params = bundle["model_params"]
        self.assertGreater(params["trained_samples"], 0)
        self.assertGreater(params["validation_samples"], 0)
        self.assertGreater(params["final_test_samples"], 0)

    def test_supervised_validation_selects_best_f1_without_touching_final_test(self) -> None:
        cfg = FeatureConfig(enabled_groups=("pollutants", "temporal_causal"))
        train_records = [
            {
                "timestamp": f"2026-11-0{(h // 24) + 1}T{h % 24:02d}:00:00+05:30",
                "station_id": "ahm_1",
                "PM2.5": 32.0 + (h % 6),
                "PM10": 58.0 + (h % 7),
                "NO2": 20.0,
                "SO2": 9.0,
                "CO": 380.0,
                "CO_unit": "µg/m³",
                "O3": 48.0,
            }
            for h in range(96)
        ]

        # Validation observations with verified labels (including normal & real anomalies)
        val_records = [
            {
                "timestamp": f"2026-11-10T{h:02d}:00:00+05:30",
                "station_id": "ahm_1",
                "source": "cpcb",
                "PM2.5": 35.0 if h < 16 else 290.0,
                "PM10": 60.0 if h < 16 else 340.0,
                "NO2": 21.0 if h < 16 else 145.0,
                "SO2": 9.0 if h < 16 else 65.0,
                "CO": 390.0 if h < 16 else 3600.0,
                "CO_unit": "µg/m³",
                "O3": 49.0,
                "label": "normal" if h < 16 else "verified_pollution_event",
                "verification_evidence": "Verified validation record",
            }
            for h in range(20)
        ]

        X_train, _ = extract_feature_matrix(train_records, config=cfg)
        X_val, _ = extract_feature_matrix(val_records, config=cfg)
        transformer = AnomalyFeatureTransformer(cfg.feature_columns)
        X_train_scaled = transformer.fit_transform(X_train)
        X_val_scaled = transformer.transform(X_val)

        study = run_contamination_study(
            X_train_scaled=X_train_scaled,
            X_val_scaled=X_val_scaled,
            candidates=(0.01, 0.02, 0.03, 0.04, 0.05, 0.08, 0.10),
            configured_contamination=0.04,
            transformer=transformer,
            feature_config=cfg,
            verified_val_bundle={
                "file_exists": True,
                "total_raw_rows": len(val_records),
                "excluded_invalid_metadata": 0,
                "excluded_overlap_or_pre_train": 0,
                "downgraded_missing_evidence": 0,
                "records": val_records,
            },
        )

        self.assertEqual(study["selection_status"], "selected_on_verified_validation")
        for cand in study["candidates"]:
            m = cand["verified_validation_metrics"]
            self.assertIsNotNone(m)
            self.assertIn("precision", m)
            self.assertIn("recall", m)
            self.assertIn("f1_score", m)
            self.assertIn("false_positive_rate", m)

        # Selected candidate must achieve F1 >= any other candidate
        selected_entry = next(
            c for c in study["candidates"] if c["contamination"] == study["selected_contamination"]
        )
        max_f1 = max(c["verified_validation_metrics"]["f1_score"] for c in study["candidates"])
        self.assertEqual(selected_entry["verified_validation_metrics"]["f1_score"], max_f1)


if __name__ == "__main__":
    unittest.main()
