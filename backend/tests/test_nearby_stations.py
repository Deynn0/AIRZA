from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.engines.location_intelligence import (
    evaluate_station_data_quality,
    rank_nearby_stations,
)
from app.ingestion import cpcb_client, openaq_client
from app.main import app
from app.services import station_discovery_service


class _FakeHttpResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.headers = {}

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class OpenAQStationDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_openaq_discovers_stations_skips_missing_coords_and_fetches_latest(self) -> None:
        now_utc = datetime.now(timezone.utc)
        fresh_iso = (now_utc - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

        locations_payload = {
            "results": [
                {
                    "id": 5631,
                    "name": "Maninagar, Ahmedabad - GPCB",
                    "locality": "Maninagar",
                    "owner": {"id": 8536, "name": "Gujarat Pollution Control Board"},
                    "provider": {"id": 168, "name": "CPCB"},
                    "isMonitor": True,
                    "isMobile": False,
                    "coordinates": {"latitude": 23.002657, "longitude": 72.591912},
                    "datetimeLast": {"utc": fresh_iso},
                    "sensors": [
                        {
                            "id": 12235671,
                            "parameter": {"name": "pm25", "units": "µg/m³"},
                        },
                        {
                            "id": 12235670,
                            "parameter": {"name": "pm10", "units": "µg/m³"},
                        },
                        {
                            "id": 99999,
                            "parameter": {"name": "temperature", "units": "c"},
                        },
                    ],
                },
                {
                    "id": 8888,
                    "name": "Broken Station Missing Coords",
                    "coordinates": {"latitude": None, "longitude": None},
                    "sensors": [],
                },
            ]
        }

        latest_payload = {
            "results": [
                {
                    "datetime": {"utc": fresh_iso},
                    "value": 86.5,
                    "sensorsId": 12235671,
                    "locationsId": 5631,
                }
                # Notice pm10 (12235670) has no latest reading: must appear in available, not reporting
            ]
        }

        async def fake_get_with_rl(_client, url, **_kwargs):
            if url.endswith("/locations"):
                return _FakeHttpResponse(200, locations_payload)
            if url.endswith("/locations/5631/latest"):
                return _FakeHttpResponse(200, latest_payload)
            return _FakeHttpResponse(404, {})

        fake_settings = replace(settings, openaq_api_key="test-openaq-key")
        with patch.object(openaq_client, "settings", fake_settings), patch.object(
            openaq_client, "_get_with_rate_limit", side_effect=fake_get_with_rl
        ):
            stations, report = await openaq_client.discover_openaq_nearby_stations(
                latitude=23.0258,
                longitude=72.5873,
                radius_km=25.0,
                limit=10,
                include_latest=True,
            )

        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["skipped_missing_coordinates"], 1)
        self.assertEqual(len(stations), 1)
        st = stations[0]
        self.assertEqual(st["station_id"], "openaq_5631")
        self.assertEqual(st["upstream_provider"], "CPCB")
        self.assertEqual(st["available_pollutants"], ["PM2.5", "PM10"])
        self.assertEqual(st["reporting_pollutants"], ["PM2.5"])
        self.assertIn("PM2.5", st["latest_measurements"])
        self.assertEqual(st["latest_measurements"]["PM2.5"]["value"], 86.5)


class CpcbDataGovDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_cpcb_discovers_stations_filters_invalid_values_and_missing_coords(self) -> None:
        fresh_ts = datetime.now(timezone.utc).strftime("%d-%m-%Y %H:%M:%S")
        dg_payload = {
            "records": [
                {
                    "country": "India",
                    "state": "Gujarat",
                    "city": "Ahmedabad",
                    "station": "Maninagar, Ahmedabad - GPCB",
                    "last_update": fresh_ts,
                    "latitude": "23.002657",
                    "longitude": "72.591912",
                    "pollutant_id": "PM2.5",
                    "avg_value": "92.4",
                },
                {
                    "country": "India",
                    "state": "Gujarat",
                    "city": "Ahmedabad",
                    "station": "Maninagar, Ahmedabad - GPCB",
                    "last_update": fresh_ts,
                    "latitude": "23.002657",
                    "longitude": "72.591912",
                    "pollutant_id": "PM10",
                    "avg_value": "NA",
                },
                {
                    "country": "India",
                    "state": "Gujarat",
                    "city": "Ahmedabad",
                    "station": "Station Without Coordinates",
                    "last_update": fresh_ts,
                    "latitude": None,
                    "longitude": "",
                    "pollutant_id": "PM2.5",
                    "avg_value": "55.0",
                },
                {
                    "country": "India",
                    "state": "Gujarat",
                    "city": "Surat",
                    "station": "Far Away Station",
                    "last_update": fresh_ts,
                    "latitude": "21.1702",
                    "longitude": "72.8311",
                    "pollutant_id": "PM2.5",
                    "avg_value": "40.0",
                },
            ]
        }

        fake_client = AsyncMock()
        fake_client.__aenter__.return_value = fake_client
        fake_client.__aexit__.return_value = False
        fake_client.get = AsyncMock(return_value=_FakeHttpResponse(200, dg_payload))

        fake_settings = replace(settings, data_gov_in_api_key="test-dg-key")
        with patch.object(cpcb_client, "settings", fake_settings), patch(
            "app.ingestion.cpcb_client.httpx.AsyncClient", return_value=fake_client
        ):
            stations, report = await cpcb_client.discover_cpcb_nearby_stations(
                latitude=23.0258,
                longitude=72.5873,
                radius_km=25.0,
                state_hint="Gujarat",
                limit=10,
            )

        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["skipped_missing_coordinates"], 1)
        self.assertEqual(len(stations), 1)
        st = stations[0]
        self.assertEqual(st["provider"], "cpcb_datagovin")
        self.assertEqual(st["available_pollutants"], ["PM2.5", "PM10"])
        self.assertEqual(st["reporting_pollutants"], ["PM2.5"])
        self.assertNotIn("PM10", st["latest_measurements"])


