from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.schemas.location_apis import DashboardAirQualityResponse
from app.services.dashboard_service import get_unified_air_quality_dashboard

logger = get_logger(__name__)

router = APIRouter(
    prefix="/dashboard",
    tags=["Unified Dashboard"],
)


def get_session_factory():
    return AsyncSessionLocal


@router.get(
    "/air-quality",
    response_model=DashboardAirQualityResponse,
    summary="Unified location-aware air-quality dashboard payload",
    responses={
        404: {"description": "Location not found"},
        422: {"description": "Invalid query parameters"},
    },
)
async def get_dashboard_air_quality(
    q: Optional[str] = Query(
        None,
        min_length=2,
        max_length=120,
        description="City or locality name e.g. 'Maninagar, Ahmedabad', 'Delhi', 'Mumbai'",
    ),
    location_id: Optional[int] = Query(None, ge=1),
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    trend_days: int = Query(7, ge=1, le=30),
    station_limit: int = Query(5, ge=1, le=15),
    forecast_hours: int = Query(24, ge=1, le=48),
):
    try:
        return await get_unified_air_quality_dashboard(
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            q=q,
            trend_days=trend_days,
            station_limit=station_limit,
            forecast_hours=forecast_hours,
            session_factory=get_session_factory(),
        )
    except ValueError as exc:
        msg = str(exc)
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in msg.lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=msg)
    except Exception as exc:
        logger.exception("Dashboard aggregation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to build air quality dashboard payload.",
        )
