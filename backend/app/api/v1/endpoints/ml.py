from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.services.location_ml_service import get_registered_model_status

logger = get_logger(__name__)

router = APIRouter(
    prefix="/ml",
    tags=["ML Registry & Applicability"],
)


def get_session_factory():
    return AsyncSessionLocal


@router.get(
    "/model-status",
    summary="Inspect registered ML models, evaluation metrics, and location applicability",
    responses={404: {"description": "Referenced location_id not found"}},
)
async def get_ml_model_status(
    city: Optional[str] = Query(None, max_length=120),
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    location_id: Optional[int] = Query(None, ge=1),
    pollutants: Optional[str] = Query(
        None, description="Comma-separated pollutants e.g. 'PM2.5,PM10,NO2'"
    ),
):
    pol_list = (
        [p.strip() for p in pollutants.split(",") if p.strip()]
        if pollutants
        else None
    )
    try:
        return await get_registered_model_status(
            city=city,
            latitude=latitude,
            longitude=longitude,
            location_id=location_id,
            pollutants=pol_list,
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
        logger.exception("Failed fetching ML model status: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve ML model status.",
        )
