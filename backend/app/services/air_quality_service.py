from typing import Optional
import httpx

from app.engines.naqi import calculate_naqi

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def compute_current_naqi(pollutants: dict[str, Optional[float]]) -> dict:
    """Map current Open-Meteo pollutant readings to Indian NAQI."""
    co_ug = pollutants.get("carbon_monoxide")
    naqi_input = {
        "PM2.5": round(pollutants["pm25"]) if pollutants.get("pm25") is not None else None,
        "PM10": round(pollutants["pm10"]) if pollutants.get("pm10") is not None else None,
        "NO2": (
            round(pollutants["nitrogen_dioxide"])
            if pollutants.get("nitrogen_dioxide") is not None
            else None
        ),
        "O3": round(pollutants["ozone"]) if pollutants.get("ozone") is not None else None,
        "SO2": (
            round(pollutants["sulphur_dioxide"])
            if pollutants.get("sulphur_dioxide") is not None
            else None
        ),
        "CO": round(co_ug / 1000.0, 2) if co_ug is not None else None,
    }
    result = calculate_naqi(naqi_input)
    return {
        "aqi": result.aqi,
        "category": result.category,
        "dominant_pollutant": result.dominant_pollutant,
        "health_message": result.health_message,
        "pollutant_indices": result.pollutant_indices,
    }


async def get_air_quality(
    latitude: float,
    longitude: float,
) -> dict:
    """Fetch current air quality pollutants from Open-Meteo and compute Indian NAQI."""
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "pm2_5,"
            "pm10,"
            "nitrogen_dioxide,"
            "ozone,"
            "carbon_monoxide,"
            "sulphur_dioxide"
        ),
        "timezone": "auto",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(AIR_QUALITY_URL, params=params)
        response.raise_for_status()
        data = response.json()

    current = data.get("current")
    if not current:
        raise ValueError("Current air quality data is unavailable.")

    co_ug = current.get("carbon_monoxide")
    pollutants = {
        "pm25": current.get("pm2_5"),
        "pm10": current.get("pm10"),
        "nitrogen_dioxide": current.get("nitrogen_dioxide"),
        "ozone": current.get("ozone"),
        "carbon_monoxide": co_ug,
        "carbon_monoxide_mg": round(co_ug / 1000.0, 2) if co_ug is not None else None,
        "sulphur_dioxide": current.get("sulphur_dioxide"),
    }

    naqi = compute_current_naqi(pollutants)

    return {
        **pollutants,
        "time": current.get("time"),
        "naqi": naqi,
    }
