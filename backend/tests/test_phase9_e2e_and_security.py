from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints import air_quality as aq_endpoint
from app.api.v1.endpoints import dashboard as dashboard_endpoint
from app.api.v1.endpoints import data_availability as da_endpoint
from app.api.v1.endpoints import forecast as forecast_endpoint
from app.api.v1.endpoints import ingestion as ingestion_endpoint
from app.api.v1.endpoints import ml as ml_endpoint
from app.api.v1.endpoints import weather as weather_endpoint
from app.db.base import Base
from app.db.session import get_db
from app.ingestion.weather_client import WeatherObservationSet
from app.main import app
from app.ml.data.schemas import IngestionSourceReport
from app.models.air_quality import AirQualityObservation
from app.services import (
    air_quality_service,
    dashboard_service,
    data_availability_service,
    forecast_service,
    geocoding_service,
    historical_ingestion_service,
    station_discovery_service,
)


class Phase9EndToEndAndSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_file = Path(self._tmpdir.name) / "phase9_e2e.db"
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
        self._orig_sfs = {
            "aq": aq_endpoint.get_session_factory,
            "da": da_endpoint.get_session_factory,
            "ing": ingestion_endpoint.get_session_factory,
            "fc": forecast_endpoint.get_session_factory,
            "w": weather_endpoint.get_session_factory,
            "dash": dashboard_endpoint.get_session_factory,
            "ml": ml_endpoint.get_session_factory,
        }
        for ep in (
            aq_endpoint,
            da_endpoint,
            ingestion_endpoint,
            forecast_endpoint,
            weather_endpoint,
            dashboard_endpoint,
            ml_endpoint,
        ):
            ep.get_session_factory = lambda: self.SessionLocal

        cache_file = Path(self._tmpdir.name) / "geocache.json"
        self.isolated_cache = geocoding_service._GeocodingCache(cache_file, ttl_seconds=3600)
        self.cache_patcher = patch.object(geocoding_service, "_geo_cache", self.isolated_cache)
        self.cache_patcher.start()

        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        self.cache_patcher.stop()
        app.dependency_overrides.clear()
        aq_endpoint.get_session_factory = self._orig_sfs["aq"]
        da_endpoint.get_session_factory = self._orig_sfs["da"]
        ingestion_endpoint.get_session_factory = self._orig_sfs["ing"]
        forecast_endpoint.get_session_factory = self._orig_sfs["fc"]
        weather_endpoint.get_session_factory = self._orig_sfs["w"]
        dashboard_endpoint.get_session_factory = self._orig_sfs["dash"]
        ml_endpoint.get_session_factory = self._orig_sfs["ml"]
        asyncio.run(self.engine.dispose())
        self._tmpdir.cleanup()

    def test_complete_end_to_end_pipeline_and_data_integrity(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        fake_nominatim = [
            {
                "name": "Maninagar",
                "display_name": "Maninagar, Ahmedabad, Gujarat, India",
                "city": "Ahmedabad",
                "district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "IN",
                "latitude": 22.997713,
                "longitude": 72.606717,
                "location_type": "suburb",
                "provider": "nominatim",
                "_importance": 0.65,
            }
        ]
        fake_stations = [
            {
                "station_id": "openaq_5631",
                "provider_station_id": "5631",
                "station_name": "Maninagar, Ahmedabad - GPCB",
                "provider": "openaq",
                "upstream_provider": "CPCB",
                "owner": "GPCB",
                "source_type": "government_monitoring_station",
                "latitude": 23.002657,
                "longitude": 72.591912,
                "distance_km": 1.61,
                "is_monitor": True,
                "is_mobile": False,
                "available_pollutants": ["PM2.5", "PM10", "NO2"],
                "sensors_count": 3,
                "reporting_pollutants": ["PM2.5", "PM10", "NO2"],
                "latest_measurements": {
                    "PM2.5": {"pollutant": "PM2.5", "value": 86.5, "unit": "µg/m³", "observed_at": now_iso},
                    "PM10": {"pollutant": "PM10", "value": 148.0, "unit": "µg/m³", "observed_at": now_iso},
                    "NO2": {"pollutant": "NO2", "value": 24.0, "unit": "µg/m³", "observed_at": now_iso},
                },
                "latest_measurement_at": now_iso,
                "measurement_age_hours": 1.0,
                "data_availability_status": "live_reporting",
                "is_reporting_usable_data": True,
                "coverage_ratio": 0.5,
                "station_metadata": {
                    "sensors": [
                        {"id": "12235671", "pollutant": "PM2.5", "unit": "µg/m³"},
                        {"id": "12235670", "pollutant": "PM10", "unit": "µg/m³"},
                    ]
                },
            }
        ]
        oa_history_rows = [
            {
                "timestamp": "2026-12-20T05:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "12235671",
                "pollutant": "PM2.5",
                "value": 82.0,
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "2026-12-20T06:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "12235671",
                "pollutant": "PM2.5",
                "value": 245.0,
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "2026-12-20T06:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "12235670",
                "pollutant": "PM10",
                "value": 180.0,
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
        ]

        with patch.object(
            geocoding_service, "_query_nominatim", new=AsyncMock(return_value=fake_nominatim)
        ), patch.object(
            geocoding_service, "_query_openmeteo_geocoding", new=AsyncMock(return_value=[])
        ), patch.object(
            station_discovery_service, "_resolve_state_hint", new=AsyncMock(return_value="Gujarat")
        ), patch.object(
            station_discovery_service,
            "discover_openaq_nearby_stations",
            new=AsyncMock(return_value=(fake_stations, {"provider": "openaq", "status": "ok", "stations_found": 1, "stations_within_radius": 1, "skipped_missing_coordinates": 0, "message": "ok"})),
        ), patch.object(
            station_discovery_service,
            "discover_cpcb_nearby_stations",
            new=AsyncMock(return_value=([], {"provider": "cpcb_datagovin", "status": "unavailable", "stations_found": 0, "stations_within_radius": 0, "skipped_missing_coordinates": 0, "message": "unavailable"})),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openaq_historical_measurements",
            new=AsyncMock(return_value=(oa_history_rows, {"completed_sensors": ["5631:12235671", "5631:12235670"]}, IngestionSourceReport(source="openaq_v3", status="ok", records_collected=3, stations_count=1))),
        ), patch.object(
            historical_ingestion_service,
            "fetch_cpcb_historical_for_location",
            new=AsyncMock(return_value=([], {}, IngestionSourceReport(source="cpcb_datagovin", status="unavailable"))),
        ), patch.object(
            forecast_service,
            "get_forecast",
            new=AsyncMock(return_value=[{"time": "2026-12-23T14:00", "pollutants": {"pm25": 65.0, "pm10": 110.0}, "aqi": 117, "category": "Moderate", "dominant_pollutant": "PM2.5", "health_message": "ok"}]),
        ):
            # Step 1: Location Intelligence
            loc_r = self.client.get("/api/v1/location/search", params={"q": "Maninagar, Ahmedabad"})
            self.assertEqual(loc_r.status_code, 200)
            chosen = loc_r.json()["results"][0]

            # Step 2: Station Discovery
            st_r = self.client.get(
                "/api/v1/location/nearby-stations",
                params={"latitude": chosen["latitude"], "longitude": chosen["longitude"]},
            )
            self.assertEqual(st_r.status_code, 200)
            self.assertEqual(st_r.json()["usable_stations_count"], 1)

            # Step 3: Data Availability Check (Cache Miss)
            miss_r = self.client.get(
                "/api/v1/data-availability",
                params={
                    "latitude": chosen["latitude"],
                    "longitude": chosen["longitude"],
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-20",
                    "pollutants": "PM2.5,PM10",
                },
            )
            self.assertEqual(miss_r.status_code, 200)
            self.assertEqual(miss_r.json()["cache_status"], "cache_miss")

            # Step 4: Ensure / Ingest into PostgreSQL
            ens_r = self.client.post(
                "/api/v1/data-availability/ensure",
                json={
                    "latitude": chosen["latitude"],
                    "longitude": chosen["longitude"],
                    "location_name": chosen["name"],
                    "state": chosen["state"],
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-20",
                    "pollutants": ["PM2.5", "PM10"],
                    "preferred_source": "openaq",
                    "data_type": "ground_station",
                },
            )
            self.assertEqual(ens_r.status_code, 200)
            loc_id = ens_r.json()["availability"]["location_id"]
            self.assertEqual(ens_r.json()["observations_count"], 3)

            # Step 5: Second History call hits DB cache (zero upstream re-download)
            hist_r = self.client.get(
                "/api/v1/air-quality/history",
                params={
                    "location_id": loc_id,
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-20",
                    "pollutants": "PM2.5,PM10",
                    "aggregation": "hourly",
                },
            )
            self.assertEqual(hist_r.status_code, 200)
            self.assertEqual(hist_r.json()["cache_decision"], "cache_hit")

            # Step 6: ML Anomaly Detection on Historical DB Records
            ml_r = self.client.post(
                "/api/v1/anomalies/detect",
                json={
                    "use_historical_db": True,
                    "location_id": loc_id,
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-20",
                    "persist": True,
                },
            )
            self.assertEqual(ml_r.status_code, 200)
            self.assertEqual(ml_r.json()["data"]["model_applicability"]["applicability_status"], "in_domain_pending_verified_labels")

            # Step 7: Unified Dashboard
            dash_r = self.client.get(
                "/api/v1/dashboard/air-quality",
                params={"location_id": loc_id},
            )
            self.assertEqual(dash_r.status_code, 200)
            self.assertEqual(dash_r.json()["selected_location"]["name"], "Maninagar")
            self.assertEqual(dash_r.json()["current_air_quality"]["selected_source"], "ground_station")

        # Verify strict DB integrity (no duplicates, valid observation_category only)
        async def _check_db():
            async with self.SessionLocal() as db:
                rows = (await db.execute(select(AirQualityObservation))).scalars().all()
                return rows

        stored = asyncio.run(_check_db())
        self.assertEqual(len(stored), 3)
        self.assertTrue(all(r.observation_category == "ground_station" for r in stored))
        self.assertTrue(all(r.station_id is not None for r in stored))

    def test_zero_station_location_does_not_crash_and_falls_back_cleanly(self) -> None:
        with patch.object(
            station_discovery_service, "_resolve_state_hint", new=AsyncMock(return_value="Rajasthan")
        ), patch.object(
            station_discovery_service,
            "discover_openaq_nearby_stations",
            new=AsyncMock(return_value=([], {"provider": "openaq", "status": "empty", "stations_found": 0, "stations_within_radius": 0, "skipped_missing_coordinates": 0, "message": "No OpenAQ stations within 25 km."})),
        ), patch.object(
            station_discovery_service,
            "discover_cpcb_nearby_stations",
            new=AsyncMock(return_value=([], {"provider": "cpcb_datagovin", "status": "empty", "stations_found": 0, "stations_within_radius": 0, "skipped_missing_coordinates": 0, "message": "No CPCB stations within 25 km."})),
        ), patch.object(
            air_quality_service,
            "get_air_quality",
            new=AsyncMock(return_value={"pm25": 31.0, "pm10": 68.0, "nitrogen_dioxide": 10.0, "ozone": 52.0, "carbon_monoxide": 300.0, "carbon_monoxide_mg": 0.3, "sulphur_dioxide": 6.0, "time": "2026-12-23T08:00", "naqi": {"aqi": 68, "category": "Satisfactory", "dominant_pollutant": "PM10", "health_message": "ok", "pollutant_indices": {"PM2.5": 52, "PM10": 68, "NO2": 13}}}),
        ):
            st_resp = self.client.get(
                "/api/v1/location/nearby-stations",
                params={"latitude": 26.9157, "longitude": 70.9083, "radius_km": 25},
            )
            self.assertEqual(st_resp.status_code, 200)
            self.assertEqual(st_resp.json()["total_stations"], 0)

            cur_resp = self.client.get(
                "/api/v1/air-quality/current",
                params={"latitude": 26.9157, "longitude": 70.9083, "city": "Jaisalmer"},
            )
            self.assertEqual(cur_resp.status_code, 200)
            self.assertEqual(cur_resp.json()["selected_source"], "open_meteo_gridded")

    def test_security_jwt_auth_sqli_and_input_validation(self) -> None:
        # 1. JWT Register -> Login -> /me -> Unauthorized checks
        reg = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": "security_check@airza.in",
                "full_name": "Airza Tester",
                "password": "StrongPassword123!",
            },
        )
        self.assertEqual(reg.status_code, 201)

        bad_login = self.client.post(
            "/api/v1/auth/login",
            json={"email": "security_check@airza.in", "password": "WrongPassword"},
        )
        self.assertEqual(bad_login.status_code, 401)

        good_login = self.client.post(
            "/api/v1/auth/login",
            json={"email": "security_check@airza.in", "password": "StrongPassword123!"},
        )
        self.assertEqual(good_login.status_code, 200)
        token = good_login.json()["access_token"]

        me_ok = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me_ok.status_code, 200)
        self.assertEqual(me_ok.json()["email"], "security_check@airza.in")

        me_bad = self.client.get("/api/v1/auth/me", headers={"Authorization": "Bearer forged.jwt.token"})
        self.assertEqual(me_bad.status_code, 401)

        # 2. SQL injection probe in anomaly history filter must safely return 200 empty, not 500
        sqli = self.client.get(
            "/api/v1/anomalies/history",
            params={"city": "Ahmedabad' OR '1'='1'; DROP TABLE users;--"},
        )
        self.assertEqual(sqli.status_code, 200)
        self.assertEqual(sqli.json()["count"], 0)

        # 3. Invalid negative pollutant rejected cleanly (422)
        bad_ml = self.client.post(
            "/api/v1/air-quality/anomaly-detection",
            json={"pollutants": {"pm25": -15.0}},
        )
        self.assertEqual(bad_ml.status_code, 422)


if __name__ == "__main__":
    unittest.main()
