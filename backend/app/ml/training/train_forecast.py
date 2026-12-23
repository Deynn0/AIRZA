from __future__ import annotations

from datetime import datetime
import math
from typing import Any, Optional

import numpy as np
from sklearn.linear_model import Ridge

MIN_FORECAST_TRAINING_ROWS = 72


def chronological_forecast_split(
    records: list[dict[str, Any]],
    train_ratio: float = 0.6,
    val_ratio: float = 0.2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Split time-ordered hourly observations strictly chronologically (no shuffling)."""
    ordered = sorted(records, key=lambda r: str(r.get("observed_at") or r.get("timestamp") or ""))
    n = len(ordered)
    if n < 10:
        return ordered, [], []
    train_end = max(1, int(n * train_ratio))
    val_end = max(train_end + 1, int(n * (train_ratio + val_ratio)))
    return ordered[:train_end], ordered[train_end:val_end], ordered[val_end:]


def _build_supervised_xy(
    hourly_rows: list[dict[str, Any]],
    *,
    target_pollutant: str = "pm25",
    horizon_hours: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Build causal feature matrix [current_val, lag1, lag3, delta_1h, hour_sin,
    hour_cos, temperature_2m, relative_humidity_2m, wind_speed_10m] and persistence baseline.
    """
    ordered = sorted(
        hourly_rows,
        key=lambda r: str(r.get("observed_at") or r.get("timestamp") or ""),
    )
    X_list: list[list[float]] = []
    y_list: list[float] = []
    baseline_list: list[float] = []

    for i in range(3, len(ordered) - horizon_hours):
        cur = ordered[i]
        nxt = ordered[i + horizon_hours]
        cur_val = cur.get(target_pollutant)
        lag1 = ordered[i - 1].get(target_pollutant)
        lag3 = ordered[i - 3].get(target_pollutant)
        target_val = nxt.get(target_pollutant)

        if cur_val is None or lag1 is None or lag3 is None or target_val is None:
            continue

        ts_raw = cur.get("observed_at") or cur.get("timestamp")
        try:
            dt = (
                ts_raw
                if isinstance(ts_raw, datetime)
                else datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            )
            hour_rad = (dt.hour / 24.0) * 2.0 * math.pi
        except Exception:
            hour_rad = 0.0

        temp = float(cur["temperature_2m"]) if cur.get("temperature_2m") is not None else 25.0
        rh = float(cur["relative_humidity_2m"]) if cur.get("relative_humidity_2m") is not None else 55.0
        wind = float(cur["wind_speed_10m"]) if cur.get("wind_speed_10m") is not None else 6.0

        c_f = float(cur_val)
        l1_f = float(lag1)
        l3_f = float(lag3)

        X_list.append(
            [
                c_f,
                l1_f,
                l3_f,
                c_f - l1_f,
                math.sin(hour_rad),
                math.cos(hour_rad),
                temp,
                rh,
                wind,
            ]
        )
        y_list.append(float(target_val))
        baseline_list.append(c_f)

    if not X_list:
        return np.empty((0, 9)), np.empty((0,)), np.empty((0,))
    return np.asarray(X_list, dtype=float), np.asarray(y_list, dtype=float), np.asarray(baseline_list, dtype=float)


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    err = y_true - y_pred
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    return {"mae": round(mae, 3), "rmse": round(rmse, 3)}


def evaluate_and_train_location_forecast_model(
    hourly_rows: list[dict[str, Any]],
    *,
    location_label: str = "unspecified",
    target_pollutant: str = "pm25",
    horizon_hours: int = 1,
) -> dict[str, Any]:
    """
    Chronologically train a lightweight Ridge forecast model on PostgreSQL
    historical observations + weather features ONLY when sufficient data exists
    (>= 72 hours) and compare it strictly against a persistence baseline on
    held-out test hours.
    """
    if len(hourly_rows) < MIN_FORECAST_TRAINING_ROWS:
        return {
            "status": "insufficient_historical_records",
            "location": location_label,
            "target_pollutant": target_pollutant,
            "horizon_hours": horizon_hours,
            "records_available": len(hourly_rows),
            "minimum_records_required": MIN_FORECAST_TRAINING_ROWS,
            "model_trained": False,
            "ml_outperforms_baseline": False,
            "message": (
                f"Need >= {MIN_FORECAST_TRAINING_ROWS} hourly historical rows (got {len(hourly_rows)}); "
                "rely on external Open-Meteo forecasts rather than training an underfit local model."
            ),
        }

    train_rows, val_rows, test_rows = chronological_forecast_split(hourly_rows)
    X_train, y_train, _ = _build_supervised_xy(
        train_rows, target_pollutant=target_pollutant, horizon_hours=horizon_hours
    )
    X_val, y_val, base_val = _build_supervised_xy(
        val_rows, target_pollutant=target_pollutant, horizon_hours=horizon_hours
    )
    X_test, y_test, base_test = _build_supervised_xy(
        test_rows, target_pollutant=target_pollutant, horizon_hours=horizon_hours
    )

    if len(X_train) < 20 or len(X_val) < 5 or len(X_test) < 5:
        return {
            "status": "insufficient_complete_pollutant_windows",
            "location": location_label,
            "target_pollutant": target_pollutant,
            "horizon_hours": horizon_hours,
            "records_available": len(hourly_rows),
            "model_trained": False,
            "ml_outperforms_baseline": False,
            "message": f"Insufficient non-missing {target_pollutant} sequences across chronological splits.",
        }

    # Select Ridge alpha on chronological validation split
    best_alpha = 1.0
    best_val_mae = float("inf")
    for alpha in (0.1, 1.0, 10.0, 50.0):
        cand = Ridge(alpha=alpha)
        cand.fit(X_train, y_train)
        pred_val = np.clip(cand.predict(X_val), 0.0, None)
        val_mae = float(np.mean(np.abs(y_val - pred_val)))
        if val_mae < best_val_mae:
            best_val_mae = val_mae
            best_alpha = alpha

    final_model = Ridge(alpha=best_alpha)
    final_model.fit(np.vstack([X_train, X_val]), np.concatenate([y_train, y_val]))
    test_pred = np.clip(final_model.predict(X_test), 0.0, None)

    ml_metrics = _regression_metrics(y_test, test_pred)
    baseline_metrics = _regression_metrics(y_test, base_test)
    skill_pct = (
        round(((baseline_metrics["mae"] - ml_metrics["mae"]) / baseline_metrics["mae"]) * 100.0, 2)
        if baseline_metrics["mae"] > 0
        else 0.0
    )

    return {
        "status": "evaluated",
        "location": location_label,
        "target_pollutant": target_pollutant,
        "horizon_hours": horizon_hours,
        "split_policy": "chronological_60_20_20",
        "sample_counts": {
            "train": int(len(X_train)),
            "validation": int(len(X_val)),
            "test": int(len(X_test)),
        },
        "selected_alpha": best_alpha,
        "model_trained": True,
        "model": final_model,
        "evaluation": {
            "ml_ridge": ml_metrics,
            "persistence_baseline": baseline_metrics,
            "mae_skill_improvement_pct": skill_pct,
        },
        "ml_outperforms_baseline": ml_metrics["mae"] < baseline_metrics["mae"],
        "recommendation": (
            "Local weather-lag Ridge model beats persistence baseline on holdout."
            if ml_metrics["mae"] < baseline_metrics["mae"]
            else "Persistence/external Open-Meteo baseline matches or outperforms Ridge; avoid unnecessary custom forecast model."
        ),
    }
