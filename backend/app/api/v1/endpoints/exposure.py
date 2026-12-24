from __future__ import annotations

from dataclasses import asdict
from fastapi import APIRouter, HTTPException, status

from app.engines.exposure import calculate_personal_exposure
from app.schemas.exposure import (
    ExposureCalculateRequest,
    ExposureCalculateResponse,
    PollutantExposureOut,
)

router = APIRouter(
    prefix="/exposure",
    tags=["Personal Exposure"],
)

ACTIVITY_INHALATION_RATES: dict[str, float] = {
    "resting": 0.45,
    "light": 0.75,
    "moderate": 1.5,
    "vigorous": 2.7,
    "walking": 1.2,
    "exercising": 2.1,
    "sports": 2.7,
    "other": 0.75,
}


def _classify_exposure_band(pm25_dose: float) -> str:
    # WHO 24h PM2.5 guideline (15 ug/m3 * 24h = 360 ug*h/m3)
    if pm25_dose <= 90.0:
        return "Low"
    if pm25_dose <= 220.0:
        return "Moderate"
    if pm25_dose <= 360.0:
        return "Elevated"
    return "High"


@router.post("/calculate", response_model=ExposureCalculateResponse)
async def calculate_exposure_endpoint(payload: ExposureCalculateRequest):
    """
    Calculate personal PM2.5 and PM10 concentration-time exposure and estimated
    inhaled pollutant mass using AIRZA's exposure dose engine.
    """
    rate = (
        payload.inhalation_rate_m3_per_hour
        if payload.inhalation_rate_m3_per_hour is not None
        else ACTIVITY_INHALATION_RATES[payload.activity_level]
    )
    retention = 1.0 - payload.mask_efficiency
    effective_pm25 = round(payload.pm25 * retention, 3)
    effective_pm10 = round(payload.pm10 * retention, 3)

    try:
        res = calculate_personal_exposure(
            pm25=effective_pm25,
            pm10=effective_pm10,
            duration_minutes=payload.duration_minutes,
            inhalation_rate_m3_per_hour=rate,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    pm25_res = asdict(res["PM2.5"])
    pm10_res = asdict(res["PM10"])
    pm25_dose = float(pm25_res["concentration_time_exposure"])
    who_ratio = round(pm25_dose / 360.0, 3)

    return ExposureCalculateResponse(
        activity_level=payload.activity_level,
        effective_inhalation_rate_m3_per_hour=rate,
        mask_efficiency=payload.mask_efficiency,
        who_24h_pm25_guideline_ratio=who_ratio,
        exposure_band=_classify_exposure_band(pm25_dose),
        pm25=PollutantExposureOut(**pm25_res),
        pm10=PollutantExposureOut(**pm10_res),
    )
