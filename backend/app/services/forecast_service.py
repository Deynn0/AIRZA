from typing import Any, Callable, Optional
import httpx

from app.db.observation_repository import get_location_by_id
from app.db.session import AsyncSessionLocal
from app.engines.naqi import calculate_naqi, meets_cpcb_naqi_requirements
from app.ml.inference.forecast_service import evaluate_external_forecast_sufficiency

AIR_QUALITY_FORECAST_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def _compute_hourly_naqi(pollutants: dict[str, Optional[float]]) -> Optional[dict]:
    """Map Open-Meteo pollutant readings to NAQI breakpoints and calculate AQI."""
    co_ug = pollutants.get("carbon_monoxide")
    naqi_input = {
        "PM2.5": round(pollutants["pm25"]) if pollutants.get("pm25") is not None else None,
        "PM10": round(pollutants["pm10"]) if pollutants.get("pm10") is not None else None,
        "NO2": round(pollutants["nitrogen_dioxide"]) if pollutants.get("nitrogen_dioxide") is not None else None,
        "O3": round(pollutants["ozone"]) if pollutants.get("ozone") is not None else None,
        "SO2": round(pollutants["sulphur_dioxide"]) if pollutants.get("sulphur_dioxide") is not None else None,
        "CO": round(co_ug / 1000.0, 1) if co_ug is not None else None,
    }
    try:
        result = calculate_naqi(naqi_input)
        return {
            "aqi": result.aqi,
            "category": result.category,
            "dominant_pollutant": result.dominant_pollutant,
            "health_message": result.health_message,
            "pollutant_indices": result.pollutant_indices,
        }
    except ValueError:
        return None


async def get_forecast(
    latitude: float,
    longitude: float,
    hours: int = 24,
    city: Optional[str] = None,
) -> list[dict]:
    """
    Coordinates the AIRZA forecasting pipeline.

    1. Fetch hourly environmental forecast data from Open-Meteo.
    2. Normalize pollutant readings for each forecast hour.
    3. Calculate predicted Indian National AQI (NAQI).
    4. Return hourly forecast entries.
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide",
        "forecast_hours": hours,
        "timezone": "auto",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(AIR_QUALITY_FORECAST_URL, params=params)
        response.raise_for_status()
        data = response.json()

    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    if not times:
        raise ValueError("Hourly air quality forecast data is unavailable.")

    pm25_list = hourly.get("pm2_5") or []
    pm10_list = hourly.get("pm10") or []
    no2_list = hourly.get("nitrogen_dioxide") or []
    o3_list = hourly.get("ozone") or []
    co_list = hourly.get("carbon_monoxide") or []
    so2_list = hourly.get("sulphur_dioxide") or []

    def _at(values: list, idx: int) -> Optional[float]:
        return values[idx] if idx < len(values) else None

    forecast = []
    for idx, timestamp in enumerate(times[:hours]):
        pollutants = {
            "pm25": _at(pm25_list, idx),
            "pm10": _at(pm10_list, idx),
            "nitrogen_dioxide": _at(no2_list, idx),
            "ozone": _at(o3_list, idx),
            "carbon_monoxide": _at(co_list, idx),
            "sulphur_dioxide": _at(so2_list, idx),
        }
        naqi = _compute_hourly_naqi(pollutants)
        forecast.append(
            {
                "time": timestamp,
                "pollutants": pollutants,
                "aqi": naqi["aqi"] if naqi else None,
                "category": naqi["category"] if naqi else None,
                "dominant_pollutant": naqi["dominant_pollutant"] if naqi else None,
                "health_message": naqi["health_message"] if naqi else None,
            }
        )

    return forecast


async def get_location_forecast(
    *,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_id: Optional[int] = None,
    hours: int = 24,
    city: Optional[str] = None,
    session_factory: Callable[..., Any] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Resolve location coordinates (from explicit coords or `location_id`) and
    return hourly future forecast predictions strictly separated from historical observations.
    """
    resolved_city = city
    if location_id is not None:
        async with session_factory() as db:
            loc = await get_location_by_id(db, location_id)
        if loc is None:
            raise ValueError(f"Location id={location_id} was not found.")
        latitude = loc.latitude
        longitude = loc.longitude
        resolved_city = resolved_city or loc.city or loc.name

    if latitude is None or longitude is None:
        raise ValueError("Provide location_id or both latitude and longitude.")

    hourly = await get_forecast(
        latitude=latitude,
        longitude=longitude,
        hours=hours,
        city=resolved_city,
    )
    sufficiency = evaluate_external_forecast_sufficiency(hourly)
    return {
        "success": True,
        "message": "Air quality forecast generated successfully.",
        "data_category": "forecast_prediction",
        "source": "open_meteo_forecast",
        "model_note": (
            "Forecast predictions from Open-Meteo model grid; kept strictly "
            "separate from historical ground-station and reanalysis observations."
        ),
        "external_forecast_sufficiency": sufficiency,
        "location": {
            "location_id": location_id,
            "latitude": latitude,
            "longitude": longitude,
            "city": resolved_city,
        },
        "forecast_hours": hours,
        "data": hourly,
    }
