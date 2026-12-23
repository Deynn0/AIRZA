from __future__ import annotations

import asyncio
from typing import Any, Optional

from app.core.config import settings
from app.core.logging import get_logger
from app.engines.location_intelligence import rank_nearby_stations
from app.ingestion.cpcb_client import discover_cpcb_nearby_stations
from app.ingestion.openaq_client import discover_openaq_nearby_stations
from app.services.geocoding_service import reverse_geocode

logger = get_logger(__name__)


async def _resolve_state_hint(latitude: float, longitude: float) -> Optional[str]:
    """Best-effort reverse geocode to narrow data.gov.in CPCB state filtering."""
    try:
        res = await asyncio.wait_for(reverse_geocode(latitude, longitude), timeout=3.0)
        loc = res.get("location") or {}
        return loc.get("state")
    except Exception:
        return None


async def discover_nearby_stations(
    latitude: float,
    longitude: float,
    radius_km: float = settings.station_default_radius_km,
    limit: int = 15,
    include_latest: bool = True,
) -> dict[str, Any]:
    """
    Discover nearby monitoring stations across OpenAQ v3 and data.gov.in CPCB
    concurrently, preserving provider isolation so failure of one provider does
    not fail the overall response.
    """
    if not (-90.0 <= latitude <= 90.0):
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not (-180.0 <= longitude <= 180.0):
        raise ValueError("Longitude must be between -180 and 180 degrees.")
    if not (0.0 < radius_km <= settings.station_max_radius_km):
        raise ValueError(
            f"radius_km must be between 0 and {settings.station_max_radius_km}."
        )

    state_hint = await _resolve_state_hint(latitude, longitude)

    oa_task = discover_openaq_nearby_stations(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        limit=limit,
        include_latest=include_latest,
    )
    cpcb_task = discover_cpcb_nearby_stations(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        state_hint=state_hint,
        limit=limit,
    )

    oa_res, cpcb_res = await asyncio.gather(oa_task, cpcb_task, return_exceptions=True)

    combined_stations: list[dict[str, Any]] = []
    provider_reports: list[dict[str, Any]] = []

    if isinstance(oa_res, BaseException):
        logger.warning("OpenAQ discovery raised unexpected exception: %s", oa_res)
        provider_reports.append(
            {
                "provider": "openaq",
                "status": "error",
                "stations_found": 0,
                "stations_within_radius": 0,
                "skipped_missing_coordinates": 0,
                "message": f"OpenAQ provider error: {oa_res}",
            }
        )
    else:
        oa_stations, oa_report = oa_res
        combined_stations.extend(oa_stations)
        provider_reports.append(oa_report)

    if isinstance(cpcb_res, BaseException):
        logger.warning("CPCB discovery raised unexpected exception: %s", cpcb_res)
        provider_reports.append(
            {
                "provider": "cpcb_datagovin",
                "status": "error",
                "stations_found": 0,
                "stations_within_radius": 0,
                "skipped_missing_coordinates": 0,
                "message": f"CPCB provider error: {cpcb_res}",
            }
        )
    else:
        cpcb_stations, cpcb_report = cpcb_res
        combined_stations.extend(cpcb_stations)
        provider_reports.append(cpcb_report)

    ranked_stations = rank_nearby_stations(
        combined_stations,
        limit=limit,
        stale_threshold_hours=settings.station_stale_threshold_hours,
    )
    usable_count = sum(1 for st in ranked_stations if st.get("is_reporting_usable_data"))

    return {
        "success": True,
        "search_coordinates": {
            "latitude": round(latitude, 6),
            "longitude": round(longitude, 6),
        },
        "radius_km": round(radius_km, 2),
        "limit": limit,
        "total_stations": len(ranked_stations),
        "usable_stations_count": usable_count,
        "providers": provider_reports,
        "stations": ranked_stations,
        "data_quality_notice": (
            "Ground-station metadata and latest observations only (no Open-Meteo gridded "
            "model estimates mixed). Stations are flagged is_reporting_usable_data=true "
            f"only when validated pollutant readings are <= {int(settings.station_stale_threshold_hours)}h old."
        ),
    }
