from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, status

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.schemas.ingestion import HistoricalIngestionRequest, IngestionJobResponse
from app.services.historical_ingestion_service import (
    get_historical_ingestion_status,
    resume_historical_ingestion,
    start_historical_ingestion,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/ingestion",
    tags=["Historical Ingestion"],
)


def get_session_factory():
    """Overridable session factory dependency for background ingestion tests."""
    return AsyncSessionLocal


@router.post(
    "/historical",
    response_model=IngestionJobResponse,
    summary="Trigger location-based historical pollution & weather ingestion",
    responses={
        200: {"description": "Synchronous ingestion completed"},
        202: {"description": "Asynchronous background ingestion job queued"},
        404: {"description": "Referenced location_id not found"},
        422: {"description": "Invalid request parameters"},
    },
)
async def trigger_historical_ingestion(
    payload: HistoricalIngestionRequest,
    background_tasks: BackgroundTasks,
    response: Response,
):
    """
    Start a location-based historical ingestion job (background by default).
    Discovers nearby stations via Phase 2, fetches OpenAQ / CPCB / Open-Meteo
    history with retry & rate limits, normalizes to UTC/canonical units, and
    persists idempotently to PostgreSQL.
    """
    try:
        result = await start_historical_ingestion(
            location_id=payload.location_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            location_name=payload.location_name,
            city=payload.city,
            state=payload.state,
            start_date=payload.start_date.isoformat(),
            end_date=payload.end_date.isoformat(),
            pollutants=payload.pollutants,
            sources=payload.sources,
            radius_km=payload.radius_km,
            max_stations=payload.max_stations,
            run_in_background=payload.run_in_background,
            background_scheduler=background_tasks.add_task if payload.run_in_background else None,
            session_factory=get_session_factory(),
        )
        if payload.run_in_background:
            response.status_code = status.HTTP_202_ACCEPTED
        return result
    except ValueError as exc:
        msg = str(exc)
        code = status.HTTP_404_NOT_FOUND if "not found" in msg.lower() else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(status_code=code, detail=msg)
    except Exception as exc:
        logger.exception("Failed to start historical ingestion job: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to start historical ingestion job.",
        )


@router.get(
    "/jobs/{job_id}",
    response_model=IngestionJobResponse,
    summary="Check status and coverage report of a historical ingestion job",
    responses={404: {"description": "Ingestion job not found"}},
)
@router.get(
    "/{job_id}",
    response_model=IngestionJobResponse,
    summary="Check status and coverage report of an ingestion job",
    responses={404: {"description": "Ingestion job not found"}},
)
async def get_ingestion_job_status(job_id: str):
    result = await get_historical_ingestion_status(
        job_id=job_id,
        session_factory=get_session_factory(),
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ingestion job '{job_id}' was not found.",
        )
    return result


@router.post(
    "/jobs/{job_id}/resume",
    response_model=IngestionJobResponse,
    summary="Resume an interrupted, partial, or failed historical ingestion job",
    responses={404: {"description": "Ingestion job not found"}},
)
async def resume_ingestion_job(
    job_id: str,
    run_in_background: bool = False,
):
    result = await resume_historical_ingestion(
        job_id=job_id,
        run_in_background=run_in_background,
        session_factory=get_session_factory(),
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ingestion job '{job_id}' was not found.",
        )
    return result
