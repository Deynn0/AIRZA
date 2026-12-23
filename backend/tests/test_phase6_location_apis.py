from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints import air_quality as aq_endpoint
from app.api.v1.endpoints import dashboard as dashboard_endpoint
from app.api.v1.endpoints import forecast as forecast_endpoint
from app.api.v1.endpoints import weather as weather_endpoint
from app.db.base import Base
from app.db.observation_repository import (
    upsert_air_quality_observations,
    upsert_location,
    upsert_monitoring_stations,
    upsert_weather_observations,
)
from app.main import app
from app.services import (
    air_quality_history_service,
    air_quality_service,
    dashboard_service,
    forecast_service,
)


class Phase6LocationApisTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_file = Path(self._tmpdir.name) / "phase6_api_test.db"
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

        self.orig_aq_sf = aq_endpoint.get_session_factory
        self.orig_fc_sf = forecast_endpoint.get_session_factory
        self.orig_w_sf = weather_endpoint.get_session_factory
        self.orig_dash_sf = dashboard_endpoint.get_session_factory

        aq_endpoint.get_session_factory = lambda: self.SessionLocal
        forecast_endpoint.get_session_factory = lambda: self.SessionLocal
        weather_endpoint.get_session_factory = lambda: self.SessionLocal
        dashboard_endpoint.get_session_factory = lambda: self.SessionLocal

        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        aq_endpoint.get_session_factory = self.orig_aq_sf
        forecast_endpoint.get_session_factory = self.orig_fc_sf
        weather_endpoint.get_session_factory = self.orig_w_sf
        dashboard_endpoint.get_session_factory = self.orig_dash_sf
        asyncio.run(self.engine.dispose())
        self._tmpdir.cleanup()

    def test_ahmedabad_current_prefers_complete_ground_station_and_naqi(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        fake_discovery = {
            "stations": [
                {
                    "station_id": "openaq_5057509",
                    "provider_station_id": "5057509",
                    "station_name": "Community Sensor Only PM2.5",
                    "provider": "openaq",
                    "upstream_provider": "AirGradient",
                    "distance_km": 0.4,
                    "is_reporting_usable_data": True,
                    "reporting_pollutants": ["PM2.5"],
                    "latest_measurement_at": now_iso,
                    "measurement_age_hours": 0.5,
                    "latest_measurements": {
                        "PM2.5": {"value": 60.0, "unit": "µg/m³", "observed_at": now_iso}
                    },
                },
                {
                    "station_id": "openaq_301387",
                    "provider_station_id": "301387",
                    "station_name": "Raikhad, Ahmedabad - IITM",
                    "provider": "openaq",
                    "upstream_provider": "CPCB",
                    "owner": "IITM",
                    "distance_km": 1.01,
                    "is_reporting_usable_data": True,
                    "reporting_pollutants": ["CO", "NO2", "O3", "PM10", "PM2.5", "NO"],
                    "latest_measurement_at": now_iso,
                    "measurement_age_hours": 1.2,
                    "latest_measurements": {
                        "PM2.5": {"value": 90.0, "unit": "µg/m³", "observed_at": now_iso},
                        "PM10": {"value": 170.0, "unit": "µg/m³", "observed_at": now_iso},
                        "NO2": {"value": 50.0, "unit": "µg/m³", "observed_at": now_iso},
                        "O3": {"value": 25.0, "unit": "µg/m³", "observed_at": now_iso},
                        "CO": {"value": 1390.0, "unit": "µg/m³", "observed_at": now_iso},
                        "NO": {"value": 6.2, "unit": "µg/m³", "observed_at": now_iso},
                    },
                },
            ]
        }

        with patch.object(
            air_quality_service, "discover_nearby_stations", new=AsyncMock(return_value=fake_discovery)
        ):
            resp = self.client.get(
                "/api/v1/air-quality/current",
                params={"latitude": 23.0258, "longitude": 72.5873, "city": "Ahmedabad"},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["selected_source"], "ground_station")
        self.assertEqual(body["station_info"]["station_id"], "openaq_301387")
        self.assertEqual(body["station_distance_km"], 1.01)
        self.assertTrue(body["naqi_requirements_met"])
        self.assertIsNotNone(body["naqi"])
        self.assertEqual(body["pollutants"]["carbon_monoxide_mg"], 1.39)
        self.assertIn("NO", body["additional_pollutants"])
        self.assertEqual(body["data_quality_status"], "valid")

    def test_delhi_incomplete_station_withholds_naqi_and_preserves_status(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        fake_discovery = {
            "stations": [
                {
                    "station_id": "openaq_23534",
                    "provider_station_id": "23534",
                    "station_name": "AirNow Delhi Monitor",
                    "provider": "openaq",
                    "upstream_provider": "AirNow",
                    "distance_km": 1.9,
                    "is_reporting_usable_data": True,
                    "reporting_pollutants": ["PM2.5"],  # Only 1 pollutant -> CPCB NAQI unmet!
                    "latest_measurement_at": now_iso,
                    "measurement_age_hours": 0.4,
                    "latest_measurements": {
                        "PM2.5": {"value": 240.0, "unit": "µg/m³", "observed_at": now_iso}
                    },
                }
            ]
        }

        with patch.object(
            air_quality_service, "discover_nearby_stations", new=AsyncMock(return_value=fake_discovery)
        ):
            resp = self.client.get(
                "/api/v1/air-quality/current",
                params={"latitude": 28.65195, "longitude": 77.23149, "city": "Delhi"},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["selected_source"], "ground_station")
        self.assertFalse(body["naqi_requirements_met"])
        self.assertIsNone(body["naqi"])
        self.assertEqual(body["data_quality_status"], "insufficient_naqi_criteria")

    def test_mumbai_falls_back_to_open_meteo_and_stale_db_when_offline(self) -> None:
        # 1. No usable ground stations -> Open-Meteo gridded estimate
        with patch.object(
            air_quality_service,
            "discover_nearby_stations",
            new=AsyncMock(return_value={"stations": []}),
        ), patch.object(
            air_quality_service,
            "get_air_quality",
            new=AsyncMock(
                return_value={
                    "pm25": 48.0,
                    "pm10": 88.0,
                    "nitrogen_dioxide": 32.0,
                    "ozone": 44.0,
                    "carbon_monoxide": 700.0,
                    "carbon_monoxide_mg": 0.7,
                    "sulphur_dioxide": 12.0,
                    "time": "2026-12-23T07:00",
                    "naqi": {
                        "aqi": 88,
                        "category": "Satisfactory",
                        "dominant_pollutant": "PM10",
                        "health_message": "Minor breathing discomfort to sensitive people.",
                        "pollutant_indices": {"PM2.5": 80, "PM10": 88, "NO2": 40},
                    },
                }
            ),
        ):
            r_om = self.client.get(
                "/api/v1/air-quality/current",
                params={"latitude": 19.076, "longitude": 72.8777, "city": "Mumbai"},
            )
        self.assertEqual(r_om.status_code, 200)
        self.assertEqual(r_om.json()["selected_source"], "open_meteo_gridded")
        self.assertEqual(r_om.json()["data_quality_status"], "gridded_estimate")

        # 2. Both upstream discovery & Open-Meteo fail -> cached PostgreSQL stale fallback
        async def _seed_mumbai():
            async with self.SessionLocal() as db:
                loc = await upsert_location(
                    db, name="Mumbai", city="Mumbai", state="Maharashtra", latitude=19.076, longitude=72.8777
                )
                await upsert_air_quality_observations(
                    db,
                    [
                        {
                            "location_id": loc.id,
                            "station_id": None,
                            "sensor_id": None,
                            "pollutant": "PM2.5",
                            "value": 51.0,
                            "unit": "µg/m³",
                            "observed_at": datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc),
                            "provider": "openaq_v3",
                            "observation_category": "ground_station",
                            "measurement_type": "government_monitoring_station",
                            "data_quality_status": "valid",
                        }
                    ],
                )
                return loc.id

        loc_id = asyncio.run(_seed_mumbai())
        with patch.object(
            air_quality_service,
            "discover_nearby_stations",
            new=AsyncMock(side_effect=RuntimeError("OpenAQ offline")),
        ), patch.object(
            air_quality_service,
            "get_air_quality",
            new=AsyncMock(side_effect=RuntimeError("Open-Meteo offline")),
        ):
            r_stale = self.client.get(
                "/api/v1/air-quality/current",
                params={"location_id": loc_id},
            )
        self.assertEqual(r_stale.status_code, 200)
        self.assertEqual(r_stale.json()["selected_source"], "cached_ground_station_fallback")
        self.assertEqual(r_stale.json()["data_quality_status"], "stale_fallback")
        self.assertEqual(r_stale.json()["pollutants"]["pm25"], 51.0)

    def test_historical_air_quality_hourly_daily_aggregation_and_validation(self) -> None:
        async def _seed_history():
            async with self.SessionLocal() as db:
                loc = await upsert_location(
                    db, name="Maninagar", city="Ahmedabad", district="Ahmedabad", state="Gujarat", latitude=22.9977, longitude=72.6067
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
                            "available_pollutants": ["PM2.5"],
                            "source_type": "government_monitoring_station",
                        }
                    ],
                    location_id=loc.id,
                )
                st = st_map[("openaq", "5631")]
                await upsert_air_quality_observations(
                    db,
                    [
                        {
                            "location_id": loc.id,
                            "station_id": st.id,
                            "sensor_id": "s1",
                            "pollutant": "PM2.5",
                            "value": 80.0,
                            "unit": "µg/m³",
                            "observed_at": datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc),
                            "provider": "openaq_v3",
                            "observation_category": "ground_station",
                            "measurement_type": "government_monitoring_station",
                            "data_quality_status": "valid",
                        },
                        {
                            "location_id": loc.id,
                            "station_id": st.id,
                            "sensor_id": "s1",
                            "pollutant": "PM2.5",
                            "value": 100.0,
                            "unit": "µg/m³",
                            "observed_at": datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc),
                            "provider": "openaq_v3",
                            "observation_category": "ground_station",
                            "measurement_type": "government_monitoring_station",
                            "data_quality_status": "valid",
                        },
                        {
                            "location_id": loc.id,
                            "station_id": st.id,
                            "sensor_id": "s1",
                            "pollutant": "PM2.5",
                            "value": None,  # Missing reading must not distort daily average!
                            "unit": "µg/m³",
                            "observed_at": datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc),
                            "provider": "openaq_v3",
                            "observation_category": "ground_station",
                            "measurement_type": "government_monitoring_station",
                            "data_quality_status": "missing",
                        },
                    ],
                )
                return loc.id, st.id

        loc_id, st_id = asyncio.run(_seed_history())

        # Daily aggregation on cached range (ensure_fresh=False or complete hit)
        r_daily = self.client.get(
            "/api/v1/air-quality/history",
            params={
                "location_id": loc_id,
                "start_date": "2026-12-20",
                "end_date": "2026-12-20",
                "pollutants": "PM2.5",
                "station_id": st_id,
                "aggregation": "daily",
                "ensure_fresh": False,
            },
        )
        self.assertEqual(r_daily.status_code, 200)
        d_body = r_daily.json()
        self.assertEqual(d_body["pagination"]["total_records"], 1)
        pt = d_body["data"][0]
        self.assertEqual(pt["value"], 90.0)
        self.assertEqual(pt["min_value"], 80.0)
        self.assertEqual(pt["max_value"], 100.0)
        self.assertEqual(pt["sample_count"], 2)

        # Invalid date range -> 422
        r_bad = self.client.get(
            "/api/v1/air-quality/history",
            params={"location_id": loc_id, "start_date": "2026-12-22", "end_date": "2026-12-20"},
        )
        self.assertEqual(r_bad.status_code, 422)

    def test_weather_history_and_forecast_separation(self) -> None:
        async def _seed_weather():
            async with self.SessionLocal() as db:
                loc = await upsert_location(
                    db, name="Ahmedabad", city="Ahmedabad", state="Gujarat", latitude=23.0258, longitude=72.5873
                )
                await upsert_weather_observations(
                    db,
                    [
                        {
                            "location_id": loc.id,
                            "observed_at": datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc),
                            "temperature_2m": 24.0,
                            "relative_humidity_2m": 50.0,
                            "wind_speed_10m": 8.0,
                            "wind_direction_10m": 90.0,
                            "precipitation": 0.0,
                            "source": "open_meteo_weather",
                        },
                        {
                            "location_id": loc.id,
                            "observed_at": datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc),
                            "temperature_2m": 30.0,
                            "relative_humidity_2m": 40.0,
                            "wind_speed_10m": 12.0,
                            "wind_direction_10m": 110.0,
                            "precipitation": 0.2,
                            "source": "open_meteo_weather",
                        },
                    ],
                )
                return loc.id

        loc_id = asyncio.run(_seed_weather())

        w_resp = self.client.get(
            "/api/v1/weather/history",
            params={
                "location_id": loc_id,
                "start_date": "2026-12-20",
                "end_date": "2026-12-20",
                "aggregation": "daily",
                "ensure_fresh": False,
            },
        )
        self.assertEqual(w_resp.status_code, 200)
        w_body = w_resp.json()
        self.assertEqual(w_body["data"][0]["temperature_2m"], 27.0)
        self.assertEqual(w_body["data"][0]["precipitation"], 0.2)

        with patch.object(
            forecast_service,
            "get_forecast",
            new=AsyncMock(
                return_value=[
                    {
                        "time": "2026-12-23T14:00",
                        "pollutants": {"pm25": 70.0, "pm10": 120.0},
                        "aqi": 133,
                        "category": "Moderate",
                        "dominant_pollutant": "PM2.5",
                        "health_message": "Breathing discomfort...",
                    }
                ]
            ),
        ):
            fc_resp = self.client.get(
                "/api/v1/forecast/",
                params={"location_id": loc_id, "hours": 24},
            )
        self.assertEqual(fc_resp.status_code, 200)
        fc_body = fc_resp.json()
        self.assertEqual(fc_body["data_category"], "forecast_prediction")
        self.assertEqual(fc_body["forecast_hours"], 24)
        self.assertEqual(len(fc_body["data"]), 1)

    def test_maninagar_unified_dashboard_and_partial_provider_resilience(self) -> None:
        search_mock = {
            "query": "Maninagar, Ahmedabad",
            "cached": True,
            "results": [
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
                }
            ],
        }
        now_iso = datetime.now(timezone.utc).isoformat()
        cur_mock = {
            "success": True,
            "source": "openaq:CPCB",
            "selected_source": "ground_station",
            "location": {"latitude": 22.997713, "longitude": 72.606717, "city": "Ahmedabad"},
            "time": now_iso,
            "pollutants": {"pm25": 86.5, "pm10": 147.8, "nitrogen_dioxide": 20.0},
            "additional_pollutants": {},
            "naqi": {
                "aqi": 188,
                "category": "Moderate",
                "dominant_pollutant": "PM2.5",
                "health_message": "...",
                "pollutant_indices": {"PM2.5": 188, "PM10": 132, "NO2": 25},
            },
            "naqi_requirements_met": True,
            "station_distance_km": 1.6,
            "data_freshness": "fresh",
            "data_quality_status": "valid",
        }
        stations_mock = {
            "total_stations": 1,
            "usable_stations_count": 1,
            "providers": [{"provider": "openaq", "status": "ok", "message": "ok"}],
            "stations": [{"station_id": "openaq_5631", "station_name": "Maninagar, Ahmedabad - GPCB"}],
        }

        with patch.object(
            dashboard_service, "search_locations", new=AsyncMock(return_value=search_mock)
        ), patch.object(
            dashboard_service, "get_location_current_air_quality", new=AsyncMock(return_value=cur_mock)
        ), patch.object(
            dashboard_service, "discover_nearby_stations", new=AsyncMock(return_value=stations_mock)
        ), patch.object(
            dashboard_service,
            "get_location_forecast",
            new=AsyncMock(side_effect=RuntimeError("Forecast feed temporarily unavailable")),
        ):
            dash_resp = self.client.get(
                "/api/v1/dashboard/air-quality",
                params={"q": "Maninagar, Ahmedabad", "trend_days": 5},
            )

        self.assertEqual(dash_resp.status_code, 200)
        d = dash_resp.json()
        self.assertTrue(d["success"])
        self.assertEqual(d["selected_location"]["name"], "Maninagar")
        self.assertEqual(d["current_air_quality"]["selected_source"], "ground_station")
        self.assertEqual(d["nearby_stations_summary"]["usable_stations_count"], 1)
        self.assertIsNone(d["forecast_summary"])  # Failed cleanly without breaking dashboard!
        self.assertTrue(any("Forecast unavailable" in n for n in d["data_quality_notices"]))
        self.assertIn("cache_status", d["data_availability"])


if __name__ == "__main__":
    unittest.main()
