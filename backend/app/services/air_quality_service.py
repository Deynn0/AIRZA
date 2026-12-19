
import httpx


AIR_QUALITY_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality"
)


async def get_air_quality(
    latitude: float,
    longitude: float,
) -> dict:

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

        response = await client.get(
            AIR_QUALITY_URL,
            params=params,
        )

        response.raise_for_status()
        data = response.json()

    current = data.get("current")

    if not current:
        raise ValueError(
            "Current air quality data is unavailable."
        )

    return {
        "pm25": current.get("pm2_5"),
        "pm10": current.get("pm10"),
        "nitrogen_dioxide": current.get("nitrogen_dioxide"),
        "ozone": current.get("ozone"),
        "carbon_monoxide": current.get("carbon_monoxide"),
        "sulphur_dioxide": current.get("sulphur_dioxide"),
        "time": current.get("time"),
    }
