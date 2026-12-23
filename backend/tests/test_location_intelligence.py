import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.engines.location_intelligence import (
    parse_location_query,
    rank_location_candidates,
)
from app.main import app
from app.services import geocoding_service


class LocationIntelligenceEngineTests(unittest.TestCase):
    def test_parse_locality_and_parent_city(self) -> None:
        parsed = parse_location_query("Maninagar, Ahmedabad")
        self.assertEqual(parsed.primary_term.lower(), "maninagar")
        self.assertEqual([p.lower() for p in parsed.parent_terms], ["ahmedabad"])
        self.assertEqual(parsed.raw_query, "Maninagar, Ahmedabad")
        self.assertIn("Maninagar, Ahmedabad", parsed.lookup_queries)
        self.assertIn("Maninagar", parsed.lookup_queries)

    def test_parse_short_query_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            parse_location_query(" ")
        with self.assertRaises(ValueError):
            parse_location_query("a")

    def test_rank_prefers_maninagar_ahmedabad_over_tamil_nadu(self) -> None:
        parsed = parse_location_query("Maninagar, Ahmedabad")
        candidates = [
            {
                "name": "Maninagaram",
                "city": "Madurai",
                "district": "Madurai",
                "state": "Tamil Nadu",
                "country": "India",
                "country_code": "IN",
                "latitude": 11.96028,
                "longitude": 79.35846,
                "location_type": "village",
                "importance": 0.4,
                "provider": "open_meteo",
                "display_name": "Maninagaram, Tamil Nadu, India",
            },
            {
                "name": "Ahmedabad",
                "city": "Ahmedabad",
                "district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "IN",
                "latitude": 23.0216,
                "longitude": 72.5797,
                "location_type": "city",
                "importance": 0.75,
                "provider": "nominatim",
                "display_name": "Ahmedabad, Gujarat, India",
            },
            {
                "name": "Maninagar",
                "city": "Ahmedabad",
                "district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "IN",
                "latitude": 22.9962,
                "longitude": 72.6031,
                "location_type": "suburb",
                "importance": 0.55,
                "provider": "nominatim",
                "display_name": "Maninagar, Ahmedabad, Gujarat, India",
            },
        ]

        ranked = rank_location_candidates(candidates, parsed, preferred_country_code="IN", limit=5)
        self.assertGreaterEqual(len(ranked), 2)
        self.assertEqual(ranked[0]["name"], "Maninagar")
        self.assertEqual(ranked[0]["city"], "Ahmedabad")
        self.assertEqual(ranked[0]["state"], "Gujarat")


class GeocodingServiceAndEndpointTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        cache_file = Path(self._tmpdir.name) / "geocoding_cache.json"
        self.isolated_cache = geocoding_service._GeocodingCache(cache_file, ttl_seconds=3600)
        self.cache_patcher = patch.object(geocoding_service, "_geo_cache", self.isolated_cache)
        self.cache_patcher.start()

    def tearDown(self) -> None:
        self.cache_patcher.stop()
        self._tmpdir.cleanup()

    async def test_search_locations_uses_cache_on_second_call(self) -> None:
        sample_candidates = [
            {
                "name": "Maninagar",
                "city": "Ahmedabad",
                "district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "IN",
                "latitude": 22.9962,
                "longitude": 72.6031,
                "location_type": "suburb",
                "importance": 0.55,
                "provider": "nominatim",
                "display_name": "Maninagar, Ahmedabad, Gujarat, India",
            }
        ]
        with patch.object(
            geocoding_service,
            "_query_nominatim",
            new=AsyncMock(return_value=sample_candidates),
        ) as mock_nom, patch.object(
            geocoding_service,
            "_query_openmeteo_geocoding",
            new=AsyncMock(return_value=[]),
        ):
            first = await geocoding_service.search_locations("Maninagar, Ahmedabad", limit=5)
            self.assertFalse(first["cached"])
            self.assertEqual(first["results"][0]["name"], "Maninagar")
            first_call_count = mock_nom.await_count
            self.assertGreaterEqual(first_call_count, 1)

            second = await geocoding_service.search_locations("Maninagar, Ahmedabad", limit=5)
            self.assertTrue(second["cached"])
            self.assertEqual(second["results"][0]["name"], "Maninagar")
            self.assertEqual(mock_nom.await_count, first_call_count)

    async def test_search_locations_falls_back_to_open_meteo_when_nominatim_fails(self) -> None:
        openmeteo_candidates = [
            {
                "name": "Ahmedabad",
                "city": "Ahmedabad",
                "district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "IN",
                "latitude": 23.02579,
                "longitude": 72.58727,
                "location_type": "city",
                "importance": 0.7,
                "provider": "open_meteo",
                "display_name": "Ahmedabad, Gujarat, India",
            }
        ]
        with patch.object(
            geocoding_service,
            "_query_nominatim",
            new=AsyncMock(side_effect=RuntimeError("Nominatim timeout")),
        ), patch.object(
            geocoding_service,
            "_query_openmeteo_geocoding",
            new=AsyncMock(return_value=openmeteo_candidates),
        ) as mock_om:
            res = await geocoding_service.search_locations("Ahmedabad", limit=5)
            self.assertGreaterEqual(mock_om.await_count, 1)
            self.assertEqual(res["results"][0]["provider"], "open_meteo")
            self.assertEqual(res["results"][0]["name"], "Ahmedabad")

    async def test_reverse_geocode_and_cache(self) -> None:
        nominatim_reverse_payload = {
            "place_id": 12345,
            "lat": "23.0026",
            "lon": "72.5919",
            "display_name": "Maninagar, Ahmedabad, Gujarat, 380008, India",
            "addresstype": "suburb",
            "address": {
                "suburb": "Maninagar",
                "city": "Ahmedabad",
                "state_district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "in",
            },
        }

        class _FakeResp:
            status_code = 200

            def raise_for_status(self) -> None:
                return None

            def json(self):
                return nominatim_reverse_payload

        fake_client = AsyncMock()
        fake_client.__aenter__.return_value = fake_client
        fake_client.__aexit__.return_value = False
        fake_client.get = AsyncMock(return_value=_FakeResp())

        with patch("app.services.geocoding_service.httpx.AsyncClient", return_value=fake_client), patch.object(
            geocoding_service, "_respect_nominatim_rate_limit", new=AsyncMock()
        ):
            first = await geocoding_service.reverse_geocode(23.0026, 72.5919)
            self.assertFalse(first["cached"])
            self.assertEqual(first["location"]["name"], "Maninagar")
            self.assertEqual(first["location"]["city"], "Ahmedabad")
            self.assertEqual(fake_client.get.await_count, 1)

            second = await geocoding_service.reverse_geocode(23.0026, 72.5919)
            self.assertTrue(second["cached"])
            self.assertEqual(second["location"]["name"], "Maninagar")
            self.assertEqual(fake_client.get.await_count, 1)


class LocationApiEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self._tmpdir = tempfile.TemporaryDirectory()
        cache_file = Path(self._tmpdir.name) / "geocoding_cache.json"
        self.isolated_cache = geocoding_service._GeocodingCache(cache_file, ttl_seconds=3600)
        self.cache_patcher = patch.object(geocoding_service, "_geo_cache", self.isolated_cache)
        self.cache_patcher.start()

    def tearDown(self) -> None:
        self.cache_patcher.stop()
        self._tmpdir.cleanup()

    def test_search_endpoint_success_404_and_422(self) -> None:
        sample = [
            {
                "name": "Chandkheda",
                "city": "Ahmedabad",
                "district": "Ahmedabad",
                "state": "Gujarat",
                "country": "India",
                "country_code": "IN",
                "latitude": 23.1116,
                "longitude": 72.5835,
                "location_type": "suburb",
                "importance": 0.52,
                "provider": "nominatim",
                "display_name": "Chandkheda, Ahmedabad, Gujarat, India",
            }
        ]
        with patch.object(
            geocoding_service, "_query_nominatim", new=AsyncMock(return_value=sample)
        ), patch.object(
            geocoding_service, "_query_openmeteo_geocoding", new=AsyncMock(return_value=[])
        ):
            resp = self.client.get("/api/v1/location/search", params={"q": "Chandkheda, Ahmedabad"})
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertTrue(body["success"])
            self.assertGreaterEqual(body["count"], 1)
            self.assertEqual(body["results"][0]["name"], "Chandkheda")

        with patch.object(
            geocoding_service, "_query_nominatim", new=AsyncMock(return_value=[])
        ), patch.object(
            geocoding_service, "_query_openmeteo_geocoding", new=AsyncMock(return_value=[])
        ):
            not_found = self.client.get("/api/v1/location/search", params={"q": "NonExistentPlaceXYZ"})
            self.assertEqual(not_found.status_code, 404)

        bad_query = self.client.get("/api/v1/location/search", params={"q": "a"})
        self.assertEqual(bad_query.status_code, 422)

    def test_reverse_endpoint_validation(self) -> None:
        bad_lat = self.client.get(
            "/api/v1/location/reverse", params={"latitude": 120.0, "longitude": 72.5}
        )
        self.assertEqual(bad_lat.status_code, 422)

    def test_existing_routes_still_registered(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/health", paths)
        self.assertIn("/api/v1/air-quality/current", paths)
        self.assertIn("/api/v1/air-quality/anomaly-detection", paths)
        self.assertIn("/api/v1/forecast/", paths)
        self.assertIn("/api/v1/anomalies/detect", paths)
        self.assertIn("/api/v1/location/search", paths)
        self.assertIn("/api/v1/location/reverse", paths)


if __name__ == "__main__":
    unittest.main()
