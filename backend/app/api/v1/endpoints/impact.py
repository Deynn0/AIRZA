from __future__ import annotations

from dataclasses import asdict
from fastapi import APIRouter, HTTPException, status

from app.engines.impact import (
    calculate_cumulative_impact,
    calculate_daily_impact,
    calculate_impact_score,
)
from app.schemas.impact import (
    CumulativeImpactOut,
    ImpactEvaluateRequest,
    ImpactEvaluateResponse,
    ImpactScoreOut,
    PollutantImpactOut,
)

router = APIRouter(
    prefix="/impact",
    tags=["Impact Tracker"],
)


@router.post("/evaluate", response_model=ImpactEvaluateResponse)
async def evaluate_impact_endpoint(payload: ImpactEvaluateRequest):
    """
    Evaluate daily PM2.5/PM10 exposure reduction, cumulative reduction over
    tracked days, and AIRZA impact category.
    """
    try:
        daily = calculate_daily_impact(
            baseline_pm25=payload.baseline_pm25,
            actual_pm25=payload.actual_pm25,
            baseline_pm10=payload.baseline_pm10,
            actual_pm10=payload.actual_pm10,
        )
        pm25_dict = asdict(daily["PM2.5"])
        pm10_dict = asdict(daily["PM10"])

        reductions = list(payload.daily_reductions)
        if not reductions and pm25_dict["exposure_reduced"] >= 0:
            reductions = [float(pm25_dict["exposure_reduced"])]

        cumulative = calculate_cumulative_impact(reductions)
        score = calculate_impact_score(float(pm25_dict["reduction_percentage"]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    return ImpactEvaluateResponse(
        pm25_impact=PollutantImpactOut(**pm25_dict),
        pm10_impact=PollutantImpactOut(**pm10_dict),
        cumulative_impact=CumulativeImpactOut(**cumulative),
        impact_score=ImpactScoreOut(**score),
    )
