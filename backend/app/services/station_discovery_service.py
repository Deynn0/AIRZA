from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

from app.core.config import settings
from app.core.logging import get_logger
from app.engines.location_intelligence import rank_nearby_stations
from app.ingestion.cpcb_client import discover_cpcb_nearby_stations
from app.ingestion.openaq_client import discover_openaq_nearby_stations
from app.services.geocoding_service import reverse_geocode

logger = get_logger(__name__)

_DISCOVERY_CACHE_TTL_SECONDS = 90.0
_DISCOVERY_UPSTREAM_TIMEOUT_SECONDS = 14.0
_discovery_cache: dict[tuple[float, float, float, bool], tuple[float, dict[str, Any]]] = {}
_inflight_discovery: dict[tuple[float, float, float, bool], asyncio.Task[dict[str, Any]]] = {}


async def _resolve_state_hint(latitude: float, longitude: float) -> Optional[str]:
    """Best-effort reverse geocode to narrow data.gov.in CPCB state filtering."""
    try:
        res = await asyncio.wait_for(reverse_geocode(latitude, longitude), timeout=3.0)
        loc = res.get("location") or {}
        return loc.get("state")
    except Exception:
        return None


def _slice_discovery_response(payload: dict[str, Any], limit: int) -> dict[str, Any]:
    stations = (payload.get("stations") or [])[:limit]
    usable_count = sum(1 for st in stations if st.get("is_reporting_usable_data"))
    return {
        **payload,
        "limit": limit,
        "total_stations": len(stations),
        "usable_stations_count": usable_count,
        "stations": stations,
    }


async def _discover_nearby_stations_uncached(
    latitude: float,
    longitude: float,
    radius_km: float,
    limit: int,
    include_latest: bool,
) -> dict[str, Any]:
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

    try:
        oa_res, cpcb_res = await asyncio.wait_for(
            asyncio.gather(oa_task, cpcb_task, return_exceptions=True),
            timeout=_DISCOVERY_UPSTREAM_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "Station discovery timed out after %.1fs for (%.4f, %.4f)",
            _DISCOVERY_UPSTREAM_TIMEOUT_SECONDS,
            latitude,
            longitude,
        )
        oa_res = TimeoutError("OpenAQ station discovery timed out")
        cpcb_res = TimeoutError("CPCB station discovery timed out")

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
    not fail the overall response. Coalesces concurrent requests and caches
    results briefly to prevent upstream rate-limit stalls.
    """
    if not (-90.0 <= latitude <= 90.0):
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not (-180.0 <= longitude <= 180.0):
        raise ValueError("Longitude must be between -180 and 180 degrees.")
    if not (0.0 < radius_km <= settings.station_max_radius_km):
        raise ValueError(
            f"radius_km must be between 0 and {settings.station_max_radius_km}."
        )

    cache_key = (
        round(float(latitude), 3),
        round(float(longitude), 3),
        round(float(radius_km), 1),
        bool(include_latest),
    )
    now = time.monotonic()
    cached_entry = _discovery_cache.get(cache_key)
    if cached_entry is not None:
        expires_at, cached_payload = cached_entry
        if now < expires_at and (
            cached_payload.get("limit", 0) >= limit
            or len(cached_payload.get("stations") or []) >= limit
        ):
            return _slice_discovery_response(cached_payload, limit)

    fetch_limit = max(limit, 15)
    task = _inflight_discovery.get(cache_key)
    owns_task = False
    if task is None or task.done():
        owns_task = True
        task = asyncio.create_task(
            _discover_nearby_stations_uncached(
                latitude=latitude,
                longitude=longitude,
                radius_km=radius_km,
                limit=fetch_limit,
                include_latest=include_latest,
            )
        )
        _inflight_discovery[cache_key] = task

    try:
        full_payload = await asyncio.shield(task)
    finally:
        if owns_task and _inflight_discovery.get(cache_key) is task:
            _inflight_discovery.pop(cache_key, None)

    _discovery_cache[cache_key] = (
        time.monotonic() + _DISCOVERY_CACHE_TTL_SECONDS,
        full_payload,
    )
    return _slice_discovery_response(full_payload, limit)