class StationRankingAndQualityTests(unittest.TestCase):
    def test_distinguishes_live_stale_metadata_only_and_missing_sensors(self) -> None:
        now = datetime(2026, 12, 23, 7, 0, tzinfo=timezone.utc)
        fresh_ts = (now - timedelta(hours=2)).isoformat()
        stale_ts = (now - timedelta(hours=72)).isoformat()

        stations = [
            {
                "station_id": "far_live",
                "provider_station_id": "1",
                "station_name": "Far Live Station",
                "provider": "openaq",
                "latitude": 23.1,
                "longitude": 72.6,
                "distance_km": 9.5,
                "available_pollutants": ["PM2.5", "PM10", "NO2"],
                "reporting_pollutants": ["PM2.5", "PM10"],
                "latest_measurements": {
                    "PM2.5": {"pollutant": "PM2.5", "value": 80.0, "unit": "µg/m³"},
                    "PM10": {"pollutant": "PM10", "value": 120.0, "unit": "µg/m³"},
                },
                "latest_measurement_at": fresh_ts,
                "measurements_fetched": True,
            },
            {
                "station_id": "near_stale",
                "provider_station_id": "2",
                "station_name": "Near Stale Station",
                "provider": "openaq",
                "latitude": 23.01,
                "longitude": 72.58,
                "distance_km": 1.8,
                "available_pollutants": ["PM2.5"],
                "reporting_pollutants": ["PM2.5"],
                "latest_measurements": {
                    "PM2.5": {"pollutant": "PM2.5", "value": 60.0, "unit": "µg/m³"},
                },
                "latest_measurement_at": stale_ts,
                "measurements_fetched": True,
            },
            {
                "station_id": "meta_only",
                "provider_station_id": "3",
                "station_name": "Metadata Only Station",
                "provider": "openaq",
                "latitude": 23.03,
                "longitude": 72.59,
                "distance_km": 3.2,
                "available_pollutants": ["NO2", "SO2"],
                "reporting_pollutants": [],
                "latest_measurements": {},
                "latest_measurement_at": None,
                "metadata_last_seen_at": fresh_ts,  # Must NOT trick status into live!
                "measurements_fetched": True,
            },
            {
                "station_id": "no_sensors",
                "provider_station_id": "4",
                "station_name": "No Sensors Station",
                "provider": "openaq",
                "latitude": 23.04,
                "longitude": 72.59,
                "distance_km": 4.4,
                "available_pollutants": [],
                "reporting_pollutants": [],
                "latest_measurements": {},
                "latest_measurement_at": None,
                "measurements_fetched": True,
            },
        ]

        ranked = rank_nearby_stations(stations, limit=10, stale_threshold_hours=24.0, now_utc=now)
        # Sorted strictly by distance ascending
        self.assertEqual([s["station_id"] for s in ranked], ["near_stale", "meta_only", "no_sensors", "far_live"])

        by_id = {s["station_id"]: s for s in ranked}
        self.assertEqual(by_id["near_stale"]["data_availability_status"], "stale_measurements")
        self.assertFalse(by_id["near_stale"]["is_reporting_usable_data"])

        self.assertEqual(by_id["meta_only"]["data_availability_status"], "metadata_only")
        self.assertFalse(by_id["meta_only"]["is_reporting_usable_data"])

        self.assertEqual(by_id["no_sensors"]["data_availability_status"], "missing_measurements")
        self.assertFalse(by_id["no_sensors"]["is_reporting_usable_data"])

        self.assertEqual(by_id["far_live"]["data_availability_status"], "live_reporting")
        self.assertTrue(by_id["far_live"]["is_reporting_usable_data"])
        self.assertGreater(by_id["far_live"]["coverage_ratio"], 0.0)


class NearbyStationsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_one_provider_fails_while_other_succeeds(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        oa_station = [
            {
                "station_id": "openaq_5631",
                "provider_station_id": "5631",
                "station_name": "Maninagar, Ahmedabad - GPCB",
                "provider": "openaq",
                "upstream_provider": "CPCB",
                "owner": "Gujarat Pollution Control Board",
                "source_type": "government_monitoring_station",
                "latitude": 23.002657,
                "longitude": 72.591912,
                "distance_km": 2.61,
                "city": "Ahmedabad",
                "state": "Gujarat",
                "locality": "Maninagar",
                "is_monitor": True,
                "is_mobile": False,
                "available_pollutants": ["PM2.5", "PM10"],
                "sensors_count": 2,
                "reporting_pollutants": ["PM2.5"],
                "latest_measurements": {
                    "PM2.5": {
                        "pollutant": "PM2.5",
                        "value": 85.0,
                        "unit": "µg/m³",
                        "observed_at": now_iso,
                        "sensor_id": "12235671",
                    }
                },
                "latest_measurement_at": now_iso,
                "metadata_last_seen_at": now_iso,
                "measurements_fetched": True,
            }
        ]
        oa_report = {
            "provider": "openaq",
            "status": "ok",
            "stations_found": 1,
            "stations_within_radius": 1,
            "skipped_missing_coordinates": 0,
            "message": "Discovered 1 OpenAQ station.",
        }
        cpcb_err = (
            [],
            {
                "provider": "cpcb_datagovin",
                "status": "error",
                "stations_found": 0,
                "stations_within_radius": 0,
                "skipped_missing_coordinates": 0,
                "message": "data.gov.in CPCB API request timed out.",
            },
        )

        with patch.object(
            station_discovery_service, "_resolve_state_hint", new=AsyncMock(return_value="Gujarat")
        ), patch.object(
            station_discovery_service,
            "discover_openaq_nearby_stations",
            new=AsyncMock(return_value=(oa_station, oa_report)),
        ), patch.object(
            station_discovery_service,
            "discover_cpcb_nearby_stations",
            new=AsyncMock(return_value=cpcb_err),
        ):
            resp = self.client.get(
                "/api/v1/location/nearby-stations",
                params={"latitude": 23.0258, "longitude": 72.5873, "radius_km": 25.0, "limit": 10},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["total_stations"], 1)
        self.assertEqual(body["usable_stations_count"], 1)
        self.assertEqual(body["stations"][0]["station_id"], "openaq_5631")
        providers = {p["provider"]: p["status"] for p in body["providers"]}
        self.assertEqual(providers["openaq"], "ok")
        self.assertEqual(providers["cpcb_datagovin"], "error")
        self.assertIn("data_quality_notice", body)

    def test_empty_station_results_returns_structured_200(self) -> None:
        empty_oa = {
            "provider": "openaq",
            "status": "empty",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": "No OpenAQ stations found.",
        }
        empty_cpcb = {
            "provider": "cpcb_datagovin",
            "status": "empty",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": "No CPCB stations found.",
        }

        with patch.object(
            station_discovery_service, "_resolve_state_hint", new=AsyncMock(return_value=None)
        ), patch.object(
            station_discovery_service,
            "discover_openaq_nearby_stations",
            new=AsyncMock(return_value=([], empty_oa)),
        ), patch.object(
            station_discovery_service,
            "discover_cpcb_nearby_stations",
            new=AsyncMock(return_value=([], empty_cpcb)),
        ):
            resp = self.client.get(
                "/api/v1/location/nearby-stations",
                params={"latitude": 23.0258, "longitude": 72.5873, "radius_km": 5.0},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total_stations"], 0)
        self.assertEqual(body["usable_stations_count"], 0)
        self.assertEqual(body["stations"], [])

    def test_invalid_coordinates_and_radius_return_422(self) -> None:
        r_lat = self.client.get(
            "/api/v1/location/nearby-stations",
            params={"latitude": 95.0, "longitude": 72.5},
        )
        r_lon = self.client.get(
            "/api/v1/location/nearby-stations",
            params={"latitude": 23.0, "longitude": 200.0},
        )
        r_rad_zero = self.client.get(
            "/api/v1/location/nearby-stations",
            params={"latitude": 23.0, "longitude": 72.5, "radius_km": 0},
        )
        r_rad_huge = self.client.get(
            "/api/v1/location/nearby-stations",
            params={"latitude": 23.0, "longitude": 72.5, "radius_km": 500},
        )
        self.assertEqual(r_lat.status_code, 422)
        self.assertEqual(r_lon.status_code, 422)
        self.assertEqual(r_rad_zero.status_code, 422)
        self.assertEqual(r_rad_huge.status_code, 422)

    def test_phase1_and_existing_routes_intact(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/api/v1/location/nearby-stations", paths)
        self.assertIn("/api/v1/location/search", paths)
        self.assertIn("/api/v1/location/reverse", paths)
        self.assertIn("/api/v1/air-quality/current", paths)
        self.assertIn("/api/v1/forecast/", paths)
        self.assertIn("/api/v1/anomalies/detect", paths)


if __name__ == "__main__":
    unittest.main()
