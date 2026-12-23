from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.ml.data.city_config import CityConfig
from app.ml.data.schemas import IngestionSourceReport, WEATHER_DEFAULT_UNITS, WEATHER_FIELDS
from app.processing.validation import normalize_timestamp

logger = get_logger(__name__)


async def _get_weather_with_backoff(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    max_retries: int = 3,
) -> httpx.Response:
    for attempt in range(max_retries):
        try:
            resp = await client.get(url, params=params)
            if resp.status_code in {429, 502, 503, 504} and attempt + 1 < max_retries:
                await asyncio.sleep(min(1.0 * (2 ** attempt), 8.0))
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError):
            if attempt + 1 < max_retries:
                await asyncio.sleep(min(1.0 * (2 ** attempt), 8.0))
                continue
            raise
    raise RuntimeError("Weather request exhausted retries.")

HOURLY_WEATHER_VARS = (
    "temperature_2m,"
    "relative_humidity_2m,"
    "wind_speed_10m,"
    "wind_direction_10m,"
    "surface_pressure,"
    "precipitation"
)


@dataclass
class WeatherObservationSet:
    latitude: float
    longitude: float
    timezone: str
    source: str
    units: dict[str, str]
    # Sorted list of (utc_epoch_seconds, iso_timestamp_in_tz, weather_dict)
    observations: list[tuple[float, str, dict[str, Any]]]


def _parse_hourly_weather_payload(
    data: dict[str, Any],
    fallback_lat: float,
    fallback_lon: float,
    tz_name: str,
    source_name: str,
) -> list[tuple[float, str, dict[str, Any]]]:
    hourly = data.get("hourly") or {}
    units = data.get("hourly_units") or {}
    times = hourly.get("time") or []
    if not times:
        return []

    series_map = {col: (hourly.get(col) or []) for col in WEATHER_FIELDS}
    rows: list[tuple[float, str, dict[str, Any]]] = []

    for idx, raw_ts in enumerate(times):
        norm_ts = normalize_timestamp(raw_ts, tz_name=tz_name)
        if norm_ts is None:
            continue
        dt_utc = datetime.fromisoformat(norm_ts).astimezone(timezone.utc)
        obs: dict[str, Any] = {
            "weather_timestamp": norm_ts,
            "weather_latitude": data.get("latitude", fallback_lat),
            "weather_longitude": data.get("longitude", fallback_lon),
            "weather_source": source_name,
        }
        for col in WEATHER_FIELDS:
            series = series_map[col]
            obs[col] = series[idx] if idx < len(series) else None
            obs[f"{col}_unit"] = units.get(col, WEATHER_DEFAULT_UNITS[col])
        rows.append((dt_utc.timestamp(), norm_ts, obs))

    rows.sort(key=lambda item: item[0])
    return rows


