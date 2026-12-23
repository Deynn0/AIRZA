from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints import data_availability as da_endpoint
from app.api.v1.endpoints import ingestion as ingestion_endpoint
from app.db.base import Base
from app.db.observation_repository import (
    create_or_update_ingestion_metadata,
    upsert_air_quality_observations,
    upsert_forecast_observations,
    upsert_location,
    upsert_monitoring_stations,
)
from app.main import app
from app.services import data_availability_service


class DataAvailabilityAndCachingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_file = Path(self._tmpdir.name) / "phase5_cache_test.db"
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", echo=False)
        self.SessionLocal = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        self.orig_da_sf = da_endpoint.get_session_factory
        self.orig_ing_sf = ingestion_endpoint.get_session_factory
        da_endpoint.get_session_factory = lambda: self.SessionLocal
        ingestion_endpoint.get_session_factory = lambda: self.SessionLocal
        self.client = TestClient(app)

    async def asyncTearDown(self) -> None:
        self.client.close()
        da_endpoint.get_session_factory = self.orig_da_sf
        ingestion_endpoint.get_session_factory = self.orig_ing_sf
        await self.engine.dispose()
        self._tmpdir.cleanup()

    async def _seed_ahmedabad_location_and_station(self):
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
            )
            st_map = await upsert_monitoring_stations(
                db,
                [
                    {
                        "provider": "openaq",
                        "provider_station_id": "5631",
                        "upstream_provider": "CPCB",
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
            return loc, st

    async def test_complete_cache_hit_skips_external_calls_and_isolates_gridded(self) -> None:
        loc, st = await self._seed_ahmedabad_location_and_station()
        async with self.SessionLocal() as db:
            await upsert_air_quality_observations(
                db,
                [
                    {
                        "location_id": loc.id,
                        "station_id": st.id,
                        "sensor_id": "s1",
                        "pollutant": "PM2.5",
                        "value": 78.0,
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
                        "value": 84.0,
                        "unit": "µg/m³",
                        "observed_at": datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc),
                        "provider": "openaq_v3",
                        "observation_category": "ground_station",
                        "measurement_type": "government_monitoring_station",
                        "data_quality_status": "valid",
                    },
                    # Separate gridded observation must NOT leak into ground_station results
                    {
                        "location_id": loc.id,
                        "station_id": None,
                        "sensor_id": None,
                        "pollutant": "PM2.5",
                        "value": 60.0,
                        "unit": "µg/m³",
                        "observed_at": datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc),
                        "provider": "open_meteo_cams",
                        "observation_category": "gridded_modelled",
                        "measurement_type": "gridded_cams_reanalysis",
                        "data_quality_status": "valid",
                    },
                ],
            )

        with patch.object(
            data_availability_service,
            "start_historical_ingestion",
            new=AsyncMock(),
        ) as mock_ingest:
            res = await data_availability_service.ensure_data_availability(
                location_id=loc.id,
                start_date="2026-12-20",
                end_date="2026-12-21",
                pollutants=["PM2.5"],
                data_type="ground_station",
                now_utc=datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc),
                session_factory=self.SessionLocal,
            )

        mock_ingest.assert_not_awaited()
        self.assertEqual(res["cache_decision"], "cache_hit")
        self.assertFalse(res["external_calls_made"])
        self.assertEqual(res["observations_count"], 2)
        self.assertTrue(
            all(obs["observation_category"] == "ground_station" for obs in res["observations"])
        )

    async def test_partial_cache_hit_and_missing_individual_pollutants(self) -> None:
        loc, st = await self._seed_ahmedabad_location_and_station()
        # Seed PM2.5 for all 3 days (20,21,22), PM10 for day 20 only, and a 'missing' NO2 row (must NOT count as covered!)
        async with self.SessionLocal() as db:
            rows = [
                {
                    "location_id": loc.id,
                    "station_id": st.id,
                    "sensor_id": "s1",
                    "pollutant": "PM2.5",
                    "value": 70.0 + d,
                    "unit": "µg/m³",
                    "observed_at": datetime(2026, 12, d, 6, 0, tzinfo=timezone.utc),
                    "provider": "openaq_v3",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "data_quality_status": "valid",
                }
                for d in (20, 21, 22)
            ]
            rows.append(
                {
                    "location_id": loc.id,
                    "station_id": st.id,
                    "sensor_id": "s2",
                    "pollutant": "PM10",
                    "value": 140.0,
                    "unit": "µg/m³",
                    "observed_at": datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc),
                    "provider": "openaq_v3",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "data_quality_status": "valid",
                }
            )
            rows.append(
                {
                    "location_id": loc.id,
                    "station_id": st.id,
                    "sensor_id": "s3",
                    "pollutant": "NO2",
                    "value": None,
                    "unit": "µg/m³",
                    "observed_at": datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc),
                    "provider": "openaq_v3",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "data_quality_status": "missing",
                }
            )
            await upsert_air_quality_observations(db, rows)

        called_slices: list[dict] = []

        async def fake_ingest(**kwargs):
            called_slices.append(
                {
                    "start_date": kwargs["start_date"],
                    "end_date": kwargs["end_date"],
                    "pollutants": kwargs["pollutants"],
                }
            )
            # Simulate storing the requested missing slices into DB
            async with self.SessionLocal() as db:
                s_d = datetime.strptime(kwargs["start_date"], "%Y-%m-%d").date()
                e_d = datetime.strptime(kwargs["end_date"], "%Y-%m-%d").date()
                to_seed = []
                cur = s_d
                while cur <= e_d:
                    for p in kwargs["pollutants"]:
                        to_seed.append(
                            {
                                "location_id": loc.id,
                                "station_id": st.id,
                                "sensor_id": "s_backfill",
                                "pollutant": p,
                                "value": 55.0,
                                "unit": "µg/m³",
                                "observed_at": datetime(cur.year, cur.month, cur.day, 8, 0, tzinfo=timezone.utc),
                                "provider": "openaq_v3",
                                "observation_category": "ground_station",
                                "measurement_type": "government_monitoring_station",
                                "data_quality_status": "valid",
                            }
                        )
                    cur += timedelta(days=1)
                await upsert_air_quality_observations(db, to_seed)
            return {
                "job_id": f"ing_slice_{len(called_slices)}",
                "providers": [{"provider": "openaq_v3", "fetch_status": "success", "error_message": None}],
            }

        with patch.object(
            data_availability_service, "start_historical_ingestion", side_effect=fake_ingest
        ):
            res = await data_availability_service.ensure_data_availability(
                location_id=loc.id,
                start_date="2026-12-20",
                end_date="2026-12-22",
                pollutants=["PM2.5", "PM10", "NO2"],
                preferred_source="openaq",
                data_type="ground_station",
                now_utc=datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc),
                session_factory=self.SessionLocal,
            )

        self.assertEqual(res["cache_decision"], "partial_refreshed")
        self.assertTrue(res["external_calls_made"])
        # PM2.5 and Dec 20 PM10 must NOT be re-downloaded!
        self.assertEqual(
            called_slices,
            [
                {"start_date": "2026-12-20", "end_date": "2026-12-20", "pollutants": ["NO2"]},
                {"start_date": "2026-12-21", "end_date": "2026-12-22", "pollutants": ["NO2", "PM10"]},
            ],
        )
        self.assertEqual(res["availability"]["cache_status"], "complete_hit")

    async def test_complete_cache_miss_triggers_full_ingestion(self) -> None:
        with patch.object(
            data_availability_service,
            "reverse_geocode",
            new=AsyncMock(return_value={"location": {"name": "Mumbai", "city": "Mumbai", "state": "Maharashtra", "provider": "nominatim"}}),
        ), patch.object(
            data_availability_service,
            "start_historical_ingestion",
            new=AsyncMock(
                return_value={
                    "job_id": "ing_miss_1",
                    "providers": [{"provider": "open_meteo_cams", "fetch_status": "success", "error_message": None}],
                }
            ),
        ) as mock_ingest:
            res = await data_availability_service.ensure_data_availability(
                latitude=19.076,
                longitude=72.8777,
                start_date="2026-12-18",
                end_date="2026-12-19",
                pollutants=["PM2.5"],
                data_type="gridded_modelled",
                now_utc=datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc),
                session_factory=self.SessionLocal,
            )

        mock_ingest.assert_awaited_once()
        kwargs = mock_ingest.call_args.kwargs
        self.assertEqual(kwargs["start_date"], "2026-12-18")
        self.assertEqual(kwargs["end_date"], "2026-12-19")
        self.assertEqual(kwargs["sources"], ["openmeteo_aq"])
        self.assertEqual(res["cache_decision"], "cache_miss_ingested")

    async def test_stale_current_data_triggers_refresh_and_provider_failure_returns_stale_fallback(self) -> None:
        loc, st = await self._seed_ahmedabad_location_and_station()
        now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
        stale_ts = now - timedelta(hours=3)  # 180 min old > 30 min current threshold

        async with self.SessionLocal() as db:
            await upsert_air_quality_observations(
                db,
                [
                    {
                        "location_id": loc.id,
                        "station_id": st.id,
                        "sensor_id": "s1",
                        "pollutant": "PM2.5",
                        "value": 91.0,
                        "unit": "µg/m³",
                        "observed_at": stale_ts,
                        "provider": "openaq_v3",
                        "observation_category": "ground_station",
                        "measurement_type": "government_monitoring_station",
                        "data_quality_status": "valid",
                    }
                ],
            )

        # Case E: provider unavailable during current refresh -> must return existing stale record + warning
        with patch.object(
            data_availability_service,
            "start_historical_ingestion",
            new=AsyncMock(
                return_value={
                    "job_id": "ing_fail_1",
                    "providers": [
                        {
                            "provider": "openaq_v3",
                            "fetch_status": "error",
                            "error_message": "OpenAQ rate limit 429",
                        }
                    ],
                }
            ),
        ):
            res = await data_availability_service.ensure_data_availability(
                location_id=loc.id,
                start_date="2026-12-23",
                end_date="2026-12-23",
                pollutants=["PM2.5"],
                preferred_source="openaq",
                data_type="ground_station",
                cache_policy="current",
                freshness_minutes=30,
                now_utc=now,
                session_factory=self.SessionLocal,
            )

        self.assertEqual(res["cache_decision"], "stale_fallback")
        self.assertTrue(res["is_stale_or_partial"])
        self.assertEqual(res["observations_count"], 1)
        self.assertEqual(res["observations"][0]["value"], 91.0)
        self.assertTrue(any("OpenAQ rate limit 429" in w for w in res["provider_warnings"]))

    async def test_concurrent_requests_coalesce_and_active_db_job_prevents_duplicate_ingestion(self) -> None:
        loc, _st = await self._seed_ahmedabad_location_and_station()
        now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

        # 1. Active DB ingestion job prevents duplicate ingestion
        async with self.SessionLocal() as db:
            await create_or_update_ingestion_metadata(
                db,
                job_id="ing_running_existing",
                provider="openaq_v3",
                dataset_kind="air_quality",
                location_id=loc.id,
                station_id=None,
                requested_start_at=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                requested_end_at=datetime(2026, 12, 22, 23, 59, 59, tzinfo=timezone.utc),
                fetch_status="running",
            )

        with patch.object(
            data_availability_service, "start_historical_ingestion", new=AsyncMock()
        ) as mock_ingest:
            dedup_res = await data_availability_service.ensure_data_availability(
                location_id=loc.id,
                start_date="2026-12-20",
                end_date="2026-12-22",
                pollutants=["PM2.5"],
                preferred_source="openaq",
                now_utc=now,
                session_factory=self.SessionLocal,
            )
        mock_ingest.assert_not_awaited()
        self.assertEqual(dedup_res["cache_decision"], "deduplicated_inflight_job")
        self.assertEqual(dedup_res["triggered_job_ids"], ["ing_running_existing"])

        # 2. Simultaneous concurrent coroutines for a clean cache miss invoke ingestion ONLY ONCE
        calls = 0

        async def slow_ingest(**_kwargs):
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return {
                "job_id": "ing_concurrent_shared",
                "providers": [{"provider": "open_meteo_cams", "fetch_status": "success", "error_message": None}],
            }

        with patch.object(
            data_availability_service, "start_historical_ingestion", side_effect=slow_ingest
        ):
            r1, r2 = await asyncio.gather(
                data_availability_service.ensure_data_availability(
                    location_id=loc.id,
                    start_date="2026-12-15",
                    end_date="2026-12-16",
                    pollutants=["PM2.5"],
                    data_type="gridded_modelled",
                    now_utc=now,
                    session_factory=self.SessionLocal,
                ),
                data_availability_service.ensure_data_availability(
                    location_id=loc.id,
                    start_date="2026-12-15",
                    end_date="2026-12-16",
                    pollutants=["PM2.5"],
                    data_type="gridded_modelled",
                    now_utc=now,
                    session_factory=self.SessionLocal,
                ),
            )

        self.assertEqual(calls, 1)
        self.assertEqual(r1["triggered_job_ids"], ["ing_concurrent_shared"])
        self.assertEqual(r2["triggered_job_ids"], ["ing_concurrent_shared"])
        self.assertTrue(
            any("duplicate ingestion prevented" in w for w in (r1["provider_warnings"] + r2["provider_warnings"]))
        )

    async def test_api_endpoints_and_forecast_cache_policy(self) -> None:
        loc, st = await self._seed_ahmedabad_location_and_station()
        now = datetime.now(timezone.utc)
        async with self.SessionLocal() as db:
            await upsert_air_quality_observations(
                db,
                [
                    {
                        "location_id": loc.id,
                        "station_id": st.id,
                        "sensor_id": "s1",
                        "pollutant": "PM2.5",
                        "value": 64.0,
                        "unit": "µg/m³",
                        "observed_at": datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc),
                        "provider": "openaq_v3",
                        "observation_category": "ground_station",
                        "measurement_type": "government_monitoring_station",
                        "data_quality_status": "valid",
                    }
                ],
            )
            await upsert_forecast_observations(
                db,
                [
                    {
                        "location_id": loc.id,
                        "issued_at": now - timedelta(minutes=20),
                        "forecast_for": now + timedelta(hours=4),
                        "horizon_hours": 4,
                        "pm25": 95.0,
                        "provider": "open_meteo_forecast",
                        "model_name": "cams",
                    }
                ],
            )
            await create_or_update_ingestion_metadata(
                db,
                job_id="ing_api_alias_check",
                provider="openaq_v3",
                dataset_kind="air_quality",
                location_id=loc.id,
                station_id=None,
                requested_start_at=datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc),
                requested_end_at=datetime(2026, 12, 22, 23, 59, 59, tzinfo=timezone.utc),
                fetch_status="success",
                records_upserted=1,
                last_successful_ingestion_at=now,
            )

        # 1. GET /api/v1/data-availability (ground station partial/complete)
        da_resp = self.client.get(
            "/api/v1/data-availability",
            params={
                "location_id": loc.id,
                "start_date": "2026-12-22",
                "end_date": "2026-12-22",
                "pollutants": "PM2.5,PM10",
                "data_type": "ground_station",
            },
        )
        self.assertEqual(da_resp.status_code, 200)
        da_body = da_resp.json()
        self.assertEqual(da_body["cache_status"], "partial_hit")
        self.assertEqual(da_body["available_pollutants"], ["PM2.5"])
        self.assertEqual(da_body["missing_pollutants"], ["PM10"])
        self.assertEqual(len(da_body["station_coverage"]), 1)

        # 2. Forecast policy returns fresh complete_hit separately
        fc_resp = self.client.get(
            "/api/v1/data-availability",
            params={
                "location_id": loc.id,
                "start_date": now.date().isoformat(),
                "end_date": (now + timedelta(days=1)).date().isoformat(),
                "data_type": "forecast",
                "cache_policy": "forecast",
            },
        )
        self.assertEqual(fc_resp.status_code, 200)
        self.assertEqual(fc_resp.json()["cache_status"], "complete_hit")

        # 3. POST /api/v1/data-availability/ensure (complete hit for PM2.5 only)
        ensure_resp = self.client.post(
            "/api/v1/data-availability/ensure",
            json={
                "location_id": loc.id,
                "start_date": "2026-12-22",
                "end_date": "2026-12-22",
                "pollutants": ["PM2.5"],
                "data_type": "ground_station",
            },
        )
        self.assertEqual(ensure_resp.status_code, 200)
        self.assertEqual(ensure_resp.json()["cache_decision"], "cache_hit")
        self.assertFalse(ensure_resp.json()["external_calls_made"])

        # 4. GET /api/v1/ingestion/{job_id} endpoint required by Phase 5
        job_resp = self.client.get("/api/v1/ingestion/ing_api_alias_check")
        self.assertEqual(job_resp.status_code, 200)
        self.assertEqual(job_resp.json()["job_id"], "ing_api_alias_check")
        self.assertEqual(job_resp.json()["status"], "success")


if __name__ == "__main__":
    unittest.main()
