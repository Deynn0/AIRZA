from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.observation_repository import (
    create_or_update_ingestion_metadata,
    upsert_air_quality_observations,
    upsert_forecast_observations,
    upsert_location,
    upsert_monitoring_stations,
    upsert_weather_observations,
)
from app.models.air_quality import AirQualityObservation, IngestionMetadata
from app.models.forecast import ForecastObservation
from app.models.location import Location, MonitoringStationRecord
from app.models.weather import WeatherObservation


class HistoricalDatabaseArchitectureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.SessionLocal = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_relationships_multiple_providers_multi_sensor_and_dedup(self) -> None:
        async with self.SessionLocal() as db:
            loc = await upsert_location(
                db,
                name="Maninagar",
                city="Ahmedabad",
                district="Ahmedabad",
                state="Gujarat",
                latitude=22.9977,
                longitude=72.6067,
                location_type="suburb",
                geocoding_provider="nominatim",
            )
            # Repeat upsert returns same location ID
            loc_again = await upsert_location(
                db,
                name="Maninagar",
                city="Ahmedabad",
                district="Ahmedabad",
                state="Gujarat",
                latitude=22.9977,
                longitude=72.6067,
            )
            self.assertEqual(loc.id, loc_again.id)

            # Same physical site tracked under two providers
            stations_map = await upsert_monitoring_stations(
                db,
                [
                    {
                        "provider": "openaq",
                        "provider_station_id": "5631",
                        "upstream_provider": "CPCB",
                        "station_name": "Maninagar, Ahmedabad - GPCB",
                        "latitude": 23.002657,
                        "longitude": 72.591912,
                        "available_pollutants": ["PM2.5", "PM10"],
                        "source_type": "government_monitoring_station",
                    },
                    {
                        "provider": "cpcb_datagovin",
                        "provider_station_id": "Maninagar, Ahmedabad - GPCB",
                        "upstream_provider": "CPCB",
                        "station_name": "Maninagar, Ahmedabad - GPCB",
                        "latitude": 23.002657,
                        "longitude": 72.591912,
                        "available_pollutants": ["PM2.5"],
                        "source_type": "government_monitoring_station",
                    },
                ],
                location_id=loc.id,
            )
            self.assertEqual(len(stations_map), 2)
            oa_st = stations_map[("openaq", "5631")]
            cpcb_st = stations_map[("cpcb_datagovin", "Maninagar, Ahmedabad - GPCB")]
            self.assertNotEqual(oa_st.id, cpcb_st.id)
            self.assertEqual(oa_st.monitor_type, "government")

            ts_ist = datetime.fromisoformat("2026-12-23T10:30:00+05:30")
            ts_utc = datetime.fromisoformat("2026-12-23T05:00:00+00:00")

            # Multiple sensors at same station + missing pollutant + gridded record (station_id=None)
            obs_payload = [
                {
                    "location_id": loc.id,
                    "station_id": oa_st.id,
                    "sensor_id": "12235671",
                    "pollutant": "PM2.5",
                    "value": 86.5,
                    "unit": "µg/m³",
                    "observed_at": ts_ist,
                    "provider": "openaq_v3",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "data_quality_status": "valid",
                },
                {
                    "location_id": loc.id,
                    "station_id": oa_st.id,
                    "sensor_id": "99999999",  # Secondary co-located sensor
                    "pollutant": "PM2.5",
                    "value": 88.0,
                    "unit": "µg/m³",
                    "observed_at": ts_ist,
                    "provider": "openaq_v3",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "data_quality_status": "valid",
                },
                {
                    "location_id": loc.id,
                    "station_id": oa_st.id,
                    "sensor_id": "12235670",
                    "pollutant": "PM10",
                    "value": None,  # Missing reading preserved cleanly
                    "unit": "µg/m³",
                    "observed_at": ts_ist,
                    "provider": "openaq_v3",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "data_quality_status": "missing",
                },
                {
                    "location_id": loc.id,
                    "station_id": None,  # Gridded model estimate (nullable station_id)
                    "sensor_id": None,
                    "pollutant": "PM2.5",
                    "value": 74.2,
                    "unit": "µg/m³",
                    "observed_at": ts_utc,
                    "provider": "open_meteo_cams",
                    "observation_category": "gridded_modelled",
                    "measurement_type": "gridded_cams_reanalysis",
                    "data_quality_status": "valid",
                },
            ]
            count1 = await upsert_air_quality_observations(db, obs_payload)
            self.assertEqual(count1, 4)

            # Re-inserting equivalent UTC timestamp (same moment as IST) must upsert idempotently
            obs_duplicate_utc = dict(obs_payload[0], observed_at=ts_utc, value=87.1)
            obs_duplicate_gridded = dict(obs_payload[3], observed_at=ts_ist, value=75.0)
            await upsert_air_quality_observations(db, [obs_duplicate_utc, obs_duplicate_gridded])

            all_obs = (await db.execute(select(AirQualityObservation))).scalars().all()
            self.assertEqual(len(all_obs), 4)
            updated_sensor = [o for o in all_obs if o.sensor_id == "12235671"][0]
            self.assertEqual(updated_sensor.value, 87.1)
            missing_pm10 = [o for o in all_obs if o.pollutant == "PM10"][0]
            self.assertIsNone(missing_pm10.value)
            self.assertEqual(missing_pm10.data_quality_status, "missing")

            # Weather + Forecast observations remain separated and deduplicated
            await upsert_weather_observations(
                db,
                [
                    {
                        "location_id": loc.id,
                        "station_id": None,
                        "observed_at": ts_ist,
                        "temperature_2m": 26.4,
                        "relative_humidity_2m": 52.0,
                        "wind_speed_10m": 8.5,
                        "wind_direction_10m": 110.0,
                        "surface_pressure": 1012.0,
                        "precipitation": 0.0,
                        "source": "open_meteo_weather",
                    }
                ],
            )
            await upsert_forecast_observations(
                db,
                [
                    {
                        "location_id": loc.id,
                        "issued_at": ts_utc,
                        "forecast_for": ts_utc + timedelta(hours=6),
                        "horizon_hours": 6,
                        "pm25": 95.0,
                        "naqi_predicted": 215,
                        "provider": "open_meteo_forecast",
                        "model_name": "cams_global",
                    }
                ],
            )
            self.assertEqual(len((await db.execute(select(WeatherObservation))).scalars().all()), 1)
            self.assertEqual(len((await db.execute(select(ForecastObservation))).scalars().all()), 1)

            # IngestionMetadata tracks job provenance
            meta = await create_or_update_ingestion_metadata(
                db,
                job_id="job_test_1",
                provider="openaq_v3",
                dataset_kind="air_quality",
                location_id=loc.id,
                station_id=oa_st.id,
                requested_start_at=ts_utc - timedelta(days=7),
                requested_end_at=ts_utc,
                fetch_status="success",
                records_upserted=3,
                last_successful_ingestion_at=ts_utc,
            )
            self.assertEqual(meta.fetch_status, "success")
            self.assertEqual(len((await db.execute(select(IngestionMetadata))).scalars().all()), 1)

    async def test_rejects_invalid_observation_category_via_check_constraint(self) -> None:
        async with self.SessionLocal() as db:
            loc = await upsert_location(
                db, name="Delhi", state="Delhi", latitude=28.65195, longitude=77.23149
            )
            bad_row = AirQualityObservation(
                observation_key="bad_cat_key",
                location_id=loc.id,
                station_id=None,
                pollutant="PM2.5",
                value=100.0,
                unit="µg/m³",
                observed_at=datetime.now(timezone.utc),
                provider="test",
                observation_category="forecast_prediction",  # Forbidden here!
                measurement_type="forecast",
                data_quality_status="valid",
            )
            db.add(bad_row)
            with self.assertRaises(IntegrityError):
                await db.commit()
            await db.rollback()


