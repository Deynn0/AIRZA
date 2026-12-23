from __future__ import annotations

from datetime import date
from typing import Literal, Optional
from fastapi import APIRouter, HTTPException, Query, status

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.schemas.location_apis import HistoricalWeatherResponse
from app.services.air_quality_history_service import get_historical_weather

logger = get_logger(__name__)

router = APIRouter(
    prefix="/weather",
    tags=["Historical Weather"],
)


def get_session_factory():
    return AsyncSessionLocal


@router.get(
    "/history",
    response_model=HistoricalWeatherResponse,
    summary="Retrieve normalized historical meteorological observations",
    responses={
        404: {"description": "Referenced location not found"},
        422: {"description": "Invalid date range or query parameters"},
    },
)
async def get_weather_history(
    location_id: Optional[int] = Query(None, ge=1),
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    start_date: date = Query(...),
    end_date: date = Query(...),
    station_id: Optional[int] = Query(None, ge=1),
    aggregation: Literal["hourly", "daily"] = Query("hourly"),
    ensure_fresh: bool = Query(True),
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=1000),
):
    try:
        return await get_historical_weather(
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            station_id=station_id,
            aggregation=aggregation,
            ensure_fresh=ensure_fresh,
            page=page,
            page_size=page_size,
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
        logger.exception("Weather history retrieval failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve historical weather data.",
        )
