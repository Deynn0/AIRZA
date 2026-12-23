from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional

POLLUTANT_FIELDS: tuple[str, ...] = ("PM2.5", "PM10", "NO2", "SO2", "CO", "O3")

WEATHER_FIELDS: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "surface_pressure",
    "precipitation",
)

WEATHER_DEFAULT_UNITS: dict[str, str] = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "km/h",
    "wind_direction_10m": "°",
    "surface_pressure": "hPa",
    "precipitation": "mm",
}

CANONICAL_COLUMNS: list[str] = [
    "timestamp",
    "timezone",
    "station_id",
    "station_name",
    "city",
    "state",
    "latitude",
    "longitude",
    "PM2.5",
    "PM2.5_unit",
    "PM10",
    "PM10_unit",
    "NO2",
    "NO2_unit",
    "SO2",
    "SO2_unit",
    "CO",
    "CO_unit",
    "O3",
    "O3_unit",
    "temperature_2m",
    "temperature_2m_unit",
    "relative_humidity_2m",
    "relative_humidity_2m_unit",
    "wind_speed_10m",
    "wind_speed_10m_unit",
    "wind_direction_10m",
    "wind_direction_10m_unit",
    "surface_pressure",
    "surface_pressure_unit",
    "precipitation",
    "precipitation_unit",
    "weather_timestamp",
    "weather_latitude",
    "weather_longitude",
    "weather_distance_km",
    "weather_source",
    "source",
    "source_type",
    "source_attribution",
    "source_license",
    "collected_at",
]

EVALUATION_LABELS: tuple[str, ...] = (
    "normal",
    "verified_pollution_event",
    "verified_sensor_malfunction",
    "unknown",
)

EVALUATION_COLUMNS: list[str] = CANONICAL_COLUMNS + [
    "label",
    "verification_evidence",
    "verified_by",
    "verified_at",
]


@dataclass
class IngestionSourceReport:
    source: str
    status: str  # "ok" | "skipped" | "unavailable" | "error"
    records_collected: int = 0
    stations_count: int = 0
    raw_file: Optional[str] = None
    message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
