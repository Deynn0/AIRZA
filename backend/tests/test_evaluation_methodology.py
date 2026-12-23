from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from sklearn.ensemble import IsolationForest

from app.ml.data.schemas import EVALUATION_COLUMNS
from app.ml.evaluation import (
    compute_binary_classification_metrics,
    evaluate_against_verified_dataset,
    load_verified_evaluation_dataset,
    normalize_evaluation_label,
)
from app.ml.features import (
    AnomalyFeatureTransformer,
    FeatureConfig,
    extract_feature_matrix,
)


class EvaluationMethodologyTests(unittest.TestCase):
    def test_label_normalization(self) -> None:
        self.assertEqual(normalize_evaluation_label("Normal"), "normal")
        self.assertEqual(
            normalize_evaluation_label("Verified pollution event"),
            "verified_pollution_event",
        )
        self.assertEqual(
            normalize_evaluation_label("Verified sensor malfunction"),
            "verified_sensor_malfunction",
        )
        self.assertEqual(normalize_evaluation_label("Unknown / Unverified"), "unknown")
        self.assertEqual(normalize_evaluation_label("random_text"), "unknown")

    def test_binary_metrics_and_rates(self) -> None:
        # TN=3, FP=1, FN=1, TP=3
        y_true = [0, 0, 0, 0, 1, 1, 1, 1]
        y_pred = [0, 0, 0, 1, 1, 1, 1, 0]
        metrics = compute_binary_classification_metrics(y_true, y_pred)

        self.assertEqual(metrics["precision"], 0.75)
        self.assertEqual(metrics["recall"], 0.75)
        self.assertEqual(metrics["f1_score"], 0.75)
        self.assertEqual(metrics["false_positive_rate"], 0.25)
        self.assertEqual(metrics["false_negative_rate"], 0.25)
        self.assertEqual(metrics["confusion_matrix"]["matrix"], [[3, 1], [1, 3]])

    def test_pending_status_when_no_verified_labels_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "verified_anomalies.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerow(EVALUATION_COLUMNS)

            eval_bundle = load_verified_evaluation_dataset(
                city_slug="ahmedabad",
                evaluation_path=csv_path,
            )
            cfg = FeatureConfig(enabled_groups=("pollutants", "temporal_causal"))
            transformer = AnomalyFeatureTransformer(cfg.feature_columns)
            model = IsolationForest(random_state=42)

            report = evaluate_against_verified_dataset(
                model=model,
                transformer=transformer,
                feature_config=cfg,
                eval_bundle=eval_bundle,
            )
            self.assertEqual(report["evaluation_status"], "pending_verified_labels")
            self.assertIsNone(report["metrics"])
            self.assertEqual(report["dataset_size"]["known_verified_rows"], 0)

    def test_unknown_exclusion_leakage_guard_and_anomaly_type_separation(self) -> None:
        cfg = FeatureConfig(enabled_groups=("pollutants", "temporal_causal"))

        # Unsupervised training records strictly before 2026-12-10
        train_records = [
            {
                "timestamp": f"2026-12-01T{h:02d}:00:00+05:30",
                "station_id": "ahm_maninagar",
                "PM2.5": 35.0 + (h % 5),
                "PM10": 62.0 + (h % 6),
                "NO2": 22.0,
                "SO2": 10.0,
                "CO": 400.0,
                "CO_unit": "µg/m³",
                "O3": 50.0,
            }
            for h in range(24)
        ]
        X_train, _ = extract_feature_matrix(train_records, config=cfg)
        transformer = AnomalyFeatureTransformer(cfg.feature_columns)
        X_train_scaled = transformer.fit_transform(X_train)
        model = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
        model.fit(X_train_scaled)

        train_end_ts = train_records[-1]["timestamp"]
        train_keys = {(r["station_id"], r["timestamp"]) for r in train_records}

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "verified_anomalies.csv"
            rows = [
                # 1. Pre-train / overlap observation -> MUST be excluded to prevent leakage
                {
                    "timestamp": "2026-12-01T10:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "source": "cpcb",
                    "PM2.5": 38.0,
                    "PM10": 65.0,
                    "CO": 400.0,
                    "CO_unit": "µg/m³",
                    "label": "Normal",
                    "verification_evidence": "CPCB daily bulletin #1",
                },
                # 2. Normal post-train observation
                {
                    "timestamp": "2026-12-15T10:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "source": "cpcb",
                    "PM2.5": 36.0,
                    "PM10": 64.0,
                    "NO2": 22.0,
                    "SO2": 10.0,
                    "CO": 400.0,
                    "CO_unit": "µg/m³",
                    "O3": 50.0,
                    "label": "Normal",
                    "verification_evidence": "CPCB validated normal hour",
                },
                # 3. Verified pollution event (fire / emission plume)
                {
                    "timestamp": "2026-12-15T11:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "source": "cpcb",
                    "PM2.5": 310.0,
                    "PM10": 355.0,
                    "NO2": 165.0,
                    "SO2": 75.0,
                    "CO": 3800.0,
                    "CO_unit": "µg/m³",
                    "O3": 45.0,
                    "label": "Verified pollution event",
                    "verification_evidence": "GPCB fire incident report #2026-12-15",
                },
                # 4. Verified sensor malfunction (extreme impossible flat/spike reading)
                {
                    "timestamp": "2026-12-15T12:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "source": "cpcb",
                    "PM2.5": 980.0,
                    "PM10": 15.0,
                    "NO2": 2.0,
                    "SO2": 1.0,
                    "CO": 50.0,
                    "CO_unit": "µg/m³",
                    "O3": 2.0,
                    "label": "Verified sensor malfunction",
                    "verification_evidence": "Station maintenance log: BAM tape jam",
                },
                # 5. Unknown / Unverified observation -> excluded from supervised metrics
                {
                    "timestamp": "2026-12-15T13:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "source": "cpcb",
                    "PM2.5": 190.0,
                    "PM10": 260.0,
                    "CO": 900.0,
                    "CO_unit": "µg/m³",
                    "label": "Unknown / Unverified",
                    "verification_evidence": "",
                },
                # 6. Claimed pollution event WITHOUT verification_evidence -> downgraded to unknown
                {
                    "timestamp": "2026-12-15T14:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "source": "cpcb",
                    "PM2.5": 220.0,
                    "PM10": 290.0,
                    "CO": 1100.0,
                    "CO_unit": "µg/m³",
                    "label": "Verified pollution event",
                    "verification_evidence": "",
                },
            ]

            with csv_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=EVALUATION_COLUMNS)
                writer.writeheader()
                for r in rows:
                    writer.writerow({c: r.get(c, "") for c in EVALUATION_COLUMNS})

            eval_bundle = load_verified_evaluation_dataset(
                city_slug="ahmedabad",
                evaluation_path=csv_path,
                train_end_timestamp=train_end_ts,
                train_observation_keys=train_keys,
            )

            self.assertEqual(eval_bundle["excluded_overlap_or_pre_train"], 1)
            self.assertEqual(eval_bundle["downgraded_missing_evidence"], 1)

            report = evaluate_against_verified_dataset(
                model=model,
                transformer=transformer,
                feature_config=cfg,
                eval_bundle=eval_bundle,
            )

            self.assertEqual(report["evaluation_status"], "verified_evaluation_complete")
            self.assertEqual(report["dataset_size"]["eligible_post_train_rows"], 5)
            self.assertEqual(report["dataset_size"]["known_verified_rows"], 3)
            self.assertEqual(report["dataset_size"]["unknown_excluded_from_metrics"], 2)

            # Separated metrics must reflect only the relevant known subsets
            overall = report["metrics"]["overall_anomalies"]
            pol_only = report["metrics"]["pollution_events_only"]
            sen_only = report["metrics"]["sensor_malfunctions_only"]

            self.assertEqual(overall["sample_count"], 3)
            self.assertEqual(pol_only["sample_count"], 2)
            self.assertEqual(pol_only["support_positive"], 1)
            self.assertEqual(sen_only["sample_count"], 2)
            self.assertEqual(sen_only["support_positive"], 1)


if __name__ == "__main__":
    unittest.main()
