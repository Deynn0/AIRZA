from __future__ import annotations

from typing import Any, Optional

from app.ml.training.train_forecast import evaluate_and_train_location_forecast_model


def evaluate_external_forecast_sufficiency(
    external_forecast: list[dict[str, Any]],
    *,
    historical_hourly_count: int = 0,
) -> dict[str, Any]:
    """
    Assess whether external Open-Meteo forecasts already cover PM2.5 and PM10
    before training any supplemental ML forecasting model.
    """
    if not external_forecast:
        return {
            "external_sufficient": False,
            "reason": "External forecast feed returned 0 hourly rows.",
            "pm25_available": False,
            "pm10_available": False,
            "historical_hourly_count": historical_hourly_count,
        }

    pm25_hits = sum(
        1 for item in external_forecast if (item.get("pollutants") or {}).get("pm25") is not None
    )
    pm10_hits = sum(
        1 for item in external_forecast if (item.get("pollutants") or {}).get("pm10") is not None
    )
    sufficient = pm25_hits >= max(1, len(external_forecast) // 2)

    return {
        "external_sufficient": sufficient,
        "forecast_hours_evaluated": len(external_forecast),
        "pm25_available": pm25_hits > 0,
        "pm10_available": pm10_hits > 0,
        "historical_hourly_count": historical_hourly_count,
        "reason": (
            "External Open-Meteo forecast provides continuous hourly PM2.5/PM10 predictions; no separate per-locality model needed unless local bias calibration is requested."
            if sufficient
            else "External forecast missing particulate coverage; local ML evaluation recommended when >= 72 historical hours exist."
        ),
    }


def evaluate_historical_forecast_baseline(
    historical_rows: list[dict[str, Any]],
    *,
    location_label: str,
    target_pollutant: str = "pm25",
    horizon_hours: int = 1,
) -> dict[str, Any]:
    """
    Run clean baseline vs Ridge ML evaluation without persisting speculative models
    when historical depth or baseline gain is insufficient.
    """
    res = evaluate_and_train_location_forecast_model(
        historical_rows,
        location_label=location_label,
        target_pollutant=target_pollutant,
        horizon_hours=horizon_hours,
    )
    res.pop("model", None)
    return res
