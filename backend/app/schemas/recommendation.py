from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class PurifierRecommendRequest(BaseModel):
    outdoor_pm25: float = Field(..., ge=0, le=1000)
    outdoor_pm10: Optional[float] = Field(None, ge=0, le=1200)
    outdoor_no2: Optional[float] = Field(None, ge=0, le=1000)
    room_area_sqft: float = Field(180.0, ge=40, le=3000)
    ceiling_height_ft: float = Field(9.5, ge=6, le=25)
    windows_open: bool = False
    windows_count: int = Field(1, ge=0, le=12)
    ventilation_type: str = Field("natural", pattern="^(natural|mechanical|mixed)$")
    occupants: int = Field(2, ge=0, le=25)
    cooking_inside: bool = False
    smoking_inside: bool = False
    safe_pm25_target: float = Field(60.0, ge=5, le=250)
    budget_tier: str = Field("any", pattern="^(any|budget|mid|premium)$")
    max_noise_db: Optional[int] = Field(None, ge=20, le=80)
    top_k: int = Field(4, ge=1, le=5)
