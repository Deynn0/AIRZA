from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.ml.inference.anomaly_service import AnomalyDetectionService


class AirQualityAnomalyEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_existing_routes_still_registered(self) -> None:
        paths = {route.path for route in app.routes}
        for expected in (
            "/health",
            "/api/v1/air-quality/current",
            "/api/v1/air-quality/anomaly-detection",
            "/api/v1/forecast/",
            "/api/v1/anomalies/detect",
            "/api/v1/anomalies/live",
            "/api/v1/anomalies/history",
            "/api/v1/indoor/simulate",
            "/api/v1/purifier/recommend",
            "/api/v1/auth/login",
        ):
            self.assertIn(expected, paths)

    def test_successful_normal_and_unusual_requests(self) -> None:
        normal_payload = {
            "location": "Ahmedabad",
            "station_id": "ahm_maninagar",
            "timestamp": "2026-12-23T11:00:00+05:30",
            "pollutants": {
                "pm25": 34.0,
                "pm10": 52.0,
                "no2": 22.0,
                "o3": 55.0,
                "co_mg": 0.4,
                "so2": 10.0,
            },
            "weather": {
                "temperature": 26.0,
                "humidity": 44.0,
                "wind_speed": 7.5,
                "wind_direction": 280.0,
                "surface_pressure": 1012.0,
                "precipitation": 0.0,
            },
            "persist": False,
        }
        res_normal = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json=normal_payload,
        )
        self.assertEqual(res_normal.status_code, 200)
        body_normal = res_normal.json()
        self.assertEqual(body_normal["location"], "Ahmedabad")
        self.assertFalse(body_normal["anomaly_detected"])
        self.assertEqual(body_normal["status"], "normal")
        self.assertFalse(body_normal["is_confirmed_incident"])

        spike_payload = {
            "location": "Ahmedabad",
            "station_id": "ahm_maninagar",
            "timestamp": "2026-12-23T14:00:00+05:30",
            "pollutants": {
                "pm25": 240.0,
                "pm10": 310.0,
                "no2": 135.0,
                "co_mg": 3.4,
                "so2": 48.0,
            },
            "weather": {
                "temperature": 30.0,
                "humidity": 65.0,
                "wind_speed": 5.0,
            },
            "persist": False,
        }
        res_spike = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json=spike_payload,
        )
        self.assertEqual(res_spike.status_code, 200)
        body_spike = res_spike.json()
        self.assertTrue(body_spike["anomaly_detected"])
        self.assertEqual(body_spike["status"], "unusual_pollution_reading")
        self.assertEqual(body_spike["verification_status"], "unverified")
        self.assertFalse(body_spike["is_confirmed_incident"])
        self.assertIsInstance(body_spike["anomaly_score"], float)
        self.assertIn("verification", body_spike["message"].lower())

    def test_missing_weather_is_allowed_without_fabrication(self) -> None:
        res = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json={
                "location": "Ahmedabad",
                "pollutants": {"pm25": 36.0, "pm10": 58.0},
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIsNone(data["weather"])

    def test_invalid_inputs_return_422(self) -> None:
        # 1. Negative PM2.5
        r1 = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json={"pollutants": {"pm25": -10.0}, "persist": False},
        )
        self.assertEqual(r1.status_code, 422)

        # 2. Empty pollutants
        r2 = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json={"pollutants": {}, "persist": False},
        )
        self.assertEqual(r2.status_code, 422)

        # 3. Humidity > 100%
        r3 = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json={
                "pollutants": {"pm25": 40.0},
                "weather": {"humidity": 125.0},
                "persist": False,
            },
        )
        self.assertEqual(r3.status_code, 422)

        # 4. Invalid timestamp
        r4 = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json={
                "timestamp": "not-a-timestamp",
                "pollutants": {"pm25": 40.0},
                "persist": False,
            },
        )
        self.assertEqual(r4.status_code, 422)

    def test_missing_model_artifact_returns_503_without_exposing_paths(self) -> None:
        missing_svc = AnomalyDetectionService(
            artifact_path=Path("nonexistent_dir/missing_model.joblib")
        )
        with patch(
            "app.api.v1.endpoints.air_quality.anomaly_detection_service",
            missing_svc,
        ):
            res = self.client.post(
                "/api/v1/air-quality/anomaly-detection",
                json={
                    "location": "Ahmedabad",
                    "pollutants": {"pm25": 180.0, "pm10": 220.0},
                    "persist": False,
                },
            )
        self.assertEqual(res.status_code, 503)
        detail = res.json()["detail"]
        self.assertNotIn(".joblib", detail)
        self.assertNotIn("\\", detail)
        self.assertNotIn("nonexistent_dir", detail)

    def test_model_loaded_once_and_cached_across_requests(self) -> None:
        with patch("app.ml.inference.anomaly_service.load_anomaly_bundle") as mock_load:
            from app.ml.model_registry import load_anomaly_bundle as real_load

            mock_load.side_effect = real_load
            fresh_svc = AnomalyDetectionService()
            with patch(
                "app.api.v1.endpoints.air_quality.anomaly_detection_service",
                fresh_svc,
            ):
                for _ in range(3):
                    res = self.client.post(
                        "/api/v1/air-quality/anomaly-detection",
                        json={
                            "location": "Ahmedabad",
                            "pollutants": {"pm25": 35.0, "pm10": 55.0},
                            "persist": False,
                        },
                    )
                    self.assertEqual(res.status_code, 200)
            self.assertEqual(mock_load.call_count, 1)


if __name__ == "__main__":
    unittest.main()
