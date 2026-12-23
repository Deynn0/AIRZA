from __future__ import annotations

import unittest
from fastapi.testclient import TestClient

from app.main import app
from app.ml.inference.anomaly_service import anomaly_detection_service
from app.engines.ventilation import simulate_indoor_air
from app.engines.purifier import recommend_purifiers
from app.services.air_quality_service import compute_current_naqi


class AirzaBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health_endpoint(self) -> None:
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")

    def test_naqi_calculation(self) -> None:
        result = compute_current_naqi(
            {
                "pm25": 110.0,
                "pm10": 180.0,
                "nitrogen_dioxide": 45.0,
                "ozone": 40.0,
                "carbon_monoxide": 1200.0,
                "sulphur_dioxide": 15.0,
            }
        )
        self.assertGreater(result["aqi"], 200)
        self.assertEqual(result["category"], "Poor")
        self.assertEqual(result["dominant_pollutant"], "PM2.5")

    def test_isolation_forest_detects_spike(self) -> None:
        normal_hours = [
            {
                "time": f"{h:02d}:00",
                "pm25": 36.0 + (4.0 if 8 <= h <= 10 or 19 <= h <= 21 else 0.0),
                "pm10": 68.0,
                "no2": 28.0,
                "o3": 44.0,
                "co_mg": 0.7,
                "so2": 10.0,
            }
            for h in range(24)
        ]
        # Inject an extreme combustion spike at hour 14
        spike_hours = list(normal_hours)
        spike_hours[14] = {
            "time": "14:00",
            "pm25": 295.0,
            "pm10": 310.0,
            "no2": 155.0,
            "o3": 42.0,
            "co_mg": 4.2,
            "so2": 58.0,
        }

        res = self.client.post(
            "/api/v1/anomalies/detect",
            json={
                "current": spike_hours[14],
                "hourly": spike_hours,
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertTrue(data["current_status"]["is_anomaly"])
        self.assertEqual(data["current_status"]["risk_level"], "Anomaly")
        self.assertGreaterEqual(data["anomaly_count"], 1)
        self.assertEqual(data["peak_anomaly"]["time"], "14:00")

    def test_indoor_simulation_engine(self) -> None:
        sealed_purifier = simulate_indoor_air(
            outdoor_pm25=180.0,
            outdoor_pm10=280.0,
            room_area_sqft=180.0,
            windows_open=False,
            purifier_cadr=380.0,
            safe_pm25_target=60.0,
        )
        open_no_purifier = simulate_indoor_air(
            outdoor_pm25=180.0,
            outdoor_pm10=280.0,
            room_area_sqft=180.0,
            windows_open=True,
            purifier_cadr=0.0,
            safe_pm25_target=60.0,
        )
        self.assertLess(sealed_purifier.final_pm25, open_no_purifier.final_pm25)
        self.assertTrue(sealed_purifier.meets_target)
        self.assertFalse(open_no_purifier.meets_target)

        res = self.client.post(
            "/api/v1/indoor/simulate",
            json={
                "outdoor_pm25": 150,
                "room_area_sqft": 200,
                "windows_open": False,
                "purifier_cadr": 260,
                "cooking_inside": True,
                "safe_pm25_target": 60,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["data"]["timeline"]), 13)

    def test_purifier_recommendation_engine(self) -> None:
        res = self.client.post(
            "/api/v1/purifier/recommend",
            json={
                "outdoor_pm25": 190,
                "outdoor_pm10": 290,
                "outdoor_no2": 65,
                "room_area_sqft": 320,
                "windows_open": False,
                "cooking_inside": True,
                "smoking_inside": False,
                "occupants": 3,
                "safe_pm25_target": 40,
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertTrue(data["needs_activated_carbon"])
        self.assertGreaterEqual(data["sizing"]["optimal_cadr_m3_hr"], 250)
        self.assertGreaterEqual(len(data["recommendations"]), 3)
        top = data["recommendations"][0]
        self.assertTrue(top["has_heavy_carbon"])
        self.assertGreater(top["match_score"], 60)


if __name__ == "__main__":
    unittest.main()