class AlembicMigrationRoundtripTests(unittest.TestCase):
    def test_alembic_upgrade_and_downgrade_0002(self) -> None:
        backend_root = Path(__file__).resolve().parent.parent
        alembic_ini = backend_root / "alembic.ini"
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "migration_test.db"
            engine = create_engine(f"sqlite:///{db_path}")
            try:
                cfg = Config(str(alembic_ini))
                cfg.set_main_option("script_location", str(backend_root / "alembic"))

                with engine.begin() as conn:
                    cfg.attributes["connection"] = conn
                    command.upgrade(cfg, "0001_initial_tables")
                    insp = inspect(conn)
                    tables_0001 = set(insp.get_table_names())
                    self.assertTrue({"users", "households", "anomaly_detections"}.issubset(tables_0001))

                    command.upgrade(cfg, "0002_location_historical_tables")
                    insp = inspect(conn)
                    tables_0002 = set(insp.get_table_names())
                    expected_0002 = {
                        "locations",
                        "monitoring_stations",
                        "air_quality_observations",
                        "weather_observations",
                        "forecast_observations",
                        "ingestion_metadata",
                    }
                    self.assertTrue(expected_0002.issubset(tables_0002))

                    # Downgrade back to 0001 preserves core tables and cleanly drops Phase 3 tables
                    command.downgrade(cfg, "0001_initial_tables")
                    insp = inspect(conn)
                    tables_after_down = set(insp.get_table_names())
                    self.assertTrue({"users", "households", "anomaly_detections"}.issubset(tables_after_down))
                    for t in expected_0002:
                        self.assertNotIn(t, tables_after_down)

                    # Re-upgrade cleanly back to head
                    command.upgrade(cfg, "head")
                    insp = inspect(conn)
                    self.assertTrue(expected_0002.issubset(set(insp.get_table_names())))
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
