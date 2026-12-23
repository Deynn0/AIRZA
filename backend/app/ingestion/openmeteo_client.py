from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.ml.data.city_config import CityConfig
from app.ml.data.schemas import IngestionSourceReport

logger = get_logger(__name__)

OPENMETEO_POLLUTANT_PARAM_MAP: dict[str, tuple[str, str]] = {
    "PM2.5": ("pm2_5", "PM2.5"),
    "PM10": ("pm10", "PM10"),
    "NO2": ("nitrogen_dioxide", "NO2"),
    "SO2": ("sulphur_dioxide", "SO2"),
    "CO": ("carbon_monoxide", "CO"),
    "O3": ("ozone", "O3"),
}


async def _fetch_with_backoff(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    max_retries: int = 3,
) -> httpx.Response:
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            resp = await client.get(url, params=params)
            if resp.status_code in {429, 502, 503, 504} and attempt + 1 < max_retries:
                wait_s = min(1.0 * (2 ** attempt), 8.0)
                logger.warning("Open-Meteo HTTP %d; retrying in %.1fs", resp.status_code, wait_s)
                await asyncio.sleep(wait_s)
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                await asyncio.sleep(min(1.0 * (2 ** attempt), 8.0))
                continue
            raise
    assert last_exc is not None
    raise last_exc


async def fetch_openmeteo_aq_long_observations(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    pollutants: Optional[list[str]] = None,
    tz_name: str = "UTC",
) -> tuple[list[dict[str, Any]], IngestionSourceReport]:
    """
    Fetch historical hourly CAMS gridded air-quality observations for arbitrary
    coordinates and return normalized long-format observation dicts suitable for
    PostgreSQL storage (station_id=None, observation_category='gridded_modelled').
    """
    requested = (
        [p.strip().upper() for p in pollutants if p and p.strip()]
        if pollutants
        else list(OPENMETEO_POLLUTANT_PARAM_MAP.keys())
    )
    selected_items = [
        (canon, api_var)
        for canon, (api_var, _) in OPENMETEO_POLLUTANT_PARAM_MAP.items()
        if canon in requested
    ]
    if not selected_items:
        selected_items = [
            (canon, api_var)
            for canon, (api_var, _) in OPENMETEO_POLLUTANT_PARAM_MAP.items()
        ]

    params = {
        "latitude": round(float(latitude), 6),
        "longitude": round(float(longitude), 6),
        "hourly": ",".join(api_var for _, api_var in selected_items),
        "start_date": start_date,
        "end_date": end_date,
        "timezone": tz_name,
    }

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await _fetch_with_backoff(
                client, settings.openmeteo_air_quality_url, params=params
            )
            data = response.json()
    except Exception as exc:
        return [], IngestionSourceReport(
            source="open_meteo_cams",
            status="error",
            message=f"Open-Meteo Air Quality API request failed: {exc}",
        )

    hourly = data.get("hourly") or {}
    units = data.get("hourly_units") or {}
    times = hourly.get("time") or []
    if not times:
        return [], IngestionSourceReport(
            source="open_meteo_cams",
            status="unavailable",
            message=f"Open-Meteo returned 0 hourly rows for ({latitude:.4f}, {longitude:.4f}) in {start_date}..{end_date}.",
        )

    rows: list[dict[str, Any]] = []
    for canon, api_var in selected_items:
        series = hourly.get(api_var) or []
        unit = str(units.get(api_var) or "µg/m³")
        for idx, ts in enumerate(times):
            val = series[idx] if idx < len(series) else None
            rows.append(
                {
                    "timestamp": ts,
                    "timezone": tz_name,
                    "provider": "open_meteo_cams",
                    "provider_station_id": None,
                    "sensor_id": None,
                    "pollutant": canon,
                    "value": val,
                    "unit": unit,
                    "observation_category": "gridded_modelled",
                    "measurement_type": "gridded_cams_reanalysis",
                    "source_attribution": "Open-Meteo / Copernicus CAMS",
                    "source_license": "Open-Meteo non-commercial / CAMS",
                }
            )

    return rows, IngestionSourceReport(
        source="open_meteo_cams",
        status="ok",
        records_collected=len(rows),
        stations_count=0,
        message=(
            f"Collected {len(times)} hourly CAMS gridded timestamps ({len(rows)} "
            f"pollutant records) for ({latitude:.4f}, {longitude:.4f})."
        ),
    )


