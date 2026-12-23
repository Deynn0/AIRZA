from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.decision.recommendation_engine import build_indoor_decision_plan
from app.schemas.recommendation import PurifierRecommendRequest

router = APIRouter(
    prefix="/purifier",
    tags=["Purifier Recommendations"],
)


@router.post("/recommend")
async def get_purifier_recommendations(payload: PurifierRecommendRequest):
    """
    Recommend and rank air purifiers (CADR, filter stack, operating schedule)
    using AIRZA's room sizing and recommendation engine.
    """
    try:
        result = build_indoor_decision_plan(**payload.model_dump())
        return {
            "success": True,
            "engine": "airza-purifier-recommender-v1",
            "data": result,
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Purifier recommendation failed: {exc}",
        )
