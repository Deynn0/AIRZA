from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import math
from typing import Any, Optional, Sequence
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler

FEATURE_GROUPS: dict[str, list[str]] = {
    "pollutants": [
        "pm25",
        "pm10",
        "pm_ratio",
        "no2",
        "o3",
        "co_mg",
        "so2",
    ],
    "temporal_causal": [
        "pm25_delta_1h",
        "pm25_roll_zscore_24h",
        "hour_sin",
        "hour_cos",
    ],
    "weather_thermo": [
        "temperature_c",
        "relative_humidity_pct",
    ],
    "weather_wind": [
        "wind_speed_kmh",
        "wind_dir_sin",
        "wind_dir_cos",
    ],
    "weather_synoptic": [
        "surface_pressure_hpa",
        "precipitation_mm",
    ],
}

DEFAULT_FEATURE_GROUPS: tuple[str, ...] = (
    "pollutants",
    "temporal_causal",
    "weather_thermo",
    "weather_wind",
    "weather_synoptic",
)


@dataclass(frozen=True)
class FeatureConfig:
    enabled_groups: tuple[str, ...] = DEFAULT_FEATURE_GROUPS
    timezone: str = "Asia/Kolkata"
    max_delta_gap_minutes: int = 90
    rolling_window_hours: int = 24
    min_rolling_points: int = 3

    def __post_init__(self) -> None:
        invalid = [g for g in self.enabled_groups if g not in FEATURE_GROUPS]
        if invalid:
            raise ValueError(f"Unknown feature group(s): {invalid}")
        if not self.enabled_groups:
            raise ValueError("At least one feature group must be enabled.")

    @property
    def feature_columns(self) -> list[str]:
        cols: list[str] = []
        for group in self.enabled_groups:
            cols.extend(FEATURE_GROUPS[group])
        return cols

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["enabled_groups"] = list(self.enabled_groups)
        data["feature_columns"] = self.feature_columns
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FeatureConfig":
        return cls(
            enabled_groups=tuple(data.get("enabled_groups", DEFAULT_FEATURE_GROUPS)),
            timezone=str(data.get("timezone", "Asia/Kolkata")),
            max_delta_gap_minutes=int(data.get("max_delta_gap_minutes", 90)),
            rolling_window_hours=int(data.get("rolling_window_hours", 24)),
            min_rolling_points=int(data.get("min_rolling_points", 3)),
        )


# Default full column list for callers inspecting default schema
FEATURE_COLUMNS: list[str] = FeatureConfig().feature_columns


def _parse_datetime(
    time_value: Any,
    tz_name: str,
) -> Optional[datetime]:
    if time_value is None or time_value == "":
        return None
    text = str(time_value).strip()
    if not text:
        return None
    target_tz = ZoneInfo(tz_name)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.replace(tzinfo=target_tz) if dt.tzinfo is None else dt.astimezone(target_tz)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=target_tz)
        except ValueError:
            continue
    return None


def _parse_hour_fallback(rec: dict[str, Any], dt: Optional[datetime], fallback_idx: int) -> int:
    if dt is not None:
        return dt.hour
    hour_val = rec.get("hour")
    if isinstance(hour_val, (int, float)) and math.isfinite(float(hour_val)):
        return int(hour_val) % 24
    ts = rec.get("time")
    if isinstance(ts, str) and ":" in ts:
        try:
            return int(ts.split(":")[0]) % 24
        except ValueError:
            pass
    return fallback_idx % 24


def _to_nan_float(val: Any) -> float:
    if val is None or val == "":
        return float("nan")
    try:
        parsed = float(val)
        return parsed if math.isfinite(parsed) else float("nan")
    except (ValueError, TypeError):
        return float("nan")


def _extract_co_mg(rec: dict[str, Any]) -> float:
    if rec.get("co_mg") not in (None, ""):
        val = _to_nan_float(rec.get("co_mg"))
        return val if math.isnan(val) or val >= 0 else float("nan")

    raw_ug = rec.get("carbon_monoxide")
    if raw_ug not in (None, ""):
        val = _to_nan_float(raw_ug)
        if math.isnan(val) or val < 0:
            return float("nan")
        return val / 1000.0

    raw_co = rec.get("CO")
    if raw_co not in (None, ""):
        val = _to_nan_float(raw_co)
        if math.isnan(val) or val < 0:
            return float("nan")
        unit = str(rec.get("CO_unit") or "").strip().lower()
        if unit in {"mg/m³", "mg/m3"}:
            return val
        if unit == "ppm":
            return val * 1.145
        # µg/m³ (e.g., Open-Meteo / OpenAQ µg/m³)
        if unit in {"µg/m³", "μg/m³", "ug/m3", "ug/m³"}:
            return val / 1000.0
        # If no unit metadata was supplied, treat > 25 as µg/m³
        return val / 1000.0 if val > 25.0 else val

    return float("nan")


