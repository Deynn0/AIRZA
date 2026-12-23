from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from app.ml.data.schemas import POLLUTANT_FIELDS

TIMESTAMP_FORMATS: tuple[str, ...] = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M%z",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
)

# Conservative upper physical caps by pollutant (preserving original units)
PHYSICAL_MAX_UG_M3: dict[str, float] = {
    "PM2.5": 2000.0,
    "PM10": 3500.0,
    "NO2": 2000.0,
    "SO2": 3000.0,
    "O3": 1500.0,
    "CO": 100000.0,  # µg/m³ (if unit is mg/m³ or ppm, cap below handles it)
}

# Physical bounds for meteorological variables
WEATHER_BOUNDS: dict[str, tuple[float, float]] = {
    "temperature_2m": (-30.0, 60.0),
    "relative_humidity_2m": (0.0, 100.0),
    "wind_speed_10m": (0.0, 250.0),
    "wind_direction_10m": (0.0, 360.0),
    "surface_pressure": (800.0, 1100.0),
    "precipitation": (0.0, 500.0),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 coordinates."""
    r_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def normalize_timestamp(raw_ts: Any, tz_name: str = "Asia/Kolkata") -> Optional[str]:
    """
    Parse heterogeneous timestamp formats into a canonical timezone-aware ISO-8601 string.
    Returns None if timestamp cannot be parsed.
    """
    if raw_ts is None:
        return None
    text = str(raw_ts).strip()
    if not text:
        return None

    target_tz = ZoneInfo(tz_name)

    iso_candidate = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=target_tz)
        else:
            dt = dt.astimezone(target_tz)
        return dt.isoformat()
    except ValueError:
        pass

    for fmt in TIMESTAMP_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=target_tz)
            else:
                dt = dt.astimezone(target_tz)
            return dt.isoformat()
        except ValueError:
            continue

    return None


def validate_pollutant_value(
    pollutant: str,
    raw_value: Any,
    unit: str = "",
) -> tuple[Optional[float], bool]:
    """
    Validate a single pollutant measurement without fabricating missing values.

    Returns:
      (clean_value_or_None, was_invalid)
    """
    if raw_value is None or raw_value == "":
        return None, False

    try:
        val = float(raw_value)
    except (ValueError, TypeError):
        return None, True

    if not math.isfinite(val) or val < 0.0:
        return None, True

    norm_unit = (unit or "").strip().lower()
    if pollutant == "CO" and norm_unit in {"mg/m3", "mg/m³", "ppm"}:
        max_cap = 150.0
    else:
        max_cap = PHYSICAL_MAX_UG_M3.get(pollutant, 5000.0)

    if val > max_cap:
        return None, True

    return round(val, 4), False


def validate_weather_value(
    field: str,
    raw_value: Any,
    unit: str = "",
) -> tuple[Optional[float], bool]:
    """
    Validate a weather reading against physical bounds without fabricating missing values.
    """
    if raw_value is None or raw_value == "":
        return None, False

    try:
        val = float(raw_value)
    except (ValueError, TypeError):
        return None, True

    if not math.isfinite(val):
        return None, True

    low, high = WEATHER_BOUNDS.get(field, (-1e6, 1e6))
    if field == "wind_speed_10m" and (unit or "").strip().lower() in {"m/s", "mps"}:
        high = 70.0

    if val < low or val > high:
        return None, True

    return round(val, 4), False


def has_any_pollutant(record: dict[str, Any]) -> bool:
    return any(record.get(col) is not None for col in POLLUTANT_FIELDS)
