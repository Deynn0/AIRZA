from fastapi import APIRouter, HTTPException, Query, status
from typing import Optional

from app.db.session import AsyncSessionLocal
from app.services.forecast_service import get_location_forecast

router = APIRouter(
    prefix="/forecast",
    tags=["Air Quality Forecast"],
)


def get_session_factory():
    """Overridable session factory for forecast location resolution."""
    return AsyncSessionLocal


@router.get("/")
async def get_air_quality_forecast(
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    hours: int = Query(24, ge=1, le=72),
    city: Optional[str] = Query(None),
    location_id: Optional[int] = Query(None, ge=1),
):
    """
    Get future air-quality predictions for a geographical location or `location_id`.
    Forecast outputs remain strictly separate from historical observations.
    """
    try:
        res = await get_location_forecast(
            latitude=latitude,
            longitude=longitude,
            location_id=location_id,
            hours=hours,
            city=city,
            session_factory=get_session_factory(),
        )
        if not res.get("data"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="no forecast data available for this location",
            )
        return res
    except HTTPException:
        raise
    except ValueError as e:
        msg = str(e)
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in msg.lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=msg)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to generate air quality forecast",
        )