def _extract_wind_speed_kmh(rec: dict[str, Any]) -> float:
    raw = rec.get("wind_speed_kmh", rec.get("wind_speed_10m"))
    val = _to_nan_float(raw)
    if math.isnan(val) or val < 0:
        return float("nan")
    unit = str(rec.get("wind_speed_10m_unit") or "").strip().lower()
    if unit in {"m/s", "mps"}:
        return val * 3.6
    return val


def extract_feature_matrix(
    records: list[dict[str, Any]],
    config: Optional[FeatureConfig] = None,
) -> tuple[np.ndarray, list[dict[str, float]]]:
    """
    Extract strictly causal, unit-consistent feature matrix for Isolation Forest
    training and inference WITHOUT fabricating missing pollution or weather values.

    - Groups by `station_id` and sorts chronologically by timestamp before computing
      `pm25_delta_1h` and `pm25_roll_zscore_24h` (using ONLY past points `ts_prev < ts_curr`).
    - Maps computed rows back to the exact input `records` order.
    - Missing values remain `np.nan` so the training-fit `AnomalyFeatureTransformer`
      handles imputation identically across training and inference.
    """
    cfg = config or FeatureConfig()
    cols = cfg.feature_columns

    if not records:
        return np.empty((0, len(cols)), dtype=float), []

    # Group row indices by station_id and sort each station chronologically
    station_groups: dict[str, list[tuple[int, Optional[datetime]]]] = defaultdict(list)
    for idx, rec in enumerate(records):
        sid = str(rec.get("station_id") or "__default__")
        dt = _parse_datetime(rec.get("timestamp") or rec.get("time"), cfg.timezone)
        station_groups[sid].append((idx, dt))

    computed_by_idx: list[dict[str, float]] = [{} for _ in range(len(records))]
    max_gap_sec = cfg.max_delta_gap_minutes * 60.0
    roll_window_sec = cfg.rolling_window_hours * 3600.0

    for sid, items in station_groups.items():
        # Preserve original relative order if timestamps are absent, otherwise sort chronologically
        items_sorted = sorted(
            items,
            key=lambda pair: (
                pair[1].astimezone(timezone.utc).timestamp() if pair[1] is not None else float(pair[0]),
                pair[0],
            ),
        )

        # History buffer of (epoch_seconds, pm25_value) for strictly causal rolling stats
        history: list[tuple[float, float]] = []

        for seq_pos, (orig_idx, dt) in enumerate(items_sorted):
            rec = records[orig_idx]

            pm25 = _to_nan_float(rec.get("pm25", rec.get("PM2.5")))
            if not math.isnan(pm25) and pm25 < 0:
                pm25 = float("nan")

            pm10 = _to_nan_float(rec.get("pm10", rec.get("PM10")))
            if not math.isnan(pm10) and pm10 < 0:
                pm10 = float("nan")

            if not math.isnan(pm25) and not math.isnan(pm10):
                pm_ratio = min(1.5, pm25 / max(pm10, 5.0))
            else:
                pm_ratio = float("nan")

            no2 = _to_nan_float(rec.get("no2", rec.get("NO2", rec.get("nitrogen_dioxide"))))
            if not math.isnan(no2) and no2 < 0:
                no2 = float("nan")

            o3 = _to_nan_float(rec.get("o3", rec.get("O3", rec.get("ozone"))))
            if not math.isnan(o3) and o3 < 0:
                o3 = float("nan")

            co_mg = _extract_co_mg(rec)

            so2 = _to_nan_float(rec.get("so2", rec.get("SO2", rec.get("sulphur_dioxide"))))
            if not math.isnan(so2) and so2 < 0:
                so2 = float("nan")

            # Causal timestamp epoch (or synthetic 1h step if caller provided only hour/order)
            curr_epoch = (
                dt.astimezone(timezone.utc).timestamp()
                if dt is not None
                else float(seq_pos * 3600)
            )

            # Strictly causal 1-hour delta & trailing 24h z-score (past points only)
            pm25_delta_1h = float("nan")
            pm25_roll_zscore_24h = float("nan")

            # Evict points older than rolling_window_hours
            cutoff = curr_epoch - roll_window_sec
            valid_past = [(t, v) for (t, v) in history if cutoff <= t < curr_epoch]

            if not math.isnan(pm25):
                if valid_past:
                    prev_t, prev_v = valid_past[-1]
                    if 0.0 < (curr_epoch - prev_t) <= max_gap_sec:
                        pm25_delta_1h = pm25 - prev_v

                if len(valid_past) >= cfg.min_rolling_points:
                    past_vals = [v for _, v in valid_past]
                    mean_past = float(np.mean(past_vals))
                    std_past = max(float(np.std(past_vals)), 5.0)
                    pm25_roll_zscore_24h = (pm25 - mean_past) / std_past

                history.append((curr_epoch, pm25))
                # Trim old history
                history = [(t, v) for (t, v) in history if t >= cutoff]

            hour = _parse_hour_fallback(rec, dt, orig_idx)
            angle = (2.0 * math.pi * hour) / 24.0
            hour_sin = math.sin(angle)
            hour_cos = math.cos(angle)

            # Weather features (missing remains NaN — never fabricated)
            temp_c = _to_nan_float(rec.get("temperature_c", rec.get("temperature_2m")))
            rh_pct = _to_nan_float(rec.get("relative_humidity_pct", rec.get("relative_humidity_2m")))
            if not math.isnan(rh_pct) and (rh_pct < 0 or rh_pct > 100):
                rh_pct = float("nan")

            wind_kmh = _extract_wind_speed_kmh(rec)
            wind_deg = _to_nan_float(rec.get("wind_direction_deg", rec.get("wind_direction_10m")))
            if not math.isnan(wind_deg) and 0.0 <= wind_deg <= 360.0:
                w_rad = math.radians(wind_deg)
                wind_dir_sin = math.sin(w_rad)
                wind_dir_cos = math.cos(w_rad)
            else:
                wind_dir_sin = float("nan")
                wind_dir_cos = float("nan")

            pressure_hpa = _to_nan_float(rec.get("surface_pressure_hpa", rec.get("surface_pressure")))
            if not math.isnan(pressure_hpa) and (pressure_hpa < 800 or pressure_hpa > 1100):
                pressure_hpa = float("nan")

            precip_mm = _to_nan_float(rec.get("precipitation_mm", rec.get("precipitation")))
            if not math.isnan(precip_mm) and precip_mm < 0:
                precip_mm = float("nan")

            computed_by_idx[orig_idx] = {
                "pm25": pm25,
                "pm10": pm10,
                "pm_ratio": pm_ratio,
                "no2": no2,
                "o3": o3,
                "co_mg": co_mg,
                "so2": so2,
                "pm25_delta_1h": pm25_delta_1h,
                "pm25_roll_zscore_24h": pm25_roll_zscore_24h,
                "hour_sin": hour_sin,
                "hour_cos": hour_cos,
                "temperature_c": temp_c,
                "relative_humidity_pct": rh_pct,
                "wind_speed_kmh": wind_kmh,
                "wind_dir_sin": wind_dir_sin,
                "wind_dir_cos": wind_dir_cos,
                "surface_pressure_hpa": pressure_hpa,
                "precipitation_mm": precip_mm,
            }

    matrix = np.asarray(
        [[computed_by_idx[i][col] for col in cols] for i in range(len(records))],
        dtype=float,
    )
    return matrix, computed_by_idx


