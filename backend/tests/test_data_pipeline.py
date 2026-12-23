from __future__ import annotations

import math
import unittest

import numpy as np

from app.ingestion.weather_client import WeatherObservationSet
from app.ml.features import (
    AnomalyFeatureTransformer,
    FeatureConfig,
    extract_feature_matrix,
)
from app.processing.cleaning import (
    align_weather_to_pollution_records,
    clean_pollution_records,
)
from app.processing.validation import normalize_timestamp


class DataPipelineCleaningTests(unittest.TestCase):
    def test_timestamp_normalization_formats(self) -> None:
        self.assertEqual(
            normalize_timestamp("2026-12-01T10:00", "Asia/Kolkata"),
            "2026-12-01T10:00:00+05:30",
        )
        self.assertEqual(
            normalize_timestamp("01-12-2026 10:00", "Asia/Kolkata"),
            "2026-12-01T10:00:00+05:30",
        )
        self.assertEqual(
            normalize_timestamp("2026-12-01T04:30:00Z", "Asia/Kolkata"),
            "2026-12-01T10:00:00+05:30",
        )
        self.assertIsNone(normalize_timestamp("not-a-date", "Asia/Kolkata"))

    def test_cleaning_preserves_units_and_rejects_invalid_weather(self) -> None:
        raw = [
            {
                "timestamp": "2026-12-01T10:00",
                "station_id": "st_1",
                "PM2.5": 68.5,
                "PM2.5_unit": "µg/m³",
                "PM10": -12.0,  # invalid negative -> nulled
                "PM10_unit": "µg/m³",
                "NO2": None,
                "NO2_unit": "µg/m³",
                "temperature_2m": 27.5,
                "relative_humidity_2m": 135.0,  # invalid > 100% -> nulled
                "wind_direction_10m": 410.0,  # invalid > 360° -> nulled
                "surface_pressure": 500.0,  # invalid < 800 hPa -> nulled
                "source": "cpcb_csv",
                "collected_at": "2026-12-01T11:00:00Z",
            },
            {
                "timestamp": "2026-12-01T04:30:00Z",
                "station_id": "st_1",
                "PM2.5": 68.5,
                "PM2.5_unit": "µg/m³",
                "PM10": 140.0,
                "PM10_unit": "µg/m³",
                "NO2": 42.0,
                "NO2_unit": "µg/m³",
                "temperature_2m": 27.5,
                "relative_humidity_2m": 48.0,
                "wind_speed_10m": 8.2,
                "wind_direction_10m": 290.0,
                "surface_pressure": 1008.0,
                "precipitation": 0.0,
                "source": "cpcb_csv",
                "collected_at": "2026-12-01T11:05:00Z",
            },
            {
                "timestamp": "bad-ts",
                "station_id": "st_1",
                "PM2.5": 50.0,
                "source": "cpcb_csv",
            },
            {
                "timestamp": "2026-12-01T12:00",
                "station_id": "st_1",
                "PM2.5": None,
                "PM10": None,
                "source": "cpcb_csv",
            },
        ]

        cleaned, report = clean_pollution_records(raw, tz_name="Asia/Kolkata")
        self.assertEqual(report["raw_records_count"], 4)
        self.assertEqual(report["cleaned_records_count"], 1)
        self.assertEqual(report["invalid_timestamps_dropped"], 1)
        self.assertEqual(report["all_pollutants_missing_dropped"], 1)
        self.assertEqual(report["duplicates_removed"], 1)
        self.assertEqual(report["invalid_readings_nulled"], {"PM10": 1})
        self.assertEqual(
            report["invalid_weather_nulled"],
            {"relative_humidity_2m": 1, "wind_direction_10m": 1, "surface_pressure": 1},
        )
        self.assertEqual(cleaned[0]["PM10"], 140.0)
        self.assertIsNone(cleaned[0]["O3"])  # not fabricated

    def test_causal_weather_alignment_sampling_freq_and_distance_guard(self) -> None:
        # Hourly weather at 10:00 and 11:00 IST near Ahmedabad (23.0225, 72.5714)
        ts_10 = normalize_timestamp("2026-12-01T10:00:00+05:30", "Asia/Kolkata")
        ts_11 = normalize_timestamp("2026-12-01T11:00:00+05:30", "Asia/Kolkata")
        assert ts_10 and ts_11

        from datetime import datetime, timezone

        ep_10 = datetime.fromisoformat(ts_10).astimezone(timezone.utc).timestamp()
        ep_11 = datetime.fromisoformat(ts_11).astimezone(timezone.utc).timestamp()

        wset = WeatherObservationSet(
            latitude=23.0225,
            longitude=72.5714,
            timezone="Asia/Kolkata",
            source="open_meteo_weather_archive",
            units={"temperature_2m": "°C", "wind_speed_10m": "km/h"},
            observations=[
                (
                    ep_10,
                    ts_10,
                    {
                        "temperature_2m": 25.0,
                        "wind_speed_10m": 6.5,
                        "weather_timestamp": ts_10,
                        "weather_source": "open_meteo_weather_archive",
                    },
                ),
                (
                    ep_11,
                    ts_11,
                    {
                        "temperature_2m": 28.0,
                        "wind_speed_10m": 9.0,
                        "weather_timestamp": ts_11,
                        "weather_source": "open_meteo_weather_archive",
                    },
                ),
            ],
        )

        pollution_records = [
            # 15-minute reading at 10:15 -> must match 10:00 (NEVER future 11:00!)
            {
                "timestamp": "2026-12-01T10:15:00+05:30",
                "station_id": "ahm_maninagar",
                "latitude": 23.0026,
                "longitude": 72.5919,
                "PM2.5": 60.0,
            },
            # Reading at 09:30 -> before any weather observation -> must NOT match future 10:00!
            {
                "timestamp": "2026-12-01T09:30:00+05:30",
                "station_id": "ahm_maninagar",
                "latitude": 23.0026,
                "longitude": 72.5919,
                "PM2.5": 55.0,
            },
            # Distant station (> 25 km away, e.g., Delhi) -> must be rejected!
            {
                "timestamp": "2026-12-01T10:15:00+05:30",
                "station_id": "delhi_station",
                "latitude": 28.6139,
                "longitude": 77.2090,
                "PM2.5": 180.0,
            },
        ]

        aligned, stats = align_weather_to_pollution_records(
            pollution_records,
            weather_sets=[wset],
            tz_name="Asia/Kolkata",
            max_distance_km=25.0,
            max_lag_minutes=60,
        )

        self.assertEqual(stats["weather_matched_count"], 1)
        self.assertEqual(stats["weather_unmatched_future_or_gap"], 1)
        self.assertEqual(stats["weather_rejected_distance_count"], 1)

        self.assertEqual(aligned[0]["temperature_2m"], 25.0)
        self.assertEqual(aligned[0]["weather_timestamp"], ts_10)
        self.assertIsNone(aligned[1].get("temperature_2m"))
        self.assertIsNone(aligned[2].get("temperature_2m"))

    def test_causal_features_no_future_leakage_and_missing_weather_parity(self) -> None:
        cfg = FeatureConfig()
        base_records = [
            {
                "timestamp": f"2026-12-01T{h:02d}:00:00+05:30",
                "station_id": "ahm_1",
                "PM2.5": 30.0 + h,
                "PM10": 60.0 + h,
                "NO2": 20.0,
                "O3": 45.0,
                "CO": 350.0,
                "CO_unit": "µg/m³",
                "SO2": 10.0,
                "temperature_2m": 25.0,
                "relative_humidity_2m": 50.0,
                "wind_speed_10m": 7.0,
                "wind_direction_10m": 180.0,
                "surface_pressure": 1010.0,
                "precipitation": 0.0,
            }
            for h in range(8)
        ]

        modified_future = [dict(r) for r in base_records]
        modified_future[7]["PM2.5"] = 450.0
        modified_future[7]["temperature_2m"] = 45.0

        X1, _ = extract_feature_matrix(base_records, config=cfg)
        X2, _ = extract_feature_matrix(modified_future, config=cfg)

        # Past rows 0..6 must be bit-for-bit identical when row 7 changes
        np.testing.assert_allclose(X1[:7], X2[:7], equal_nan=True)

        # Missing weather at inference transforms cleanly via training-fit transformer
        transformer = AnomalyFeatureTransformer(cfg.feature_columns)
        transformer.fit(X1)

        missing_weather_row = dict(base_records[5])
        missing_weather_row["temperature_2m"] = None
        missing_weather_row["wind_speed_10m"] = None
        missing_weather_row["wind_direction_10m"] = None

        X_missing, parsed_missing = extract_feature_matrix([missing_weather_row], config=cfg)
        self.assertTrue(math.isnan(parsed_missing[0]["temperature_c"]))
        self.assertTrue(math.isnan(parsed_missing[0]["wind_dir_sin"]))

        X_scaled = transformer.transform(X_missing)
        self.assertEqual(X_scaled.shape, (1, len(cfg.feature_columns)))
        self.assertTrue(np.all(np.isfinite(X_scaled)))


if __name__ == "__main__":
    unittest.main()
