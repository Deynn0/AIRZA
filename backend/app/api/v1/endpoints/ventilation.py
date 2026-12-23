from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.engines.ventilation import simulate_indoor_air

router = APIRouter(
    prefix="/indoor",
    tags=["Indoor Air Simulation"],
)


class IndoorSimulateRequest(BaseModel):
    outdoor_pm25: float = Field(..., ge=0, le=1000)
    outdoor_pm10: Optional[float] = Field(None, ge=0, le=1200)
    room_area_sqft: float = Field(180.0, ge=40, le=3000)
    ceiling_height_ft: float = Field(9.5, ge=6, le=25)
    windows_open: bool = False
    windows_count: int = Field(1, ge=0, le=12)
    ventilation_type: str = Field("natural", pattern="^(natural|mechanical|mixed)$")
    purifier_cadr: float = Field(0.0, ge=0, le=1500)
    occupants: int = Field(2, ge=0, le=25)
    cooking_inside: bool = False
    smoking_inside: bool = False
    safe_pm25_target: float = Field(60.0, ge=5, le=250)
    duration_minutes: int = Field(60, ge=15, le=240)
    step_minutes: int = Field(5, ge=1, le=30)
    initial_indoor_pm25: Optional[float] = Field(None, ge=0, le=1000)


@router.post("/simulate")
async def run_indoor_simulation(payload: IndoorSimulateRequest):
    """
    Simulate indoor PM2.5, PM10, and NAQI trajectory using AIRZA's
    single-zone mass-balance calculation engine.
    """
    try:
        result = simulate_indoor_air(**payload.model_dump())
        return {
            "success": True,
            "engine": "airza-mass-balance-v1",
            "data": result.to_dict(),
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Indoor air simulation failed: {exc}",
        )
