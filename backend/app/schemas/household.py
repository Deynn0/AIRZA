from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class HouseholdUpsertRequest(BaseModel):
    household_name: str = Field(default="My Home", min_length=1, max_length=100)
    city: str = Field(..., min_length=1, max_length=100)
    room_area: float = Field(..., ge=40.0, le=5000.0)
    ceiling_height: float = Field(default=10.0, ge=6.0, le=25.0)
    occupants: int = Field(..., ge=1, le=30)
    windows_count: int = Field(default=1, ge=0, le=30)
    ventilation_type: Literal["natural", "mechanical", "mixed"] = "natural"
    has_purifier: bool = False
    purifier_cadr: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    smoking_inside: bool = False
    cooking_inside: bool = True


class HouseholdOut(BaseModel):
    id: int
    user_id: int
    household_name: str
    city: str
    room_area: float
    ceiling_height: float
    occupants: int
    windows_count: int
    ventilation_type: str
    has_purifier: bool
    purifier_cadr: Optional[float] = None
    smoking_inside: bool
    cooking_inside: bool
    created_at: Optional[datetime] = None


class HouseholdIntelligenceSummary(BaseModel):
    room_volume_m3: float
    recommended_cadr_m3_h: float
    cadr_deficit_m3_h: float
    vulnerability_score: int
    risk_tier: str
    risk_factors: list[str]
    recommendations: list[str]


class HouseholdResponse(BaseModel):
    success: bool = True
    household: Optional[HouseholdOut] = None
    intelligence: Optional[HouseholdIntelligenceSummary] = None
