from __future__ import annotations

from typing import Optional
from app.engines.purifier import recommend_purifiers
from app.engines.ventilation import simulate_indoor_air


def build_indoor_decision_plan(
    outdoor_pm25: float,
    outdoor_pm10: Optional[float] = None,
    outdoor_no2: Optional[float] = None,
    room_area_sqft: float = 180.0,
    ceiling_height_ft: float = 9.5,
    windows_open: bool = False,
    windows_count: int = 1,
    ventilation_type: str = "natural",
    occupants: int = 2,
    cooking_inside: bool = False,
    smoking_inside: bool = False,
    safe_pm25_target: float = 60.0,
    budget_tier: str = "any",
    max_noise_db: Optional[int] = None,
    top_k: int = 4,
) -> dict:
    """Coordinate purifier recommendations and baseline vs mitigated room simulation."""
    purifier_plan = recommend_purifiers(
        outdoor_pm25=outdoor_pm25,
        outdoor_pm10=outdoor_pm10,
        outdoor_no2=outdoor_no2,
        room_area_sqft=room_area_sqft,
        ceiling_height_ft=ceiling_height_ft,
        windows_open=windows_open,
        windows_count=windows_count,
        ventilation_type=ventilation_type,
        occupants=occupants,
        cooking_inside=cooking_inside,
        smoking_inside=smoking_inside,
        safe_pm25_target=safe_pm25_target,
        budget_tier=budget_tier,
        max_noise_db=max_noise_db,
        top_k=top_k,
    )

    baseline = simulate_indoor_air(
        outdoor_pm25=outdoor_pm25,
        outdoor_pm10=outdoor_pm10,
        room_area_sqft=room_area_sqft,
        ceiling_height_ft=ceiling_height_ft,
        windows_open=windows_open,
        windows_count=windows_count,
        ventilation_type=ventilation_type,
        purifier_cadr=0.0,
        occupants=occupants,
        cooking_inside=cooking_inside,
        smoking_inside=smoking_inside,
        safe_pm25_target=safe_pm25_target,
    )

    return {
        **purifier_plan,
        "baseline_no_purifier_pm25": baseline.final_pm25,
    }