async def fetch_openmeteo_weather_for_coords(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    tz_name: str = "Asia/Kolkata",
) -> tuple[Optional[WeatherObservationSet], IngestionSourceReport]:
    """
    Fetch historical hourly weather from Open-Meteo Archive API and, when
    end_date reaches the recent 3 days, supplement with Open-Meteo Forecast
    recent history (past_days) without leaking future forecast hours past end_date.
    """
    start_dt = date.fromisoformat(start_date)
    end_dt = date.fromisoformat(end_date)
    today_utc = datetime.now(timezone.utc).date()

    merged_by_epoch: dict[float, tuple[float, str, dict[str, Any]]] = {}
    observed_units: dict[str, str] = dict(WEATHER_DEFAULT_UNITS)
    resolved_lat = latitude
    resolved_lon = longitude

    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        # 1. Archive covers historical dates up to ~2 days ago cleanly
        archive_end = min(end_dt, today_utc - timedelta(days=2))
        if start_dt <= archive_end:
            try:
                resp = await _get_weather_with_backoff(
                    client,
                    settings.openmeteo_weather_archive_url,
                    params={
                        "latitude": latitude,
                        "longitude": longitude,
                        "start_date": start_dt.isoformat(),
                        "end_date": archive_end.isoformat(),
                        "hourly": HOURLY_WEATHER_VARS,
                        "timezone": tz_name,
                    },
                )
                payload = resp.json()
                resolved_lat = float(payload.get("latitude", latitude))
                resolved_lon = float(payload.get("longitude", longitude))
                observed_units.update(payload.get("hourly_units") or {})
                for item in _parse_hourly_weather_payload(
                    payload,
                    resolved_lat,
                    resolved_lon,
                    tz_name,
                    "open_meteo_weather_archive",
                ):
                    merged_by_epoch[item[0]] = item
            except Exception as exc:
                if end_dt <= archive_end:
                    return None, IngestionSourceReport(
                        source="open_meteo_weather_archive",
                        status="error",
                        message=f"Open-Meteo Weather Archive failed: {exc}",
                    )

        # 2. Supplement recent days (last 3 days) via forecast endpoint's past_days
        if end_dt >= today_utc - timedelta(days=3):
            try:
                resp = await _get_weather_with_backoff(
                    client,
                    settings.openmeteo_weather_forecast_url,
                    params={
                        "latitude": latitude,
                        "longitude": longitude,
                        "hourly": HOURLY_WEATHER_VARS,
                        "past_days": 4,
                        "forecast_days": 1,
                        "timezone": tz_name,
                    },
                )
                payload = resp.json()
                resolved_lat = float(payload.get("latitude", resolved_lat))
                resolved_lon = float(payload.get("longitude", resolved_lon))
                observed_units.update(payload.get("hourly_units") or {})
                cutoff_utc = datetime.now(timezone.utc).timestamp()
                for item in _parse_hourly_weather_payload(
                    payload,
                    resolved_lat,
                    resolved_lon,
                    tz_name,
                    "open_meteo_weather_recent",
                ):
                    # Only include past/current observations, never future forecasts
                    if item[0] <= cutoff_utc:
                        merged_by_epoch.setdefault(item[0], item)
            except Exception as exc:
                if not merged_by_epoch:
                    return None, IngestionSourceReport(
                        source="open_meteo_weather_recent",
                        status="error",
                        message=f"Open-Meteo recent weather fetch failed: {exc}",
                    )

    if not merged_by_epoch:
        return None, IngestionSourceReport(
            source="open_meteo_weather",
            status="unavailable",
            message=f"No weather observations returned for ({latitude}, {longitude}) in {start_date}..{end_date}.",
        )

    observations = [merged_by_epoch[k] for k in sorted(merged_by_epoch.keys())]
    obs_set = WeatherObservationSet(
        latitude=resolved_lat,
        longitude=resolved_lon,
        timezone=tz_name,
        source="open_meteo_weather",
        units=observed_units,
        observations=observations,
    )
    return obs_set, IngestionSourceReport(
        source="open_meteo_weather",
        status="ok",
        records_collected=len(observations),
        stations_count=1,
        message=f"Collected {len(observations)} hourly weather observations near ({resolved_lat:.4f}, {resolved_lon:.4f}).",
    )


async def fetch_openmeteo_weather_history(
    city_cfg: CityConfig,
    start_date: str,
    end_date: str,
) -> tuple[Optional[WeatherObservationSet], IngestionSourceReport]:
    """Convenience wrapper for city-level historical weather observations."""
    return await fetch_openmeteo_weather_for_coords(
        latitude=city_cfg.latitude,
        longitude=city_cfg.longitude,
        start_date=start_date,
        end_date=end_date,
        tz_name=city_cfg.timezone,
    )


async def fetch_live_weather_for_location(
    latitude: float,
    longitude: float,
    past_days: int = 2,
    forecast_days: int = 1,
    tz_name: str = "Asia/Kolkata",
) -> dict[str, Any]:
    """
    Fetch current + hourly weather from Open-Meteo for live anomaly detection.
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": HOURLY_WEATHER_VARS,
        "hourly": HOURLY_WEATHER_VARS,
        "past_days": past_days,
        "forecast_days": forecast_days,
        "timezone": tz_name,
    }
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        resp = await client.get(settings.openmeteo_weather_forecast_url, params=params)
        resp.raise_for_status()
        data = resp.json()

    current_raw = data.get("current") or {}
    units = data.get("hourly_units") or data.get("current_units") or {}
    hourly_obs = _parse_hourly_weather_payload(
        data,
        float(data.get("latitude", latitude)),
        float(data.get("longitude", longitude)),
        tz_name,
        "open_meteo_weather_live",
    )
    current_norm_ts = normalize_timestamp(current_raw.get("time"), tz_name=tz_name)
    current_obs = {
        "weather_timestamp": current_norm_ts,
        "weather_latitude": data.get("latitude", latitude),
        "weather_longitude": data.get("longitude", longitude),
        "weather_source": "open_meteo_weather_live",
        **{col: current_raw.get(col) for col in WEATHER_FIELDS},
        **{f"{col}_unit": units.get(col, WEATHER_DEFAULT_UNITS[col]) for col in WEATHER_FIELDS},
    }
    return {
        "current": current_obs,
        "observation_set": WeatherObservationSet(
            latitude=float(data.get("latitude", latitude)),
            longitude=float(data.get("longitude", longitude)),
            timezone=tz_name,
            source="open_meteo_weather_live",
            units={col: units.get(col, WEATHER_DEFAULT_UNITS[col]) for col in WEATHER_FIELDS},
            observations=hourly_obs,
        ),
    }
