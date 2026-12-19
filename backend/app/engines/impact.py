from dataclasses import dataclass
from typing import Optional
import math


@dataclass
class ImpactResult:
  pollutant:str
  baseline_exposure:float
  actual_exposure: float
  exposure_reduced: float
  reduction_percentage: float
  impact_status: str

def calculate_exposure_reduction(
    pollutant: str,
    baseline_exposure: float,
    actual_exposure: float,
) -> ImpactResult:
    """
    Calculate pollution exposure reduction.

    Both exposure values must use the same unit,
    preferably µg·h/m³.
    """

    values = [baseline_exposure, actual_exposure]

    if not all(math.isfinite(v) for v in values):
        raise ValueError("Exposure values must be finite.")

    if baseline_exposure < 0 or actual_exposure < 0:
        raise ValueError("Exposure cannot be negative.")

    # Calculate exposure reduction
    exposure_reduced = baseline_exposure - actual_exposure

    # Calculate percentage reduction
    if baseline_exposure > 0:
        reduction_percentage = (
            exposure_reduced / baseline_exposure
        ) * 100
    else:
        reduction_percentage = 0.0

    # Classify impact
    if exposure_reduced > 0:
        impact_status = "Positive"
    elif exposure_reduced < 0:
        impact_status = "Negative"
    else:
        impact_status = "No Change"

    return ImpactResult(
        pollutant=pollutant,
        baseline_exposure=round(baseline_exposure, 4),
        actual_exposure=round(actual_exposure, 4),
        exposure_reduced=round(exposure_reduced, 4),
        reduction_percentage=round(reduction_percentage, 2),
        impact_status=impact_status,
    )


def calculate_daily_impact(
    baseline_pm25: float,
    actual_pm25: float,
    baseline_pm10: float,
    actual_pm10: float,
) -> dict:
    """
    Calculate daily PM2.5 and PM10 exposure impact.
    """

    pm25_impact = calculate_exposure_reduction(
        pollutant="PM2.5",
        baseline_exposure=baseline_pm25,
        actual_exposure=actual_pm25,
    )

    pm10_impact = calculate_exposure_reduction(
        pollutant="PM10",
        baseline_exposure=baseline_pm10,
        actual_exposure=actual_pm10,
    )

    return {
        "PM2.5": pm25_impact,
        "PM10": pm10_impact,
    }


def calculate_cumulative_impact(
    daily_reductions: list[float],
) -> dict:
    """
    Calculate cumulative exposure reduction
    over multiple days.
    """

    if not all(
        math.isfinite(value) and value >= 0
        for value in daily_reductions
    ):
        raise ValueError(
            "Daily reductions must be finite and non-negative."
        )

    total_reduction = sum(daily_reductions)

    average_reduction = (
        total_reduction / len(daily_reductions)
        if daily_reductions
        else 0.0
    )

    return {
        "total_exposure_reduction": round(total_reduction, 4),
        "average_daily_reduction": round(average_reduction, 4),
        "days_tracked": len(daily_reductions),
    }


def calculate_impact_score(
    reduction_percentage: float,
) -> dict:
    """
    Convert exposure reduction percentage
    into an easy-to-understand impact category.

    This is an AIRZA engagement metric,
    not a medical or health score.
    """

    if not math.isfinite(reduction_percentage):
        raise ValueError("Reduction percentage must be finite.")

    if reduction_percentage >= 30:
        category = "Excellent"
    elif reduction_percentage >= 15:
        category = "Good"
    elif reduction_percentage > 0:
        category = "Moderate"
    elif reduction_percentage == 0:
        category = "No Improvement"
    else:
        category = "Exposure Increased"

    return {
        "impact_score": round(reduction_percentage, 2),
        "category": category,
    }