class AnomalyFeatureTransformer:
    """
    Training-fit imputer + RobustScaler pipeline ensuring identical missing-value
    handling and scaling across training and inference.
    """

    def __init__(self, feature_columns: Sequence[str]) -> None:
        self.feature_columns = list(feature_columns)
        self.imputer = SimpleImputer(strategy="median")
        self.scaler = RobustScaler()
        self.medians_: dict[str, float] = {}
        self.iqr_: dict[str, float] = {}

    def fit(self, X: np.ndarray) -> "AnomalyFeatureTransformer":
        if X.shape[1] != len(self.feature_columns):
            raise ValueError(
                f"Expected {len(self.feature_columns)} columns, got {X.shape[1]}"
            )
        X_imp = self.imputer.fit_transform(X)
        self.scaler.fit(X_imp)
        self.medians_ = {
            col: round(float(val), 4)
            for col, val in zip(self.feature_columns, self.imputer.statistics_)
        }
        self.iqr_ = {
            col: round(float(val), 4)
            for col, val in zip(self.feature_columns, self.scaler.scale_)
        }
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if X.shape[1] != len(self.feature_columns):
            raise ValueError(
                f"Feature column mismatch: expected {len(self.feature_columns)} "
                f"({self.feature_columns}), got {X.shape[1]}"
            )
        X_imp = self.imputer.transform(X)
        return self.scaler.transform(X_imp)

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        return self.fit(X).transform(X)
