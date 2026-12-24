from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ExposureCalculateRequest(BaseModel):
    pm25: float = Field(..., ge=0.0, le=2000.0)
    pm10: float = Field(..., ge=0.0, le=3000.0)
    duration_minutes: float = Field(..., ge=0.0, le=1440.0)
    activity_level: Literal[
        "resting",
        "light",
        "moderate",
        "vigorous",
        "walking",
        "exercising",
        "sports",
        "other",
    ] = "walking"
    inhalation_rate_m3_per_hour: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    mask_efficiency: float = Field(default=0.0, ge=0.0, le=0.99)


class PollutantExposureOut(BaseModel):
    pollutant: str
    concentration: float
    duration_minutes: float
    concentration_time_exposure: float
    inhaled_mass_mg: Optional[float] = None


class ExposureCalculateResponse(BaseModel):
    success: bool = True
    engine: str = "airza-exposure-v1"
    activity_level: str
    effective_inhalation_rate_m3_per_hour: float
    mask_efficiency: float
    who_24h_pm25_guideline_ratio: float
    exposure_band: str
    pm25: PollutantExposureOut
    pm10: PollutantExposureOut
