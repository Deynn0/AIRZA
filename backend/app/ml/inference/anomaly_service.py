from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import threading
from typing import Any, Optional
import numpy as np

from app.core.config import settings
from app.core.logging import get_logger
from app.db.anomaly_repository import save_anomaly_detections
from app.ml.features import FeatureConfig, extract_feature_matrix
from app.ml.model_registry import (
    ANOMALY_ARTIFACT_PATH,
    ModelArtifactUnavailableError,
    load_anomaly_bundle,
)

logger = get_logger(__name__)

VALID_POLLUTANT_KEYS = (
    "pm25",
    "PM2.5",
    "pm10",
    "PM10",
    "no2",
    "NO2",
    "nitrogen_dioxide",
    "o3",
    "O3",
    "ozone",
    "co_mg",
    "CO",
    "carbon_monoxide",
    "so2",
    "SO2",
    "sulphur_dioxide",
)


class AnomalyDetectionService:
    """
    Detects unusual air quality patterns using a trained unsupervised Isolation Forest
    and weather-aware causal feature pipeline identical to training.

    Never automatically classifies a detected anomaly as a confirmed pollution incident.
    """

    def __init__(
        self,
        anomaly_log_path: Optional[Path] = None,
        artifact_path: Optional[Path] = None,
    ) -> None:
        self._bundle: Optional[dict[str, Any]] = None
        self._lock = threading.Lock()
        self._artifact_path = artifact_path
        self._anomaly_log_path = anomaly_log_path or (
            settings.detected_anomalies_dir / "detected_anomalies.jsonl"
        )

    def preload(self) -> bool:
        """
        Preload the trained artifact during application startup without
        raising if the artifact has not been trained yet.
        """
        try:
            self._load_bundle()
            return True
        except ModelArtifactUnavailableError as exc:
            logger.warning("Preload skipped: %s", exc)
            return False

    def reload(self) -> dict[str, Any]:
        with self._lock:
            self._bundle = None
        return self._load_bundle()

    def _load_bundle(self) -> dict[str, Any]:
        if self._bundle is not None:
            return self._bundle

        with self._lock:
            if self._bundle is not None:
                return self._bundle
            target = self._artifact_path or ANOMALY_ARTIFACT_PATH
            self._bundle = load_anomaly_bundle(target)
            logger.info("Loaded Isolation Forest bundle into memory cache.")
            return self._bundle

    @staticmethod
    def _validate_records(records: list[dict[str, Any]]) -> None:
        """Reject invalid negative/non-finite readings or rows with zero pollutants."""
        for idx, rec in enumerate(records):
            has_valid_pollutant = False
            for key in VALID_POLLUTANT_KEYS:
                val = rec.get(key)
                if val is None or val == "":
                    continue
                try:
                    num = float(val)
                except (ValueError, TypeError) as exc:
                    raise ValueError(
                        f"Record {idx} has non-numeric pollutant '{key}': {val!r}"
                    ) from exc
                if not math.isfinite(num) or num < 0.0:
                    raise ValueError(
                        f"Record {idx} has invalid pollutant '{key}': {val!r} (must be finite and >= 0)"
                    )
                has_valid_pollutant = True

            if not has_valid_pollutant:
                raise ValueError(
                    f"Record {idx} contains no valid pollutant readings."
                )

            for wkey, lo, hi in (
                ("temperature_2m", -30.0, 60.0),
                ("temperature_c", -30.0, 60.0),
                ("relative_humidity_2m", 0.0, 100.0),
                ("relative_humidity_pct", 0.0, 100.0),
                ("wind_speed_10m", 0.0, 250.0),
                ("wind_speed_kmh", 0.0, 250.0),
                ("wind_direction_10m", 0.0, 360.0),
                ("surface_pressure", 800.0, 1100.0),
                ("precipitation", 0.0, 500.0),
            ):
                wval = rec.get(wkey)
                if wval is None or wval == "":
                    continue
                try:
                    wnum = float(wval)
                except (ValueError, TypeError) as exc:
                    raise ValueError(
                        f"Record {idx} has non-numeric weather field '{wkey}': {wval!r}"
                    ) from exc
                if not math.isfinite(wnum) or wnum < lo or wnum > hi:
                    raise ValueError(
                        f"Record {idx} has out-of-range weather '{wkey}': {wnum} (expected [{lo}, {hi}])"
                    )

    @staticmethod
    def _explain_drivers(
        parsed: dict[str, float],
        z_row: np.ndarray,
        feature_columns: list[str],
    ) -> list[str]:
        col_idx = {col: idx for idx, col in enumerate(feature_columns)}

        def _z(col: str) -> float:
            idx = col_idx.get(col)
            return float(z_row[idx]) if idx is not None else 0.0

        def _val(col: str) -> float:
            return parsed.get(col, float("nan"))

        drivers: list[str] = []
        pm25 = _val("pm25")
        pm10 = _val("pm10")
        pm_ratio = _val("pm_ratio")
        no2 = _val("no2")
        o3 = _val("o3")
        co_mg = _val("co_mg")
        delta = _val("pm25_delta_1h")
        z_local = _val("pm25_roll_zscore_24h")
        wind_kmh = _val("wind_speed_kmh")
        rh_pct = _val("relative_humidity_pct")
        precip = _val("precipitation_mm")

        if not math.isnan(pm25) and not math.isnan(pm10) and pm25 > pm10 * 1.15 and pm25 >= 25:
            drivers.append(
                f"Physically inconsistent PM2.5 ({round(pm25)}) > PM10 ({round(pm10)}) reading"
            )
        if not math.isnan(pm25) and (pm25 >= 120 or _z("pm25") >= 2.2):
            drivers.append(f"Elevated fine particulate load (PM2.5 {round(pm25)} µg/m³)")
        if not math.isnan(delta) and (abs(delta) >= 25 or abs(_z("pm25_delta_1h")) >= 2.5):
            direction = "surge" if delta > 0 else "drop"
            drivers.append(f"Abrupt 1h PM2.5 {direction} ({delta:+.0f} µg/m³)")
        if not math.isnan(z_local) and z_local >= 2.0:
            drivers.append("Sharp spike relative to trailing 24-hour baseline")
        if not math.isnan(pm_ratio) and 0.85 <= pm_ratio <= 1.05:
            drivers.append(
                f"Smoke-dominated PM2.5/PM10 ratio ({pm_ratio:.2f}; combustion signature)"
            )
        elif not math.isnan(pm_ratio) and not math.isnan(pm10) and pm_ratio <= 0.25 and pm10 >= 120:
            drivers.append(
                f"Coarse dust surge (PM10 {round(pm10)} µg/m³, ratio {pm_ratio:.2f})"
            )
        if not math.isnan(no2) and (no2 >= 85 or _z("no2") >= 2.4):
            drivers.append(f"High traffic/exhaust NO2 ({round(no2)} µg/m³)")
        if not math.isnan(co_mg) and (co_mg >= 2.0 or _z("co_mg") >= 2.5):
            drivers.append(f"Elevated carbon monoxide ({co_mg:.2f} mg/m³)")
        if not math.isnan(o3) and (o3 >= 165 or _z("o3") >= 2.4):
            drivers.append(f"Photochemical ozone surge (O3 {round(o3)} µg/m³)")

        if not math.isnan(wind_kmh) and not math.isnan(pm25):
            if wind_kmh < 4.0 and pm25 >= 75:
                drivers.append(f"Calm wind stagnation ({wind_kmh:.1f} km/h) limiting dispersion")
            elif wind_kmh >= 12.0 and pm25 >= 95:
                drivers.append(
                    f"Elevated PM2.5 ({round(pm25)} µg/m³) despite strong wind ({wind_kmh:.1f} km/h)"
                )
        if not math.isnan(rh_pct) and rh_pct >= 82 and not math.isnan(pm25) and pm25 >= 70:
            drivers.append(f"High humidity ({round(rh_pct)}%) promoting secondary haze")
        if not math.isnan(precip) and precip >= 2.0:
            drivers.append(f"Active rainfall ({precip:.1f} mm) altering ambient particulate levels")

        if not drivers:
            drivers.append("Multi-pollutant and weather profile diverges from expected baseline")

        return drivers[:3]

    @staticmethod
    def _classify_score(
        score: float,
        raw_pred: int,
        anomaly_threshold: Optional[float] = None,
        watch_threshold: Optional[float] = None,
    ) -> tuple[bool, str]:
        anom_cut = (
            settings.anomaly_score_threshold
            if anomaly_threshold is None
            else anomaly_threshold
        )
        watch_cut = (
            settings.anomaly_watch_threshold
            if watch_threshold is None
            else watch_threshold
        )
        if raw_pred == -1 or score < anom_cut:
            return True, "Anomaly"
        if score < watch_cut:
            return False, "Watch"
        return False, "Normal"

    @staticmethod
    def _categorize_anomaly(
        risk_level: str,
        parsed: dict[str, float],
        consecutive_identical_pm25: bool = False,
    ) -> tuple[str, str]:
        """
        Distinguish between:
          - unusual_pollution_reading
          - possible_sensor_malfunction
          - unverified_unusual_observation
        Never classifies any observation as a confirmed pollution incident.
        """
        if risk_level == "Normal":
            return "normal", "Normal observation"

        pm25 = parsed.get("pm25", float("nan"))
        pm10 = parsed.get("pm10", float("nan"))
        no2 = parsed.get("no2", float("nan"))
        co_mg = parsed.get("co_mg", float("nan"))
        so2 = parsed.get("so2", float("nan"))
        delta = parsed.get("pm25_delta_1h", float("nan"))

        # Check physical inconsistency / sensor malfunction indicators
        if (
            not math.isnan(pm25)
            and not math.isnan(pm10)
            and pm25 >= 25.0
            and pm25 > pm10 * 1.15
        ):
            return (
                "possible_sensor_malfunction",
                "Possible sensor malfunction (unverified)",
            )

        if consecutive_identical_pm25 and not math.isnan(pm25) and pm25 >= 100.0:
            return (
                "possible_sensor_malfunction",
                "Possible sensor malfunction (unverified)",
            )

        co_pollutants_flat = (
            (math.isnan(no2) or no2 < 18.0)
            and (math.isnan(co_mg) or co_mg < 0.45)
            and (math.isnan(so2) or so2 < 8.0)
        )
        if not math.isnan(pm25) and pm25 >= 350.0 and co_pollutants_flat:
            return (
                "possible_sensor_malfunction",
                "Possible sensor malfunction (unverified)",
            )
        if not math.isnan(delta) and abs(delta) >= 250.0 and co_pollutants_flat:
            return (
                "possible_sensor_malfunction",
                "Possible sensor malfunction (unverified)",
            )

        if risk_level == "Watch":
            return (
                "unverified_unusual_observation",
                "Unverified unusual observation",
            )

        # Count how many pollutant channels show coherent elevation
        elevated_channels = 0
        if not math.isnan(pm25) and pm25 >= 75.0:
            elevated_channels += 1
        if not math.isnan(pm10) and pm10 >= 120.0:
            elevated_channels += 1
        if not math.isnan(no2) and no2 >= 50.0:
            elevated_channels += 1
        if not math.isnan(co_mg) and co_mg >= 1.2:
            elevated_channels += 1
        if not math.isnan(so2) and so2 >= 25.0:
            elevated_channels += 1

        if elevated_channels >= 2:
            return (
                "unusual_pollution_reading",
                "Unusual pollution reading (unverified)",
            )

        return (
            "unverified_unusual_observation",
            "Unverified unusual observation",
        )

    @staticmethod
    def _clean_num(val: float) -> Optional[float]:
        return None if math.isnan(val) else round(float(val), 2)

    @staticmethod
    def _extract_weather_snapshot(rec: dict[str, Any], parsed: dict[str, float]) -> Optional[dict[str, Any]]:
        weather = {
            "temperature_2m": AnomalyDetectionService._clean_num(
                parsed.get("temperature_c", float("nan"))
            ),
            "relative_humidity_2m": AnomalyDetectionService._clean_num(
                parsed.get("relative_humidity_pct", float("nan"))
            ),
            "wind_speed_10m": AnomalyDetectionService._clean_num(
                parsed.get("wind_speed_kmh", float("nan"))
            ),
            "wind_direction_10m": rec.get("wind_direction_10m"),
            "surface_pressure": AnomalyDetectionService._clean_num(
                parsed.get("surface_pressure_hpa", float("nan"))
            ),
            "precipitation": AnomalyDetectionService._clean_num(
                parsed.get("precipitation_mm", float("nan"))
            ),
        }
        if all(v is None for v in weather.values()):
            return None
        return weather

    def _build_storage_record(
        self,
        raw_rec: dict[str, Any],
        parsed: dict[str, float],
        anomaly_score: float,
        detection_status: str,
        anomaly_category: str,
        drivers: list[str],
    ) -> dict[str, Any]:
        return {
            "timestamp": raw_rec.get("timestamp") or raw_rec.get("time") or "",
            "location": {
                "city": raw_rec.get("city"),
                "state": raw_rec.get("state"),
                "latitude": raw_rec.get("latitude"),
                "longitude": raw_rec.get("longitude"),
            },
            "station_id": raw_rec.get("station_id") or "unspecified",
            "observed_pollutants": {
                "pm25": self._clean_num(parsed.get("pm25", float("nan"))),
                "pm10": self._clean_num(parsed.get("pm10", float("nan"))),
                "no2": self._clean_num(parsed.get("no2", float("nan"))),
                "o3": self._clean_num(parsed.get("o3", float("nan"))),
                "co_mg": self._clean_num(parsed.get("co_mg", float("nan"))),
                "so2": self._clean_num(parsed.get("so2", float("nan"))),
            },
            "weather_conditions": self._extract_weather_snapshot(raw_rec, parsed),
            "anomaly_score": round(anomaly_score, 4),
            "score_threshold_used": settings.anomaly_score_threshold,
            "detection_status": detection_status,
            "anomaly_category": anomaly_category,
            "verification_status": "unverified",
            "is_confirmed_incident": False,
            "drivers": drivers,
            "detected_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    async def persist_to_db(
        self,
        db: Any,
        entries: list[dict[str, Any]],
    ) -> list[int]:
        """Persist flagged detections to PostgreSQL (primary store)."""
        if not entries:
            return []
        saved = await save_anomaly_detections(db, entries)
        return [row.id for row in saved]

    def _persist_detected_anomalies(self, entries: list[dict[str, Any]]) -> None:
        """Optional JSONL backup/export (disabled by default; primary store is PostgreSQL)."""
        if not entries or not settings.enable_jsonl_backup:
            return
        try:
            self._anomaly_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._anomaly_log_path.open("a", encoding="utf-8") as f:
                for entry in entries:
                    f.write(json.dumps(entry) + "\n")
            logger.info(
                "Wrote JSONL backup of %d anomaly record(s) to %s",
                len(entries),
                self._anomaly_log_path,
            )
        except Exception as exc:
            logger.error("Failed writing JSONL anomaly backup: %s", exc)

    def export_records_to_jsonl(
        self, entries: list[dict[str, Any]], output_path: Optional[Path] = None
    ) -> Path:
        """Explicit export helper for dev/backup JSONL snapshots."""
        target = output_path or self._anomaly_log_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            for entry in entries:
                f.write(json.dumps(entry) + "\n")
        return target

    def get_detected_anomalies(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self._anomaly_log_path.exists():
            return []
        rows: list[dict[str, Any]] = []
        with self._anomaly_log_path.open("r", encoding="utf-8") as f:
            for line in f:
                text = line.strip()
                if not text:
                    continue
                try:
                    rows.append(json.loads(text))
                except json.JSONDecodeError:
                    continue
        return rows[-max(1, limit) :][::-1]

    def detect_anomalies(
        self,
        hourly_readings: list[dict[str, Any]],
        current_reading: Optional[dict[str, Any]] = None,
        historical_readings: Optional[list[dict[str, Any]]] = None,
        persist_detections: bool = True,
        anomaly_threshold: Optional[float] = None,
        watch_threshold: Optional[float] = None,
    ) -> dict[str, Any]:
        """
        Score readings causally using the trained Isolation Forest bundle
        and configurable thresholds. Never automatically labels anomalies as
        confirmed pollution incidents.
        """
        bundle = self._load_bundle()
        model = bundle["model"]
        transformer = bundle["transformer"]
        feature_columns: list[str] = list(bundle["feature_columns"])
        cfg = FeatureConfig.from_dict(bundle["feature_config"])

        past_series = list(historical_readings) if historical_readings else []
        forecast_series = list(hourly_readings) if hourly_readings else []
        if not forecast_series and current_reading:
            forecast_series = [current_reading]

        if not forecast_series:
            raise ValueError("At least one air quality reading is required for anomaly detection.")

        self._validate_records(past_series + forecast_series)
        if current_reading is not None:
            self._validate_records([current_reading])

        combined_series = past_series + forecast_series
        X_combined, parsed_combined = extract_feature_matrix(combined_series, config=cfg)
        X_forecast = X_combined[len(past_series) :]
        parsed_forecast = parsed_combined[len(past_series) :]

        X_forecast_scaled = transformer.transform(X_forecast)
        series_scores = model.decision_function(X_forecast_scaled)
        series_preds = model.predict(X_forecast_scaled)

        hourly_results: list[dict[str, Any]] = []
        to_persist: list[dict[str, Any]] = []

        for idx, rec in enumerate(forecast_series):
            score = float(series_scores[idx])
            pred = int(series_preds[idx])
            is_anom, risk_level = self._classify_score(
                score,
                pred,
                anomaly_threshold=anomaly_threshold,
                watch_threshold=watch_threshold,
            )

            stuck_pm25 = (
                idx >= 2
                and not math.isnan(parsed_forecast[idx]["pm25"])
                and parsed_forecast[idx]["pm25"]
                == parsed_forecast[idx - 1]["pm25"]
                == parsed_forecast[idx - 2]["pm25"]
            )
            anomaly_category, detection_status = self._categorize_anomaly(
                risk_level="Anomaly" if stuck_pm25 else risk_level,
                parsed=parsed_forecast[idx],
                consecutive_identical_pm25=stuck_pm25,
            )
            # Also check physical sensor inconsistency even when Isolation Forest score is borderline
            if anomaly_category == "normal":
                sensor_cat, sensor_status = self._categorize_anomaly(
                    risk_level="Anomaly",
                    parsed=parsed_forecast[idx],
                    consecutive_identical_pm25=stuck_pm25,
                )
                if sensor_cat == "possible_sensor_malfunction":
                    is_anom = True
                    risk_level = "Anomaly"
                    anomaly_category = sensor_cat
                    detection_status = sensor_status
            elif anomaly_category == "possible_sensor_malfunction" and not is_anom:
                is_anom = True
                risk_level = "Anomaly"

            drivers = (
                self._explain_drivers(parsed_forecast[idx], X_forecast_scaled[idx], feature_columns)
                if risk_level != "Normal"
                else ["Within normal diurnal pollutant and weather distribution"]
            )

            entry = {
                "index": idx,
                "time": rec.get("timestamp") or rec.get("time") or rec.get("label") or f"{idx:02d}:00",
                "station_id": rec.get("station_id") or "unspecified",
                "pm25": self._clean_num(parsed_forecast[idx]["pm25"]),
                "pm10": self._clean_num(parsed_forecast[idx]["pm10"]),
                "temperature_c": self._clean_num(parsed_forecast[idx].get("temperature_c", float("nan"))),
                "wind_speed_kmh": self._clean_num(parsed_forecast[idx].get("wind_speed_kmh", float("nan"))),
                "aqi": rec.get("aqi"),
                "is_anomaly": is_anom,
                "risk_level": risk_level,
                "anomaly_score": round(score, 4),
                "anomaly_category": anomaly_category,
                "detection_status": detection_status,
                "verification_status": "not_applicable" if risk_level == "Normal" else "unverified",
                "is_confirmed_incident": False,
                "drivers": drivers,
            }
            hourly_results.append(entry)

            if risk_level != "Normal":
                to_persist.append(
                    self._build_storage_record(
                        raw_rec=rec,
                        parsed=parsed_forecast[idx],
                        anomaly_score=score,
                        detection_status=detection_status,
                        anomaly_category=anomaly_category,
                        drivers=drivers,
                    )
                )

        if current_reading is not None:
            cur_input = past_series + [current_reading]
            X_cur_all, parsed_cur_all = extract_feature_matrix(cur_input, config=cfg)
            X_cur = X_cur_all[-1:]
            parsed_cur = parsed_cur_all[-1]

            X_cur_scaled = transformer.transform(X_cur)
            cur_score = float(model.decision_function(X_cur_scaled)[0])
            cur_pred = int(model.predict(X_cur_scaled)[0])
            cur_is_anom, cur_risk = self._classify_score(
                cur_score,
                cur_pred,
                anomaly_threshold=anomaly_threshold,
                watch_threshold=watch_threshold,
            )
            cur_category, cur_det_status = self._categorize_anomaly(
                risk_level=cur_risk,
                parsed=parsed_cur,
            )
            if cur_category == "normal":
                s_cat, s_status = self._categorize_anomaly(
                    risk_level="Anomaly",
                    parsed=parsed_cur,
                )
                if s_cat == "possible_sensor_malfunction":
                    cur_is_anom = True
                    cur_risk = "Anomaly"
                    cur_category = s_cat
                    cur_det_status = s_status
            elif cur_category == "possible_sensor_malfunction" and not cur_is_anom:
                cur_is_anom = True
                cur_risk = "Anomaly"
            cur_drivers = (
                self._explain_drivers(parsed_cur, X_cur_scaled[0], feature_columns)
                if cur_risk != "Normal"
                else ["Current pollutants and weather align with expected baseline"]
            )
            current_status = {
                "is_anomaly": cur_is_anom,
                "risk_level": cur_risk,
                "anomaly_score": round(cur_score, 4),
                "anomaly_category": cur_category,
                "detection_status": cur_det_status,
                "verification_status": "not_applicable" if cur_risk == "Normal" else "unverified",
                "is_confirmed_incident": False,
                "pm25": self._clean_num(parsed_cur["pm25"]),
                "pm10": self._clean_num(parsed_cur["pm10"]),
                "temperature_c": self._clean_num(parsed_cur.get("temperature_c", float("nan"))),
                "wind_speed_kmh": self._clean_num(parsed_cur.get("wind_speed_kmh", float("nan"))),
                "drivers": cur_drivers,
                "summary": (
                    f"{cur_det_status}: {cur_drivers[0]}."
                    if cur_risk != "Normal"
                    else "Current reading follows expected urban diurnal and weather pattern."
                ),
            }
            if cur_risk != "Normal":
                to_persist.append(
                    self._build_storage_record(
                        raw_rec=current_reading,
                        parsed=parsed_cur,
                        anomaly_score=cur_score,
                        detection_status=cur_det_status,
                        anomaly_category=cur_category,
                        drivers=cur_drivers,
                    )
                )
        else:
            first = hourly_results[0]
            current_status = {
                "is_anomaly": first["is_anomaly"],
                "risk_level": first["risk_level"],
                "anomaly_score": first["anomaly_score"],
                "anomaly_category": first["anomaly_category"],
                "detection_status": first["detection_status"],
                "verification_status": first["verification_status"],
                "is_confirmed_incident": False,
                "pm25": first["pm25"],
                "pm10": first["pm10"],
                "temperature_c": first.get("temperature_c"),
                "wind_speed_kmh": first.get("wind_speed_kmh"),
                "drivers": first["drivers"],
                "summary": first["drivers"][0],
            }

        if persist_detections and to_persist:
            self._persist_detected_anomalies(to_persist)

        anomalous_hours = [h for h in hourly_results if h["is_anomaly"]]
        peak_anomaly = min(hourly_results, key=lambda h: h["anomaly_score"])

        return {
            "current_status": current_status,
            "anomaly_count": len(anomalous_hours),
            "anomalous_hours": anomalous_hours,
            "hourly_results": hourly_results,
            "peak_anomaly": peak_anomaly,
            "pending_storage_records": to_persist,
            "stored_detections_count": len(to_persist) if persist_detections else 0,
            "model_info": {
                **bundle["model_params"],
                "features": feature_columns,
                "feature_groups": cfg.enabled_groups,
                "score_threshold": settings.anomaly_score_threshold
                if anomaly_threshold is None
                else anomaly_threshold,
                "watch_threshold": settings.anomaly_watch_threshold
                if watch_threshold is None
                else watch_threshold,
                "validation_metrics": bundle["metrics"],
            },
        }


anomaly_detection_service = AnomalyDetectionService()
