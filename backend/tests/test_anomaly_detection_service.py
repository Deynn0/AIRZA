from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.ml.inference.anomaly_service import AnomalyDetectionService
from app.ml.training import train_anomaly


class AnomalyDetectionServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_no_synthetic_generator_in_production_training_module(self) -> None:
        self.assertFalse(hasattr(train_anomaly, "_generate_dev_fixture_records"))
        self.assertFalse(hasattr(train_anomaly, "_build_stress_test_benchmark"))

    def test_normal_observation_is_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "detected.jsonl"
            svc = AnomalyDetectionService(anomaly_log_path=log_path)

            normal_series = [
                {
                    "timestamp": f"2026-12-20T{h:02d}:00:00+05:30",
                    "station_id": "ahm_maninagar",
                    "city": "Ahmedabad",
                    "state": "Gujarat",
                    "latitude": 23.0026,
                    "longitude": 72.5919,
                    "pm25": 32.0 + (h % 4),
                    "pm10": 52.0 + (h % 5),
                    "no2": 22.0,
                    "o3": 55.0,
                    "co_mg": 0.4,
                    "so2": 10.0,
                    "temperature_2m": 24.0,
                    "relative_humidity_2m": 46.0,
                    "wind_speed_10m": 7.5,
                    "wind_direction_10m": 280.0,
                    "surface_pressure": 1012.0,
                    "precipitation": 0.0,
                }
                for h in range(8)
            ]

            result = svc.detect_anomalies(
                hourly_readings=normal_series,
                current_reading=normal_series[-1],
                persist_detections=True,
            )
            cur = result["current_status"]
            self.assertFalse(cur["is_anomaly"])
            self.assertEqual(cur["risk_level"], "Normal")
            self.assertEqual(cur["anomaly_category"], "normal")
            self.assertFalse(cur["is_confirmed_incident"])
            self.assertFalse(log_path.exists())

    def test_unusual_pollution_reading_is_stored_as_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "detected.jsonl"
            svc = AnomalyDetectionService(anomaly_log_path=log_path)

            plume_reading = {
                "timestamp": "2026-12-20T14:00:00+05:30",
                "station_id": "ahm_chandkheda",
                "city": "Ahmedabad",
                "state": "Gujarat",
                "latitude": 23.1065,
                "longitude": 72.5872,
                "pm25": 245.0,
                "pm10": 320.0,
                "no2": 135.0,
                "o3": 48.0,
                "co_mg": 3.4,
                "so2": 48.0,
                "temperature_2m": 26.5,
                "relative_humidity_2m": 42.0,
                "wind_speed_10m": 4.2,
                "wind_direction_10m": 295.0,
                "surface_pressure": 1011.0,
                "precipitation": 0.0,
            }

            result = svc.detect_anomalies(
                hourly_readings=[plume_reading],
                current_reading=plume_reading,
                persist_detections=True,
            )
            cur = result["current_status"]
            self.assertTrue(cur["is_anomaly"])
            self.assertEqual(cur["anomaly_category"], "unusual_pollution_reading")
            self.assertEqual(cur["verification_status"], "unverified")
            self.assertFalse(cur["is_confirmed_incident"])
            self.assertNotIn("confirmed", cur["detection_status"].lower())

            # JSONL is optional backup; verify structured pending_storage_records + export helper
            pending = result["pending_storage_records"]
            self.assertGreaterEqual(len(pending), 1)
            svc.export_records_to_jsonl(pending, output_path=log_path)
            self.assertTrue(log_path.exists())
            stored_lines = log_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertGreaterEqual(len(stored_lines), 1)
            stored = json.loads(stored_lines[0])

            for required_key in (
                "timestamp",
                "location",
                "station_id",
                "observed_pollutants",
                "weather_conditions",
                "anomaly_score",
                "detection_status",
            ):
                self.assertIn(required_key, stored)

            self.assertEqual(stored["station_id"], "ahm_chandkheda")
            self.assertEqual(stored["location"]["city"], "Ahmedabad")
            self.assertEqual(stored["verification_status"], "unverified")
            self.assertFalse(stored["is_confirmed_incident"])
            self.assertIsNotNone(stored["weather_conditions"])

    def test_possible_sensor_malfunction_distinguished_from_pollution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "detected.jsonl"
            svc = AnomalyDetectionService(anomaly_log_path=log_path)

            # Impossible PM2.5 >> PM10 reading with flat gases -> sensor fault
            faulty_reading = {
                "timestamp": "2026-12-20T15:00:00+05:30",
                "station_id": "ahm_bopal",
                "city": "Ahmedabad",
                "latitude": 23.0338,
                "longitude": 72.4634,
                "pm25": 650.0,
                "pm10": 18.0,
                "no2": 10.0,
                "o3": 40.0,
                "co_mg": 0.2,
                "so2": 4.0,
            }

            result = svc.detect_anomalies(
                hourly_readings=[faulty_reading],
                persist_detections=True,
            )
            cur = result["current_status"]
            self.assertTrue(cur["is_anomaly"])
            self.assertEqual(cur["anomaly_category"], "possible_sensor_malfunction")
            self.assertFalse(cur["is_confirmed_incident"])

    def test_unverified_unusual_observation_on_watch_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "detected.jsonl"
            svc = AnomalyDetectionService(anomaly_log_path=log_path)

            # Force watch threshold above normal score so Watch -> unverified_unusual_observation
            reading = {
                "timestamp": "2026-12-20T16:00:00+05:30",
                "station_id": "ahm_1",
                "pm25": 42.0,
                "pm10": 68.0,
            }
            result = svc.detect_anomalies(
                hourly_readings=[reading],
                persist_detections=False,
                anomaly_threshold=-1.0,
                watch_threshold=1.0,
            )
            cur = result["current_status"]
            self.assertFalse(cur["is_anomaly"])
            self.assertEqual(cur["risk_level"], "Watch")
            self.assertEqual(cur["anomaly_category"], "unverified_unusual_observation")
            self.assertEqual(cur["detection_status"], "Unverified unusual observation")

    def test_missing_and_invalid_observations_error_handling(self) -> None:
        svc = AnomalyDetectionService()

        # Partial missing gases & missing weather -> handled cleanly without fabricating weather
        partial = {
            "timestamp": "2026-12-20T17:00:00+05:30",
            "station_id": "ahm_1",
            "pm25": 36.0,
        }
        res_partial = svc.detect_anomalies(
            hourly_readings=[partial],
            persist_detections=False,
        )
        self.assertIn("current_status", res_partial)

        # All pollutants missing -> ValueError (and 422 via FastAPI)
        with self.assertRaises(ValueError):
            svc.detect_anomalies(
                hourly_readings=[{"timestamp": "2026-12-20T17:00:00+05:30"}],
                persist_detections=False,
            )

        # Invalid negative pollutant -> ValueError
        with self.assertRaises(ValueError):
            svc.detect_anomalies(
                hourly_readings=[{"pm25": -15.0, "pm10": 40.0}],
                persist_detections=False,
            )

        # Invalid NaN pollutant -> ValueError
        with self.assertRaises(ValueError):
            svc.detect_anomalies(
                hourly_readings=[{"pm25": float("nan"), "pm10": 40.0}],
                persist_detections=False,
            )

        # Invalid weather via FastAPI endpoint -> HTTP 422
        api_res = self.client.post(
            "/api/v1/anomalies/detect",
            json={
                "hourly": [{"pm25": 35.0, "relative_humidity_2m": 150.0}],
                "persist": False,
            },
        )
        self.assertEqual(api_res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
