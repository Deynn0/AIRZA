from datetime import datetime, timezone
from typing import Any, Callable, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.db.observation_repository import (
    find_nearby_location,
    get_location_by_id,
    query_latest_air_quality_observation,
)
from app.db.session import AsyncSessionLocal
from app.engines.naqi import calculate_naqi, meets_cpcb_naqi_requirements
from app.services.geocoding_service import get_coordinates
from app.services.station_discovery_service import discover_nearby_stations

logger = get_logger(__name__)

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def _to_mg_m3_co(raw_val: Optional[float], unit: str) -> tuple[Optional[float], Optional[float]]:
    """Return (co_ug_m3, co_mg_m3) preserving units accurately."""
    if raw_val is None:
        return None, None
    u = (unit or "").strip().lower().replace("μ", "u").replace("µ", "u")
    if u in {"mg/m3", "mgm3", "mg/m^3"}:
        return round(raw_val * 1000.0, 2), round(raw_val, 3)
    return round(raw_val, 2), round(raw_val / 1000.0, 3)


def _compute_naqi_if_eligible(pollutants: dict[str, Optional[float]]) -> tuple[Optional[dict], bool]:
    co_mg = pollutants.get("carbon_monoxide_mg")
    if co_mg is None and pollutants.get("carbon_monoxide") is not None:
        co_mg = round(pollutants["carbon_monoxide"] / 1000.0, 2)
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
        "CO": round(co_mg, 2) if co_mg is not None else None,
    }
    if not meets_cpcb_naqi_requirements(naqi_input):
        return None, False
    result = calculate_naqi(naqi_input)
    return {
        "aqi": result.aqi,
        "category": result.category,
        "dominant_pollutant": result.dominant_pollutant,
        "health_message": result.health_message,
        "pollutant_indices": result.pollutant_indices,
    }, True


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


def _extract_station_pollutants(
    station: dict[str, Any],
) -> tuple[dict[str, Optional[float]], dict[str, dict[str, Any]]]:
    latest = station.get("latest_measurements") or {}
    core: dict[str, Optional[float]] = {
        "pm25": None,
        "pm10": None,
        "nitrogen_dioxide": None,
        "ozone": None,
        "carbon_monoxide": None,
        "carbon_monoxide_mg": None,
        "sulphur_dioxide": None,
    }
    additional: dict[str, dict[str, Any]] = {}

    mapping = {
        "PM2.5": "pm25",
        "PM10": "pm10",
        "NO2": "nitrogen_dioxide",
        "O3": "ozone",
        "SO2": "sulphur_dioxide",
    }

    for pol_name, entry in latest.items():
        val = entry.get("value")
        if val is None:
            continue
        unit = str(entry.get("unit") or "")
        if pol_name in mapping:
            core[mapping[pol_name]] = round(float(val), 2)
        elif pol_name == "CO":
            co_ug, co_mg = _to_mg_m3_co(float(val), unit)
            core["carbon_monoxide"] = co_ug
            core["carbon_monoxide_mg"] = co_mg
        else:
            additional[pol_name] = {
                "value": round(float(val), 3),
                "unit": unit,
                "observed_at": entry.get("observed_at"),
            }

    return core, additional


