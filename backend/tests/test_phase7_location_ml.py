from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints import ml as ml_endpoint
from app.db.base import Base
from app.db.observation_repository import (
    upsert_air_quality_observations,
    upsert_location,
    upsert_monitoring_stations,
    upsert_weather_observations,
)
from app.db.session import get_db
from app.main import app
from app.ml.inference.forecast_service import evaluate_historical_forecast_baseline
from app.ml.model_registry import ANOMALY_ARTIFACT_PATH, load_anomaly_bundle
from app.models.air_quality import AnomalyDetectionRecord


class Phase7LocationMlTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_file = Path(self._tmpdir.name) / "phase7_ml_test.db"
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", echo=False)
        self.SessionLocal = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async def _init() -> None:
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        asyncio.run(_init())

        async def _override_get_db():
            async with self.SessionLocal() as session:
                yield session

        app.dependency_overrides[get_db] = _override_get_db
        self.orig_ml_sf = ml_endpoint.get_session_factory
        ml_endpoint.get_session_factory = lambda: self.SessionLocal
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()
        ml_endpoint.get_session_factory = self.orig_ml_sf
        asyncio.run(self.engine.dispose())
        self._tmpdir.cleanup()

    def test_model_status_applicability_ahmedabad_vs_unsupported_and_missing_pollutants(self) -> None:
        # 1. Ahmedabad in-domain (still unverified labels honestly reported)
        r_ahm = self.client.get(
            "/api/v1/ml/model-status",
            params={
                "city": "Maninagar, Ahmedabad",
                "latitude": 23.0026,
                "longitude": 72.5919,
                "pollutants": "PM2.5,PM10,NO2",
            },
        )
        self.assertEqual(r_ahm.status_code, 200)
        body_ahm = r_ahm.json()
        self.assertEqual(body_ahm["anomaly_model"]["model_name"], "airza-anomaly-iforest")
        self.assertIn("pm25", body_ahm["anomaly_model"]["features"])
        assess_ahm = body_ahm["applicability_assessment"]
        self.assertTrue(assess_ahm["is_applicable"])
        self.assertEqual(assess_ahm["applicability_status"], "in_domain_pending_verified_labels")
        self.assertFalse(assess_ahm["geography_validated"])  # Never claims validated without verified labels!

        # 2. Unsupported geography (Delhi)
        r_del = self.client.get(
            "/api/v1/ml/model-status",
            params={"city": "Delhi", "latitude": 28.65195, "longitude": 77.23149, "pollutants": "PM2.5,PM10,NO2"},
        )
        self.assertEqual(r_del.status_code, 200)
        assess_del = r_del.json()["applicability_assessment"]
        self.assertFalse(assess_del["is_applicable"])
        self.assertEqual(assess_del["applicability_status"], "out_of_domain_exploratory")
        self.assertIn("geography_out_of_domain", assess_del["reasons"])

        # 3. Missing pollutants (Mumbai with only NO2)
        r_miss = self.client.get(
            "/api/v1/ml/model-status",
            params={"city": "Ahmedabad", "pollutants": "NO2"},
        )
        self.assertEqual(r_miss.status_code, 200)
        assess_miss = r_miss.json()["applicability_assessment"]
        self.assertFalse(assess_miss["is_applicable"])
        self.assertFalse(assess_miss["pollutant_coverage_ok"])
        self.assertIn("insufficient_pollutants", assess_miss["reasons"])

        # 4. Version & feature compatibility check directly on artifact bundle
        bundle = load_anomaly_bundle(ANOMALY_ARTIFACT_PATH)
        self.assertEqual(
            list(bundle["feature_columns"]),
            list(body_ahm["anomaly_model"]["features"]),
        )

    def test_historical_db_anomaly_detection_persistence_and_insufficient_records(self) -> None:
        async def _seed_obs():
            async with self.SessionLocal() as db:
                loc = await upsert_location(
                    db,
                    name="Maninagar",
                    city="Ahmedabad",
                    district="Ahmedabad",
                    state="Gujarat",
                    latitude=22.9977,
                    longitude=72.6067,
                )
                st_map = await upsert_monitoring_stations(
                    db,
                    [
                        {
                            "provider": "openaq",
                            "provider_station_id": "5631",
                            "station_name": "Maninagar, Ahmedabad - GPCB",
                            "latitude": 23.002657,
                            "longitude": 72.591912,
                            "available_pollutants": ["PM2.5", "PM10", "NO2"],
                            "source_type": "government_monitoring_station",
                        }
                    ],
                    location_id=loc.id,
                )
                st = st_map[("openaq", "5631")]

                base = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
                aq_rows = []
                w_rows = []
                for h in range(6):
                    ts = base + timedelta(hours=h)
                    # Hour 5 injects an extreme spike + physical sensor inconsistency (PM2.5 > PM10)
                    pm25_val = 285.0 if h == 5 else 42.0 + h
                    pm10_val = 120.0 if h == 5 else 82.0 + h
                    aq_rows.extend(
                        [
                            {
                                "location_id": loc.id,
                                "station_id": st.id,
                                "sensor_id": "s1",
                                "pollutant": "PM2.5",
                                "value": pm25_val,
                                "unit": "µg/m³",
                                "observed_at": ts,
                                "provider": "openaq_v3",
                                "observation_category": "ground_station",
                                "measurement_type": "government_monitoring_station",
                                "data_quality_status": "valid",
                            },
                            {
                                "location_id": loc.id,
                                "station_id": st.id,
                                "sensor_id": "s2",
                                "pollutant": "PM10",
                                "value": pm10_val,
                                "unit": "µg/m³",
                                "observed_at": ts,
                                "provider": "openaq_v3",
                                "observation_category": "ground_station",
                                "measurement_type": "government_monitoring_station",
                                "data_quality_status": "valid",
                            },
                        ]
                    )
                    w_rows.append(
                        {
                            "location_id": loc.id,
                            "station_id": st.id,
                            "observed_at": ts,
                            "temperature_2m": 25.0,
                            "relative_humidity_2m": 50.0,
                            "wind_speed_10m": 4.0,
                            "surface_pressure": 1005.0,
                            "precipitation": 0.0,
                            "source": "open_meteo_weather",
                        }
                    )
                await upsert_air_quality_observations(db, aq_rows)
                await upsert_weather_observations(db, w_rows)
                return loc.id, st.id

        loc_id, st_id = asyncio.run(_seed_obs())

        # 1. Insufficient/empty date window -> 422
        r_empty = self.client.post(
            "/api/v1/anomalies/detect",
            json={
                "use_historical_db": True,
                "location_id": loc_id,
                "start_date": "2026-12-01",
                "end_date": "2026-12-02",
            },
        )
        self.assertEqual(r_empty.status_code, 422)

        # 2. Valid window -> runs ML + physical checks separately and persists as 'pending'
        r_det = self.client.post(
            "/api/v1/anomalies/detect",
            json={
                "use_historical_db": True,
                "location_id": loc_id,
                "station_id": st_id,
                "start_date": "2026-12-20",
                "end_date": "2026-12-20",
                "persist": True,
            },
        )
        self.assertEqual(r_det.status_code, 200)
        data = r_det.json()["data"]
        self.assertGreaterEqual(data["anomaly_count"], 1)
        self.assertGreaterEqual(data["physical_consistency_checks"]["flags_count"], 1)
        self.assertEqual(data["model_applicability"]["applicability_status"], "in_domain_pending_verified_labels")

        # 3. Verify persisted record via GET /api/v1/anomalies/history
        hist = self.client.get("/api/v1/anomalies/history", params={"verification_status": "pending"})
        self.assertEqual(hist.status_code, 200)
        rows = hist.json()["data"]
        self.assertGreaterEqual(len(rows), 1)
        self.assertFalse(rows[0]["is_confirmed_incident"])

    def test_forecast_baseline_evaluation_and_insufficient_history_guard(self) -> None:
        # 1. Too few rows (< 72h) -> must refuse speculative training
        tiny = [
            {"observed_at": f"2026-12-20T{h:02d}:00:00Z", "pm25": 40.0 + h}
            for h in range(24)
        ]
        res_tiny = evaluate_historical_forecast_baseline(tiny, location_label="Ahmedabad")
        self.assertEqual(res_tiny["status"], "insufficient_historical_records")
        self.assertFalse(res_tiny["model_trained"])

        # 2. Sufficient seasonal + meteorological series (>= 120h) -> chronological baseline comparison
        base_dt = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
        series = []
        for h in range(144):
            ts = base_dt + timedelta(hours=h)
            diurnal = 25.0 * math.sin((h % 24) / 24.0 * 2.0 * math.pi)
            wind = 6.0 + 3.0 * math.cos((h % 24) / 24.0 * 2.0 * math.pi)
            pm25 = max(10.0, 60.0 + diurnal - 2.0 * wind)
            series.append(
                {
                    "observed_at": ts.isoformat(),
                    "pm25": pm25,
                    "temperature_2m": 25.0 + 4.0 * math.sin(h / 12.0),
                    "relative_humidity_2m": 55.0,
                    "wind_speed_10m": wind,
                }
            )
        eval_res = evaluate_historical_forecast_baseline(
            series, location_label="Ahmedabad", target_pollutant="pm25", horizon_hours=1
        )
        self.assertEqual(eval_res["status"], "evaluated")
        self.assertEqual(eval_res["split_policy"], "chronological_60_20_20")
        self.assertIn("ml_ridge", eval_res["evaluation"])
        self.assertIn("persistence_baseline", eval_res["evaluation"])
        self.assertTrue(eval_res["ml_outperforms_baseline"])


if __name__ == "__main__":
    unittest.main()
