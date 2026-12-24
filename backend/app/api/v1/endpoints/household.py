from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.household import Household
from app.models.user import User
from app.schemas.household import (
    HouseholdIntelligenceSummary,
    HouseholdOut,
    HouseholdResponse,
    HouseholdUpsertRequest,
)

router = APIRouter(
    prefix="/household",
    tags=["Household Intelligence"],
)


def _compute_intelligence(
    *,
    room_area: float,
    ceiling_height: float,
    occupants: int,
    windows_count: int,
    ventilation_type: str,
    has_purifier: bool,
    purifier_cadr: float | None,
    smoking_inside: bool,
    cooking_inside: bool,
) -> HouseholdIntelligenceSummary:
    # Convert sqft * ft to cubic meters (1 ft^3 = 0.0283168 m^3)
    volume_m3 = round(room_area * ceiling_height * 0.0283168, 2)
    # Target 4 air changes per hour (ACH) for polluted urban conditions
    recommended_cadr = round(volume_m3 * 4.0, 1)
    active_cadr = float(purifier_cadr or 0.0) if has_purifier else 0.0
    deficit = round(max(0.0, recommended_cadr - active_cadr), 1)

    score = 15
    risk_factors: list[str] = []
    recommendations: list[str] = []

    if not has_purifier or active_cadr <= 0:
        score += 30
        risk_factors.append("No active HEPA purifier configured")
        recommendations.append(
            f"Add a HEPA purifier rated at least {recommended_cadr:.0f} m³/h CADR for 4 ACH."
        )
    elif deficit > 40:
        score += 18
        risk_factors.append(f"Purifier CADR is {deficit:.0f} m³/h below 4 ACH target")
        recommendations.append(
            f"Increase purifier speed or add {deficit:.0f} m³/h supplementary CADR."
        )

    if smoking_inside:
        score += 30
        risk_factors.append("Indoor smoking significantly elevates fine particulates")
        recommendations.append("Eliminate indoor smoking or isolate with continuous high-CADR filtration.")

    if cooking_inside:
        score += 15
        risk_factors.append("Indoor cooking generates acute PM2.5/NO2 spikes")
        recommendations.append("Run exhaust hood or boost purifier during and 30 min after cooking.")

    if occupants >= 4:
        score += 10
        risk_factors.append(f"High occupancy ({occupants} occupants)")

    if ventilation_type == "natural" and windows_count == 0:
        score += 10
        risk_factors.append("Natural ventilation selected with 0 windows")

    score = min(100, score)
    if score >= 65:
        tier = "High Vulnerability"
    elif score >= 38:
        tier = "Moderate Vulnerability"
    else:
        tier = "Well Protected"

    if not recommendations:
        recommendations.append("Current filtration capacity and indoor controls meet 4 ACH targets.")

    return HouseholdIntelligenceSummary(
        room_volume_m3=volume_m3,
        recommended_cadr_m3_h=recommended_cadr,
        cadr_deficit_m3_h=deficit,
        vulnerability_score=score,
        risk_tier=tier,
        risk_factors=risk_factors,
        recommendations=recommendations,
    )


def _to_household_out(row: Household) -> HouseholdOut:
    return HouseholdOut(
        id=row.id,
        user_id=row.user_id,
        household_name=row.household_name,
        city=row.city,
        room_area=row.room_area,
        ceiling_height=row.ceiling_height,
        occupants=row.occupants,
        windows_count=row.windows_count,
        ventilation_type=row.ventilation_type,
        has_purifier=row.has_purifier,
        purifier_cadr=row.purifier_cadr,
        smoking_inside=row.smoking_inside,
        cooking_inside=row.cooking_inside,
        created_at=row.created_at,
    )


@router.get("", response_model=HouseholdResponse)
async def get_my_household(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch the authenticated user's persisted household profile and intelligence summary."""
    result = await db.execute(
        select(Household).where(Household.user_id == current_user.id)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return HouseholdResponse(household=None, intelligence=None)

    intel = _compute_intelligence(
        room_area=row.room_area,
        ceiling_height=row.ceiling_height,
        occupants=row.occupants,
        windows_count=row.windows_count,
        ventilation_type=row.ventilation_type,
        has_purifier=row.has_purifier,
        purifier_cadr=row.purifier_cadr,
        smoking_inside=row.smoking_inside,
        cooking_inside=row.cooking_inside,
    )
    return HouseholdResponse(household=_to_household_out(row), intelligence=intel)


@router.put("", response_model=HouseholdResponse)
async def upsert_my_household(
    payload: HouseholdUpsertRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create or update the authenticated user's household profile in PostgreSQL."""
    result = await db.execute(
        select(Household).where(Household.user_id == current_user.id)
    )
    row = result.scalar_one_or_none()

    if row is None:
        row = Household(user_id=current_user.id, **payload.model_dump())
        db.add(row)
    else:
        for field, value in payload.model_dump().items():
            setattr(row, field, value)

    try:
        await db.commit()
        await db.refresh(row)
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unable to save household profile: {exc}",
        )

    intel = _compute_intelligence(
        room_area=row.room_area,
        ceiling_height=row.ceiling_height,
        occupants=row.occupants,
        windows_count=row.windows_count,
        ventilation_type=row.ventilation_type,
        has_purifier=row.has_purifier,
        purifier_cadr=row.purifier_cadr,
        smoking_inside=row.smoking_inside,
        cooking_inside=row.cooking_inside,
    )
    return HouseholdResponse(household=_to_household_out(row), intelligence=intel)


@router.post("/analyze", response_model=HouseholdResponse)
async def analyze_household(payload: HouseholdUpsertRequest):
    """Analyze household vulnerability and CADR sizing without requiring authentication."""
    intel = _compute_intelligence(
        room_area=payload.room_area,
        ceiling_height=payload.ceiling_height,
        occupants=payload.occupants,
        windows_count=payload.windows_count,
        ventilation_type=payload.ventilation_type,
        has_purifier=payload.has_purifier,
        purifier_cadr=payload.purifier_cadr,
        smoking_inside=payload.smoking_inside,
        cooking_inside=payload.cooking_inside,
    )
    return HouseholdResponse(household=None, intelligence=intel)