async def get_location_current_air_quality(
    *,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    city: Optional[str] = None,
    country_code: str = "IN",
    location_id: Optional[int] = None,
    station_id: Optional[str] = None,
    session_factory: Callable[..., Any] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Unified location-aware current air-quality selector with explicit priority:
      1. Explicitly requested monitoring station (if `station_id` provided).
      2. Nearest live ground station satisfying CPCB NAQI (>= 3 core pollutants + PM2.5/PM10).
      3. Nearest live ground station with valid particulate/gas measurements (withholds NAQI if criteria unmet).
      4. Open-Meteo current gridded estimate fallback (`gridded_estimate`).
      5. Cached PostgreSQL stale fallback if external feeds are unavailable.
    """
    resolved_city = city
    resolved_state: Optional[str] = None
    resolved_country: Optional[str] = "India"
    resolved_loc_id = location_id

    if location_id is not None:
        async with session_factory() as db:
            loc = await get_location_by_id(db, location_id)
        if loc is None:
            raise ValueError(f"Location id={location_id} was not found.")
        latitude = loc.latitude
        longitude = loc.longitude
        resolved_city = resolved_city or loc.city or loc.name
        resolved_state = loc.state
        resolved_country = loc.country
    elif latitude is not None and longitude is not None:
        try:
            async with session_factory() as db:
                nearby = await find_nearby_location(
                    db,
                    latitude=latitude,
                    longitude=longitude,
                    max_distance_km=settings.cache_coordinate_match_km,
                )
            if nearby is not None:
                resolved_loc_id = nearby.id
                resolved_city = resolved_city or nearby.city or nearby.name
                resolved_state = nearby.state
                resolved_country = nearby.country
        except Exception:
            pass
    else:
        if not city:
            raise ValueError("Provide location_id, latitude & longitude, or a city name.")
        geo = await get_coordinates(city=city, country_code=country_code)
        latitude = geo["latitude"]
        longitude = geo["longitude"]
        resolved_city = geo.get("name") or geo["city"]
        resolved_state = geo.get("state")
        resolved_country = geo.get("country")

    assert latitude is not None and longitude is not None
    location_payload = {
        "location_id": resolved_loc_id,
        "latitude": round(float(latitude), 6),
        "longitude": round(float(longitude), 6),
        "city": resolved_city,
        "state": resolved_state,
        "country": resolved_country,
    }

    # Try ground stations first via Phase 2 discovery
    selected_station: Optional[dict[str, Any]] = None
    try:
        discovery = await discover_nearby_stations(
            latitude=latitude,
            longitude=longitude,
            radius_km=settings.station_default_radius_km,
            limit=8,
            include_latest=True,
        )
        candidates = discovery.get("stations") or []

        if station_id:
            target = station_id.strip().lower()
            for st in candidates:
                if (
                    str(st.get("station_id") or "").lower() == target
                    or str(st.get("provider_station_id") or "").lower() == target
                ):
                    if st.get("latest_measurements"):
                        selected_station = st
                    break
        else:
            usable = [
                st
                for st in candidates
                if st.get("is_reporting_usable_data") and st.get("latest_measurements")
            ]
            if usable:
                # Prefer closest station meeting full CPCB NAQI (>= 3 NAQI pollutants + PM2.5/PM10)
                def _priority(st: dict[str, Any]) -> tuple[int, int, float]:
                    core_pols, _ = _extract_station_pollutants(st)
                    _naqi_res, eligible = _compute_naqi_if_eligible(core_pols)
                    return (
                        0 if eligible else 1,
                        -len(st.get("reporting_pollutants") or []),
                        float(st.get("distance_km") or 999.0),
                    )

                usable.sort(key=_priority)
                selected_station = usable[0]
    except Exception as exc:
        logger.warning("Ground station current lookup failed for (%s, %s): %s", latitude, longitude, exc)

    if selected_station is not None:
        core_pols, additional_pols = _extract_station_pollutants(selected_station)
        naqi_res, naqi_met = _compute_naqi_if_eligible(core_pols)
        is_fresh = bool(selected_station.get("is_reporting_usable_data"))
        prov_label = str(selected_station.get("upstream_provider") or selected_station.get("provider") or "ground_station")
        return {
            "success": True,
            "source": f"{selected_station.get('provider')}:{prov_label}",
            "selected_source": "ground_station",
            "location": location_payload,
            "time": selected_station.get("latest_measurement_at"),
            "pollutants": core_pols,
            "additional_pollutants": additional_pols,
            "naqi": naqi_res,
            "naqi_requirements_met": naqi_met,
            "station_distance_km": selected_station.get("distance_km"),
            "station_info": {
                "station_id": selected_station.get("station_id"),
                "provider_station_id": selected_station.get("provider_station_id"),
                "station_name": selected_station.get("station_name"),
                "provider": selected_station.get("provider"),
                "upstream_provider": selected_station.get("upstream_provider"),
                "owner": selected_station.get("owner"),
                "measurement_age_hours": selected_station.get("measurement_age_hours"),
            },
            "data_freshness": "fresh" if is_fresh else "stale",
            "data_quality_status": (
                "valid"
                if (is_fresh and naqi_met)
                else ("stale" if not is_fresh else "insufficient_naqi_criteria")
            ),
        }

    # Open-Meteo gridded fallback
    try:
        om_data = await get_air_quality(latitude=latitude, longitude=longitude)
        om_pollutants = {
            "pm25": om_data.get("pm25"),
            "pm10": om_data.get("pm10"),
            "nitrogen_dioxide": om_data.get("nitrogen_dioxide"),
            "ozone": om_data.get("ozone"),
            "carbon_monoxide": om_data.get("carbon_monoxide"),
            "carbon_monoxide_mg": om_data.get("carbon_monoxide_mg"),
            "sulphur_dioxide": om_data.get("sulphur_dioxide"),
        }
        naqi_res, naqi_met = _compute_naqi_if_eligible(om_pollutants)
        return {
            "success": True,
            "source": "open-meteo",
            "selected_source": "open_meteo_gridded",
            "location": location_payload,
            "time": om_data.get("time"),
            "pollutants": om_pollutants,
            "additional_pollutants": {},
            "naqi": naqi_res or om_data.get("naqi"),
            "naqi_requirements_met": naqi_met,
            "station_distance_km": None,
            "station_info": None,
            "data_freshness": "fresh",
            "data_quality_status": "gridded_estimate",
        }
    except Exception as om_exc:
        # Final fallback to stale cached DB reading if location is stored
        if resolved_loc_id is not None:
            try:
                async with session_factory() as db:
                    latest_row = await query_latest_air_quality_observation(
                        db,
                        location_id=resolved_loc_id,
                        observation_category="ground_station",
                    )
                if latest_row is not None:
                    fallback_pols = {
                        "pm25": latest_row.value if latest_row.pollutant == "PM2.5" else None,
                        "pm10": latest_row.value if latest_row.pollutant == "PM10" else None,
                        "nitrogen_dioxide": latest_row.value if latest_row.pollutant == "NO2" else None,
                        "ozone": latest_row.value if latest_row.pollutant == "O3" else None,
                        "carbon_monoxide": (
                            latest_row.value * 1000.0 if latest_row.pollutant == "CO" else None
                        ),
                        "carbon_monoxide_mg": latest_row.value if latest_row.pollutant == "CO" else None,
                        "sulphur_dioxide": latest_row.value if latest_row.pollutant == "SO2" else None,
                    }
                    return {
                        "success": True,
                        "source": latest_row.provider,
                        "selected_source": "cached_ground_station_fallback",
                        "location": location_payload,
                        "time": latest_row.observed_at.isoformat(),
                        "pollutants": fallback_pols,
                        "additional_pollutants": {},
                        "naqi": None,
                        "naqi_requirements_met": False,
                        "station_distance_km": None,
                        "station_info": None,
                        "data_freshness": "stale",
                        "data_quality_status": "stale_fallback",
                    }
            except Exception:
                pass
        raise om_exc
