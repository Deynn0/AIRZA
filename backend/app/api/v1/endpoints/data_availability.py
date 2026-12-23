from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.schemas.data_availability import (
    CachePolicyChoice,
    DataAvailabilityResponse,
    DataTypeChoice,
    EnsureDataRequest,
    EnsureDataResponse,
)
from app.services.data_availability_service import (
    ensure_data_availability,
    inspect_data_availability,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/data-availability",
    tags=["Data Availability & Caching"],
)


def get_session_factory():
    """Overridable session factory dependency for testing."""
    return AsyncSessionLocal


@router.get(
    "",
    response_model=DataAvailabilityResponse,
    summary="Inspect PostgreSQL data coverage, freshness, and missing ranges",
    responses={422: {"description": "Invalid query parameters"}},
)
async def get_data_availability(
    location_id: Optional[int] = Query(default=None, ge=1),
    latitude: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    longitude: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    start_date: date = Query(...),
    end_date: date = Query(...),
    pollutants: Optional[str] = Query(
        default=None,
        description="Comma-separated pollutant list e.g. 'PM2.5,PM10,NO2'",
    ),
    preferred_source: Optional[str] = Query(
        default=None,
        description="Optional provider preference: openaq, cpcb, openmeteo_aq",
    ),
    data_type: DataTypeChoice = Query(default="ground_station"),
    cache_policy: CachePolicyChoice = Query(default="historical"),
    freshness_minutes: Optional[int] = Query(default=None, ge=1, le=10080),
):
    """
    Inspect existing PostgreSQL coverage by location, pollutant, station, and
    provider without making external API calls.
    """
    pol_list = (
        [p.strip() for p in pollutants.split(",") if p.strip()]
        if pollutants
        else None
    )
    try:
        async with get_session_factory()() as db:
            report, _rows, _slices = await inspect_data_availability(
                db,
                location_id=location_id,
                latitude=latitude,
                longitude=longitude,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                pollutants=pol_list,
                preferred_source=preferred_source,
                data_type=data_type,
                cache_policy=cache_policy,
                freshness_minutes=freshness_minutes,
            )
            return report
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Error inspecting data availability: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to inspect data availability.",
        )


@router.post(
    "/ensure",
    response_model=EnsureDataResponse,
    summary="Serve cached observations and ingest only missing or stale slices",
    responses={422: {"description": "Invalid request payload"}},
)
async def ensure_data(payload: EnsureDataRequest):
    """
    Intelligent cache endpoint implementing complete cache hit reuse, minimal
    missing-slice backfill, cache-miss ingestion, current freshness refresh,
    concurrent job deduplication, and stale/partial provider fallback.
    """
    try:
        return await ensure_data_availability(
            location_id=payload.location_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            location_name=payload.location_name,
            city=payload.city,
            state=payload.state,
            start_date=payload.start_date.isoformat(),
            end_date=payload.end_date.isoformat(),
            pollutants=payload.pollutants,
            preferred_source=payload.preferred_source,
            data_type=payload.data_type,
            cache_policy=payload.cache_policy,
            freshness_minutes=payload.freshness_minutes,
            radius_km=payload.radius_km,
            max_stations=payload.max_stations,
            run_in_background=payload.run_in_background,
            include_observations=payload.include_observations,
            max_observations=payload.max_observations,
            session_factory=get_session_factory(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Error in /data-availability/ensure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to ensure data availability.",
        )
