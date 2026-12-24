from __future__ import annotations

from pydantic import BaseModel, Field


class ImpactEvaluateRequest(BaseModel):
    baseline_pm25: float = Field(..., ge=0.0, le=2000.0)
    actual_pm25: float = Field(..., ge=0.0, le=2000.0)
    baseline_pm10: float = Field(..., ge=0.0, le=3000.0)
    actual_pm10: float = Field(..., ge=0.0, le=3000.0)
    daily_reductions: list[float] = Field(default_factory=list)


class PollutantImpactOut(BaseModel):
    pollutant: str
    baseline_exposure: float
    actual_exposure: float
    exposure_reduced: float
    reduction_percentage: float
    impact_status: str


class CumulativeImpactOut(BaseModel):
    total_exposure_reduction: float
    average_daily_reduction: float
    days_tracked: int


class ImpactScoreOut(BaseModel):
    impact_score: float
    category: str


class ImpactEvaluateResponse(BaseModel):
    success: bool = True
    pm25_impact: PollutantImpactOut
    pm10_impact: PollutantImpactOut
    cumulative_impact: CumulativeImpactOut
    impact_score: ImpactScoreOut
