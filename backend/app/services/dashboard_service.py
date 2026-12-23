from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from app.core.config import settings
from app.core.logging import get_logger
from app.db.observation_repository import find_nearby_location, get_location_by_id
from app.db.session import AsyncSessionLocal
from app.services.air_quality_history_service import get_historical_air_quality
from app.services.air_quality_service import get_location_current_air_quality
from app.services.data_availability_service import inspect_data_availability
from app.services.forecast_service import get_location_forecast
from app.services.geocoding_service import search_locations
from app.services.station_discovery_service import discover_nearby_stations

logger = get_logger(__name__)


async def get_unified_air_quality_dashboard(
    *,
    location_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    q: Optional[str] = None,
    trend_days: int = 7,
    station_limit: int = 5,
    forecast_hours: int = 24,
    session_factory: Callable[..., Any] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Unified location-aware dashboard service assembling:
      - Selected Indian location metadata (Phase 1)
      - Current AQ & CPCB NAQI with ground-station priority (Phase 6 / Phase 2)
      - Nearby monitoring stations summary (Phase 2)
      - Lightweight daily historical trend summary from cached PostgreSQL records (Phase 5 & 6)
      - Hourly forecast summary strictly separated from observations (Phase 6)
      - Data availability & quality notices (Phase 5)
    """
    selected_location: dict[str, Any] = {}
    resolved_loc_id = location_id

    if location_id is not None:
        async with session_factory() as db:
            loc = await get_location_by_id(db, location_id)
        if loc is None:
            raise ValueError(f"Location id={location_id} was not found.")
        latitude = loc.latitude
        longitude = loc.longitude
        selected_location = {
            "location_id": loc.id,
            "name": loc.name,
            "display_name": loc.display_name,
            "city": loc.city,
            "district": loc.district,
            "state": loc.state,
            "country": loc.country,
            "latitude": loc.latitude,
            "longitude": loc.longitude,
            "location_type": loc.location_type,
        }
    elif q is not None:
        geo_res = await search_locations(query=q, limit=1, country_code="IN")
        top = geo_res["results"][0]
        latitude = top["latitude"]
        longitude = top["longitude"]
        async with session_factory() as db:
            nearby = await find_nearby_location(
                db,
                latitude=latitude,
                longitude=longitude,
                max_distance_km=settings.cache_coordinate_match_km,
            )
            if nearby is not None:
                resolved_loc_id = nearby.id
        selected_location = {
            "location_id": resolved_loc_id,
            "name": top["name"],
            "display_name": top.get("display_name"),
            "city": top.get("city"),
            "district": top.get("district"),
            "state": top.get("state"),
            "country": top.get("country", "India"),
            "latitude": latitude,
            "longitude": longitude,
            "location_type": top.get("location_type", "locality"),
        }
    elif latitude is not None and longitude is not None:
        async with session_factory() as db:
            nearby = await find_nearby_location(
                db,
                latitude=latitude,
                longitude=longitude,
                max_distance_km=settings.cache_coordinate_match_km,
            )
            if nearby is not None:
                resolved_loc_id = nearby.id
                selected_location = {
                    "location_id": nearby.id,
                    "name": nearby.name,
                    "display_name": nearby.display_name,
                    "city": nearby.city,
                    "district": nearby.district,
                    "state": nearby.state,
                    "country": nearby.country,
                    "latitude": latitude,
                    "longitude": longitude,
                    "location_type": nearby.location_type,
                }
            else:
                selected_location = {
                    "location_id": None,
                    "name": f"Coordinates ({latitude:.4f}, {longitude:.4f})",
                    "city": None,
                    "state": None,
                    "country": "India",
                    "latitude": latitude,
                    "longitude": longitude,
                }
    else:
        raise ValueError("Provide q, location_id, or both latitude and longitude.")

    assert latitude is not None and longitude is not None
    end_dt = datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=max(0, trend_days - 1))

    async def _load_trend_and_availability():
        async with session_factory() as db:
            avail_rep, _rows, _slices = await inspect_data_availability(
                db,
                location_id=resolved_loc_id,
                latitude=latitude,
                longitude=longitude,
                start_date=start_dt.isoformat(),
                end_date=end_dt.isoformat(),
                pollutants=["PM2.5", "PM10", "NO2"],
                data_type="ground_station",
                cache_policy="historical",
            )
        hist_summary = await get_historical_air_quality(
            location_id=resolved_loc_id,
            latitude=latitude,
            longitude=longitude,
            start_date=start_dt.isoformat(),
            end_date=end_dt.isoformat(),
            pollutants=["PM2.5", "PM10", "NO2"],
            data_type="ground_station",
            aggregation="daily",
            ensure_fresh=False,  # Keep dashboard snappy; do not trigger bulk download unrequested
            page=1,
            page_size=100,
            session_factory=session_factory,
        )
        return avail_rep, hist_summary

    cur_task = get_location_current_air_quality(
        latitude=latitude,
        longitude=longitude,
        city=selected_location.get("city") or selected_location.get("name"),
        location_id=resolved_loc_id,
        session_factory=session_factory,
    )
    stations_task = discover_nearby_stations(
        latitude=latitude,
        longitude=longitude,
        radius_km=settings.station_default_radius_km,
        limit=station_limit,
        include_latest=True,
    )
    forecast_task = get_location_forecast(
        latitude=latitude,
        longitude=longitude,
        location_id=resolved_loc_id,
        hours=forecast_hours,
        city=selected_location.get("city") or selected_location.get("name"),
        session_factory=session_factory,
    )
    trend_task = _load_trend_and_availability()

    cur_res, stations_res, fc_res, trend_res = await asyncio.gather(
        cur_task, stations_task, forecast_task, trend_task, return_exceptions=True
    )

    notices: list[str] = []

    current_out: Optional[dict[str, Any]] = None
    if isinstance(cur_res, BaseException):
        notices.append(f"Current air quality unavailable: {cur_res}")
    else:
        current_out = {
            "source": cur_res["source"],
            "selected_source": cur_res["selected_source"],
            "time": cur_res["time"],
            "pollutants": cur_res["pollutants"],
            "additional_pollutants": cur_res.get("additional_pollutants") or {},
            "naqi": cur_res.get("naqi"),
            "naqi_requirements_met": cur_res.get("naqi_requirements_met", False),
            "station_distance_km": cur_res.get("station_distance_km"),
            "data_freshness": cur_res.get("data_freshness"),
            "data_quality_status": cur_res.get("data_quality_status"),
        }
        if cur_res.get("data_quality_status") == "gridded_estimate":
            notices.append("Current AQ uses Open-Meteo gridded model estimates (no live multi-pollutant station matched).")
        elif cur_res.get("data_quality_status") == "insufficient_naqi_criteria":
            notices.append("Current station reports partial pollutants (<3 NAQI parameters); overall NAQI withheld.")

    stations_summary: dict[str, Any] = {"total_stations": 0, "usable_stations_count": 0, "stations": []}
    if isinstance(stations_res, BaseException):
        notices.append(f"Station discovery unavailable: {stations_res}")
    else:
        stations_summary = {
            "total_stations": stations_res.get("total_stations", 0),
            "usable_stations_count": stations_res.get("usable_stations_count", 0),
            "providers": stations_res.get("providers", []),
            "stations": stations_res.get("stations", []),
        }

    forecast_summary: Optional[dict[str, Any]] = None
    if isinstance(fc_res, BaseException):
        notices.append(f"Forecast unavailable: {fc_res}")
    else:
        fc_rows = fc_res.get("data") or []
        aqis = [item["aqi"] for item in fc_rows if item.get("aqi") is not None]
        forecast_summary = {
            "data_category": "forecast_prediction",
            "source": fc_res.get("source", "open_meteo_forecast"),
            "forecast_hours": fc_res.get("forecast_hours", forecast_hours),
            "min_predicted_aqi": min(aqis) if aqis else None,
            "max_predicted_aqi": max(aqis) if aqis else None,
            "hourly": fc_rows,
        }

    avail_out: dict[str, Any] = {}
    trend_out: list[dict[str, Any]] = []
    if isinstance(trend_res, BaseException):
        notices.append(f"Historical availability inspection failed: {trend_res}")
    else:
        avail_rep, hist_summary = trend_res
        avail_out = {
            "cache_status": avail_rep["cache_status"],
            "data_freshness": avail_rep["data_freshness"],
            "available_date_ranges": avail_rep["available_date_ranges"],
            "missing_date_ranges": avail_rep["missing_date_ranges"],
            "available_pollutants": avail_rep["available_pollutants"],
            "missing_pollutants": avail_rep["missing_pollutants"],
            "record_counts": avail_rep["record_counts"],
        }
        trend_out = hist_summary.get("data") or []
        if avail_rep["cache_status"] != "complete_hit":
            notices.append(
                f"Historical ground-station cache status is '{avail_rep['cache_status']}' for {start_dt}..{end_dt}; trigger /api/v1/data-availability/ensure to backfill missing days."
            )

    return {
        "success": True,
        "selected_location": selected_location,
        "current_air_quality": current_out,
        "nearby_stations_summary": stations_summary,
        "historical_trend_summary": {
            "start_date": start_dt.isoformat(),
            "end_date": end_dt.isoformat(),
            "aggregation": "daily",
            "points": trend_out,
        },
        "forecast_summary": forecast_summary,
        "data_availability": avail_out,
        "data_quality_notices": notices,
    }