async def fetch_openmeteo_air_quality_history(
    city_cfg: CityConfig,
    start_date: str,
    end_date: str,
) -> tuple[list[dict[str, Any]], IngestionSourceReport]:
    """
    Fetch real historical hourly air-quality data from Open-Meteo Air Quality API
    (CAMS atmospheric reanalysis/model grid) for the configured city coordinates.
    Preserves exact original units reported by the API.
    """
    params = {
        "latitude": city_cfg.latitude,
        "longitude": city_cfg.longitude,
        "hourly": "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide,ozone",
        "start_date": start_date,
        "end_date": end_date,
        "timezone": city_cfg.timezone,
    }

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await _fetch_with_backoff(
                client, settings.openmeteo_air_quality_url, params=params
            )
            data = response.json()
    except Exception as exc:
        return [], IngestionSourceReport(
            source="open_meteo_air_quality",
            status="error",
            message=f"Open-Meteo Air Quality API request failed: {exc}",
        )

    hourly = data.get("hourly") or {}
    units = data.get("hourly_units") or {}
    times = hourly.get("time") or []
    if not times:
        return [], IngestionSourceReport(
            source="open_meteo_air_quality",
            status="unavailable",
            message=f"Open-Meteo returned 0 hourly rows for {city_cfg.city} ({start_date}..{end_date}).",
        )

    collected_at = datetime.now(timezone.utc).isoformat()
    station_id = f"openmeteo_grid_{city_cfg.slug}_{city_cfg.latitude:.4f}_{city_cfg.longitude:.4f}"
    station_name = f"Open-Meteo CAMS Grid ({city_cfg.city})"

    pm25_list = hourly.get("pm2_5") or []
    pm10_list = hourly.get("pm10") or []
    no2_list = hourly.get("nitrogen_dioxide") or []
    so2_list = hourly.get("sulphur_dioxide") or []
    co_list = hourly.get("carbon_monoxide") or []
    o3_list = hourly.get("ozone") or []

    def _at(series: list, idx: int):
        return series[idx] if idx < len(series) else None

    records: list[dict[str, Any]] = []
    for idx, ts in enumerate(times):
        records.append(
            {
                "timestamp": ts,
                "station_id": station_id,
                "station_name": station_name,
                "city": city_cfg.city,
                "state": city_cfg.state,
                "latitude": data.get("latitude", city_cfg.latitude),
                "longitude": data.get("longitude", city_cfg.longitude),
                "PM2.5": _at(pm25_list, idx),
                "PM2.5_unit": units.get("pm2_5", "μg/m³"),
                "PM10": _at(pm10_list, idx),
                "PM10_unit": units.get("pm10", "μg/m³"),
                "NO2": _at(no2_list, idx),
                "NO2_unit": units.get("nitrogen_dioxide", "μg/m³"),
                "SO2": _at(so2_list, idx),
                "SO2_unit": units.get("sulphur_dioxide", "μg/m³"),
                "CO": _at(co_list, idx),
                "CO_unit": units.get("carbon_monoxide", "μg/m³"),
                "O3": _at(o3_list, idx),
                "O3_unit": units.get("ozone", "μg/m³"),
                "source": "open_meteo_air_quality",
                "source_type": "gridded_cams_reanalysis",
                "source_attribution": "Open-Meteo / Copernicus CAMS",
                "source_license": "Open-Meteo non-commercial / CAMS",
                "collected_at": collected_at,
            }
        )

    return records, IngestionSourceReport(
        source="open_meteo_air_quality",
        status="ok",
        records_collected=len(records),
        stations_count=1,
        message=(
            f"Collected {len(records)} hourly CAMS gridded air-quality records for "
            f"{city_cfg.city} ({start_date} to {end_date})."
        ),
    )
