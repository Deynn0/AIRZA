from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints import ingestion as ingestion_endpoint
from app.core.config import settings
from app.db.base import Base
from app.ingestion import openaq_client
from app.ingestion.weather_client import WeatherObservationSet
from app.main import app
from app.ml.data.schemas import IngestionSourceReport
from app.models.air_quality import AirQualityObservation, IngestionMetadata
from app.models.location import MonitoringStationRecord
from app.models.weather import WeatherObservation
from app.processing.cleaning import normalize_historical_observations
from app.services import historical_ingestion_service


class HistoricalNormalizationTests(unittest.TestCase):
    def test_unit_conversion_invalid_rejection_missing_and_utc_normalization(self) -> None:
        raw_rows = [
            {
                "timestamp": "2026-12-20T10:00:00+05:30",
                "timezone": "Asia/Kolkata",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "1001",
                "pollutant": "co",
                "value": 1390.0,
                "unit": "ug/m3",  # Must convert to mg/m³ -> 1.39
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "2026-12-20T04:30:00Z",  # Same UTC instant as above!
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "1001",
                "pollutant": "CO",
                "value": 1.39,
                "unit": "mg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "2026-12-20T05:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "1002",
                "pollutant": "pm25",
                "value": -25.0,  # Physically invalid -> rejected
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "2026-12-20T05:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "1003",
                "pollutant": "pm10",
                "value": None,  # Missing preserved as missing without fabrication
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "not-a-timestamp",
                "provider": "openaq_v3",
                "pollutant": "pm25",
                "value": 50.0,
                "observation_category": "ground_station",
            },
        ]
        norm, stats = normalize_historical_observations(
            raw_rows,
            location_id=1,
            station_id_map={("openaq", "5631"): 10},
        )
        self.assertEqual(stats["invalid_rejected_count"], 1)
        self.assertEqual(stats["invalid_timestamp_dropped"], 1)
        self.assertEqual(stats["duplicates_collapsed"], 1)
        self.assertEqual(len(norm), 2)

        co_row = [r for r in norm if r["pollutant"] == "CO"][0]
        self.assertEqual(co_row["value"], 1.39)
        self.assertEqual(co_row["unit"], "mg/m³")
        self.assertEqual(co_row["observed_at"], datetime(2026, 12, 20, 4, 30, tzinfo=timezone.utc))
        self.assertEqual(co_row["station_id"], 10)

        pm10_row = [r for r in norm if r["pollutant"] == "PM10"][0]
        self.assertIsNone(pm10_row["value"])
        self.assertEqual(pm10_row["data_quality_status"], "missing")


class HistoricalIngestionPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.SessionLocal = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        app.dependency_overrides[ingestion_endpoint.get_session_factory] = lambda: self.SessionLocal
        self.original_get_sf = ingestion_endpoint.get_session_factory
        ingestion_endpoint.get_session_factory = lambda: self.SessionLocal
        self.client = TestClient(app)

    async def asyncTearDown(self) -> None:
        ingestion_endpoint.get_session_factory = self.original_get_sf
        app.dependency_overrides.clear()
        await self.engine.dispose()

    def _mock_discovery_ahmedabad(self):
        stations = [
            {
                "station_id": "openaq_301387",
                "provider_station_id": "301387",
                "station_name": "Raikhad, Ahmedabad - IITM",
                "provider": "openaq",
                "upstream_provider": "CPCB",
                "owner": "IITM",
                "source_type": "government_monitoring_station",
                "latitude": 23.020509,
                "longitude": 72.579261,
                "distance_km": 1.01,
                "available_pollutants": ["PM2.5", "PM10"],
                "station_metadata": {
                    "sensors": [
                        {"id": "12236549", "pollutant": "PM2.5", "unit": "µg/m³"},
                        {"id": "12236548", "pollutant": "PM10", "unit": "µg/m³"},
                    ]
                },
            },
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
                "distance_km": 2.62,
                "available_pollutants": ["PM2.5"],
                "station_metadata": {
                    "sensors": [{"id": "12235671", "pollutant": "PM2.5", "unit": "µg/m³"}]
                },
            },
        ]
        return {
            "success": True,
            "stations": stations,
            "total_stations": 2,
            "providers": [],
        }

    async def test_ahmedabad_end_to_end_and_duplicate_idempotency(self) -> None:
        oa_rows = [
            {
                "timestamp": "2026-12-20T05:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "301387",
                "sensor_id": "12236549",
                "pollutant": "PM2.5",
                "value": 89.4,
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
            {
                "timestamp": "2026-12-20T05:00:00Z",
                "timezone": "UTC",
                "provider": "openaq_v3",
                "provider_station_id": "5631",
                "sensor_id": "12235671",
                "pollutant": "PM2.5",
                "value": 82.1,
                "unit": "µg/m³",
                "observation_category": "ground_station",
                "measurement_type": "government_monitoring_station",
            },
        ]
        om_rows = [
            {
                "timestamp": "2026-12-20T05:00:00Z",
                "timezone": "UTC",
                "provider": "open_meteo_cams",
                "provider_station_id": None,
                "sensor_id": None,
                "pollutant": "PM2.5",
                "value": 71.0,
                "unit": "µg/m³",
                "observation_category": "gridded_modelled",
                "measurement_type": "gridded_cams_reanalysis",
            }
        ]
        wset = WeatherObservationSet(
            latitude=23.0258,
            longitude=72.5873,
            timezone="Asia/Kolkata",
            source="open_meteo_weather",
            units={"temperature_2m": "°C"},
            observations=[
                (
                    1766206800.0,
                    "2026-12-20T10:30:00+05:30",
                    {
                        "weather_source": "open_meteo_weather_archive",
                        "temperature_2m": 25.0,
                        "relative_humidity_2m": 45.0,
                        "wind_speed_10m": 7.2,
                        "wind_direction_10m": 90.0,
                        "surface_pressure": 1014.0,
                        "precipitation": 0.0,
                    },
                )
            ],
        )

        with patch.object(
            historical_ingestion_service,
            "reverse_geocode",
            new=AsyncMock(return_value={"location": {"name": "Ahmedabad", "city": "Ahmedabad", "state": "Gujarat", "provider": "nominatim"}}),
        ), patch.object(
            historical_ingestion_service,
            "discover_nearby_stations",
            new=AsyncMock(return_value=self._mock_discovery_ahmedabad()),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openaq_historical_measurements",
            new=AsyncMock(
                return_value=(
                    oa_rows,
                    {"completed_sensors": ["301387:12236549", "5631:12235671"]},
                    IngestionSourceReport(source="openaq_v3", status="ok", records_collected=2, stations_count=2),
                )
            ),
        ), patch.object(
            historical_ingestion_service,
            "fetch_cpcb_historical_for_location",
            new=AsyncMock(
                return_value=(
                    [],
                    {},
                    IngestionSourceReport(source="cpcb_datagovin", status="unavailable", message="data.gov.in CPCB timeout"),
                )
            ),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openmeteo_aq_long_observations",
            new=AsyncMock(
                return_value=(
                    om_rows,
                    IngestionSourceReport(source="open_meteo_cams", status="ok", records_collected=1),
                )
            ),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openmeteo_weather_for_coords",
            new=AsyncMock(
                return_value=(
                    wset,
                    IngestionSourceReport(source="open_meteo_weather", status="ok", records_collected=1),
                )
            ),
        ):
            r1 = await historical_ingestion_service.start_historical_ingestion(
                latitude=23.0258,
                longitude=72.5873,
                start_date="2026-12-20",
                end_date="2026-12-21",
                run_in_background=False,
                session_factory=self.SessionLocal,
            )
            # Run a duplicate second job on the exact same range & location -> DB counts must NOT double
            r2 = await historical_ingestion_service.start_historical_ingestion(
                location_id=r1["location_id"],
                start_date="2026-12-20",
                end_date="2026-12-21",
                run_in_background=False,
                session_factory=self.SessionLocal,
            )

        self.assertEqual(r1["status"], "partial")  # cpcb unavailable, others succeeded
        self.assertEqual(r1["stations_discovered"], 2)
        self.assertEqual(r2["total_records_upserted"], 4)

        async with self.SessionLocal() as db:
            aq_rows = (await db.execute(select(AirQualityObservation))).scalars().all()
            w_rows = (await db.execute(select(WeatherObservation))).scalars().all()
            st_rows = (await db.execute(select(MonitoringStationRecord))).scalars().all()

        self.assertEqual(len(aq_rows), 3)  # 2 ground_station + 1 gridded_modelled (no duplicates!)
        self.assertEqual(len(w_rows), 1)
        self.assertEqual(len(st_rows), 2)
        gridded = [r for r in aq_rows if r.observation_category == "gridded_modelled"]
        self.assertEqual(len(gridded), 1)
        self.assertIsNone(gridded[0].station_id)

    async def test_delhi_interrupted_and_resumed_job(self) -> None:
        call_state = {"openmeteo_calls": 0}

        async def flaky_cams(**_kwargs):
            call_state["openmeteo_calls"] += 1
            if call_state["openmeteo_calls"] == 1:
                raise asyncio.CancelledError("Simulated worker interruption mid-job")
            return (
                [
                    {
                        "timestamp": "2026-12-20T06:00:00Z",
                        "timezone": "UTC",
                        "provider": "open_meteo_cams",
                        "provider_station_id": None,
                        "sensor_id": None,
                        "pollutant": "PM2.5",
                        "value": 210.0,
                        "unit": "µg/m³",
                        "observation_category": "gridded_modelled",
                        "measurement_type": "gridded_cams_reanalysis",
                    }
                ],
                IngestionSourceReport(source="open_meteo_cams", status="ok", records_collected=1),
            )

        with patch.object(
            historical_ingestion_service,
            "reverse_geocode",
            new=AsyncMock(return_value={"location": {"name": "Delhi", "city": "Delhi", "state": "Delhi", "provider": "nominatim"}}),
        ), patch.object(
            historical_ingestion_service,
            "discover_nearby_stations",
            new=AsyncMock(return_value={"success": True, "stations": [], "total_stations": 0, "providers": []}),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openaq_historical_measurements",
            new=AsyncMock(
                return_value=(
                    [],
                    {"completed_sensors": []},
                    IngestionSourceReport(source="openaq_v3", status="unavailable", message="No sensors"),
                )
            ),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openmeteo_aq_long_observations",
            side_effect=flaky_cams,
        ) as mock_cams, patch.object(
            historical_ingestion_service,
            "fetch_openmeteo_weather_for_coords",
            new=AsyncMock(return_value=(None, IngestionSourceReport(source="open_meteo_weather", status="ok"))),
        ):
            with self.assertRaises(asyncio.CancelledError):
                await historical_ingestion_service.start_historical_ingestion(
                    latitude=28.65195,
                    longitude=77.23149,
                    start_date="2026-12-20",
                    end_date="2026-12-21",
                    sources=["openmeteo_aq"],
                    run_in_background=False,
                    session_factory=self.SessionLocal,
                )

            # Inspect persisted interrupted job in DB
            async with self.SessionLocal() as db:
                metas = (await db.execute(select(IngestionMetadata))).scalars().all()
                self.assertEqual(len(metas), 1)
                job_id = metas[0].job_id
                self.assertEqual(metas[0].fetch_status, "interrupted")

            # Resume via API endpoint -> succeeds cleanly
            resumed = await historical_ingestion_service.resume_historical_ingestion(
                job_id=job_id,
                run_in_background=False,
                session_factory=self.SessionLocal,
            )
            self.assertIsNotNone(resumed)
            self.assertEqual(resumed["status"], "success")
            self.assertEqual(resumed["total_records_upserted"], 1)
            self.assertEqual(mock_cams.await_count, 2)

    async def test_openaq_pagination_backoff_and_sensor_checkpoint_resume(self) -> None:
        from dataclasses import replace

        class _Resp:
            def __init__(self, code: int, payload: dict):
                self.status_code = code
                self._payload = payload
                self.headers = {}

            def json(self) -> dict:
                return self._payload

        stations = [
            {
                "provider_station_id": "5631",
                "station_name": "Maninagar",
                "provider": "openaq",
                "upstream_provider": "CPCB",
                "owner": "GPCB",
                "source_type": "government_monitoring_station",
                "station_metadata": {
                    "sensors": [
                        {"id": "101", "pollutant": "PM2.5", "unit": "µg/m³"},
                        {"id": "102", "pollutant": "PM10", "unit": "µg/m³"},
                    ]
                },
            }
        ]
        # Page 1 returns 1000 items to force page 2 fetch, page 2 returns 1 item
        page1_items = [
            {
                "period": {"datetimeTo": {"utc": f"2026-12-20T{i % 24:02d}:00:00Z"}},
                "value": 50.0 + i * 0.01,
            }
            for i in range(1000)
        ]
        page2_items = [
            {"period": {"datetimeTo": {"utc": "2026-12-21T01:00:00Z"}}, "value": 99.0}
        ]
        calls: list[tuple[str, int]] = []

        async def fake_rl(_client, url, params=None, **_kwargs):
            page = int((params or {}).get("page", 1))
            calls.append((url, page))
            if "/sensors/101/" in url:
                return _Resp(200, {"results": page1_items if page == 1 else page2_items})
            if "/sensors/102/" in url:
                return _Resp(503, {})  # Timeout/error on sensor 102
            return _Resp(404, {})

        checkpoints: list[dict] = []

        async def save_cp(state: dict) -> None:
            checkpoints.append(state)

        fake_settings = replace(settings, openaq_api_key="test-key")
        with patch.object(openaq_client, "settings", fake_settings), patch.object(
            openaq_client, "_get_with_rate_limit", side_effect=fake_rl
        ):
            rows, cp_state, rep = await openaq_client.fetch_openaq_historical_measurements(
                stations=stations,
                start_date="2026-12-20",
                end_date="2026-12-21",
                pollutants=["PM2.5", "PM10"],
                on_checkpoint=save_cp,
            )

            self.assertEqual(rep.status, "partial")
            self.assertEqual(len(rows), 1001)
            self.assertIn("5631:101", cp_state["completed_sensors"])
            self.assertNotIn("5631:102", cp_state["completed_sensors"])
            self.assertEqual(len(checkpoints), 1)

            # Now resume from cp_state cleanly with 102 working -> 101 must NOT be re-queried!
            calls.clear()

            async def fake_rl_resume(_client, url, params=None, **_kwargs):
                calls.append((url, int((params or {}).get("page", 1))))
                if "/sensors/102/" in url:
                    return _Resp(
                        200,
                        {
                            "results": [
                                {"period": {"datetimeTo": {"utc": "2026-12-21T02:00:00Z"}}, "value": 140.0}
                            ]
                        },
                    )
                raise AssertionError(f"Should not re-query completed sensor: {url}")

            with patch.object(openaq_client, "_get_with_rate_limit", side_effect=fake_rl_resume):
                res_rows, res_state, res_rep = await openaq_client.fetch_openaq_historical_measurements(
                    stations=stations,
                    start_date="2026-12-20",
                    end_date="2026-12-21",
                    pollutants=["PM2.5", "PM10"],
                    resume_state=cp_state,
                )
            self.assertEqual(res_rep.status, "ok")
            self.assertEqual(len(res_rows), 1)
            self.assertEqual(sorted(res_state["completed_sensors"]), ["5631:101", "5631:102"])


class IngestionBackgroundApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_file = Path(self._tmpdir.name) / "bg_ingestion_test.db"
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
        self.original_get_sf = ingestion_endpoint.get_session_factory
        ingestion_endpoint.get_session_factory = lambda: self.SessionLocal
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        ingestion_endpoint.get_session_factory = self.original_get_sf
        asyncio.run(self.engine.dispose())
        self._tmpdir.cleanup()

    def test_api_background_execution_status_and_resume_endpoints(self) -> None:
        with patch.object(
            historical_ingestion_service,
            "reverse_geocode",
            new=AsyncMock(return_value={"location": {"name": "Delhi", "city": "Delhi", "state": "Delhi", "provider": "nominatim"}}),
        ), patch.object(
            historical_ingestion_service,
            "fetch_openmeteo_aq_long_observations",
            new=AsyncMock(
                return_value=(
                    [
                        {
                            "timestamp": "2026-12-21T00:00:00Z",
                            "timezone": "UTC",
                            "provider": "open_meteo_cams",
                            "provider_station_id": None,
                            "sensor_id": None,
                            "pollutant": "PM2.5",
                            "value": 180.0,
                            "unit": "µg/m³",
                            "observation_category": "gridded_modelled",
                            "measurement_type": "gridded_cams_reanalysis",
                        }
                    ],
                    IngestionSourceReport(source="open_meteo_cams", status="ok", records_collected=1),
                )
            ),
        ):
            post_resp = self.client.post(
                "/api/v1/ingestion/historical",
                json={
                    "latitude": 28.65195,
                    "longitude": 77.23149,
                    "start_date": "2026-12-21",
                    "end_date": "2026-12-21",
                    "sources": ["openmeteo_aq"],
                    "run_in_background": True,
                },
            )
            self.assertEqual(post_resp.status_code, 202)
            job_id = post_resp.json()["job_id"]

            body = None
            for _ in range(30):
                status_resp = self.client.get(f"/api/v1/ingestion/jobs/{job_id}")
                self.assertEqual(status_resp.status_code, 200)
                body = status_resp.json()
                if body["status"] not in {"queued", "running"}:
                    break
                time.sleep(0.05)

            self.assertIsNotNone(body)
            self.assertEqual(body["status"], "success")
            self.assertEqual(body["total_records_upserted"], 1)

            # Resuming an already completed job succeeds idempotently
            res_resp = self.client.post(f"/api/v1/ingestion/jobs/{job_id}/resume")
            self.assertEqual(res_resp.status_code, 200)
            self.assertEqual(res_resp.json()["status"], "success")

        missing_resp = self.client.get("/api/v1/ingestion/jobs/nonexistent_job")
        self.assertEqual(missing_resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
