from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
import joblib

from app.core.logging import get_logger
from app.ml.features import FeatureConfig
from app.processing.validation import haversine_km

logger = get_logger(__name__)

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
ANOMALY_ARTIFACT_PATH = ARTIFACT_DIR / "anomaly_iforest.joblib"

AHMEDABAD_TRAINING_CENTER = (23.0258, 72.5873)
AHMEDABAD_DOMAIN_RADIUS_KM = 35.0
AHMEDABAD_KNOWN_PLACES = {
    "ahmedabad",
    "maninagar",
    "chandkheda",
    "satellite",
    "rakhial",
    "raikhad",
    "sabarmati",
    "bopal",
    "navrangpura",
}


class ModelArtifactUnavailableError(RuntimeError):
    """Raised when the trained ML model artifact is missing or invalid."""


def save_anomaly_bundle(
    bundle: dict[str, Any],
    path: Optional[Path] = None,
) -> Path:
    target = path or ANOMALY_ARTIFACT_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, target)
    return target


def load_anomaly_bundle(path: Optional[Path] = None) -> dict[str, Any]:
    target = path or ANOMALY_ARTIFACT_PATH
    if not target.exists():
        logger.error("Anomaly model artifact missing at %s", target)
        raise ModelArtifactUnavailableError(
            "Anomaly detection model is temporarily unavailable."
        )

    try:
        bundle = joblib.load(target)
    except Exception as exc:
        logger.exception("Failed to deserialize anomaly model artifact %s: %s", target, exc)
        raise ModelArtifactUnavailableError(
            "Anomaly detection model failed to load."
        ) from exc

    required_keys = {"model", "transformer", "feature_columns", "feature_config"}
    missing = required_keys - set(bundle.keys())
    if missing:
        logger.error(
            "Incompatible anomaly artifact at %s; missing keys: %s",
            target,
            sorted(missing),
        )
        raise ModelArtifactUnavailableError(
            "Anomaly detection model configuration is incompatible."
        )

    cfg = FeatureConfig.from_dict(bundle["feature_config"])
    if list(bundle["feature_columns"]) != cfg.feature_columns:
        logger.error("Artifact feature_columns mismatch at %s", target)
        raise ModelArtifactUnavailableError(
            "Anomaly detection model feature schema mismatch."
        )

    return bundle


def get_anomaly_model_metadata(path: Optional[Path] = None) -> dict[str, Any]:
    """
    Build structured model registry metadata for the loaded Isolation Forest bundle
    without modifying the artifact on disk or fabricating evaluation metrics.
    """
    target = path or ANOMALY_ARTIFACT_PATH
    if not target.exists():
        return {
            "model_name": "airza-anomaly-iforest",
            "version": None,
            "model_status": "artifact_missing",
            "training_geography": "Ahmedabad, Gujarat, India",
            "training_period": None,
            "features": [],
            "evaluation_metrics": {"evaluation_status": "artifact_missing"},
            "artifact_path": str(target.name),
            "applicable_locations": ["Ahmedabad, Gujarat"],
        }

    bundle = load_anomaly_bundle(target)
    params = bundle.get("model_params") or {}
    verified_eval = bundle.get("verified_evaluation") or {}
    eval_status = verified_eval.get("evaluation_status", "pending_verified_labels")

    return {
        "model_name": "airza-anomaly-iforest",
        "version": str(bundle.get("version") or "iforest-v1-ahmedabad"),
        "model_status": (
            "active_validated"
            if eval_status == "evaluated"
            else "active_unverified_labels"
        ),
        "training_geography": str(params.get("city") or "ahmedabad").title() + ", Gujarat, India",
        "training_period": {
            "train_start": params.get("train_start_timestamp"),
            "train_end": params.get("train_end_timestamp"),
            "validation_end": params.get("validation_end_timestamp"),
            "final_test_end": params.get("final_test_end_timestamp"),
            "split_policy": params.get("split_policy"),
            "trained_samples": params.get("trained_samples"),
        },
        "features": list(bundle.get("feature_columns") or []),
        "feature_groups": list((bundle.get("feature_config") or {}).get("enabled_groups") or []),
        "evaluation_metrics": {
            "verified_evaluation_status": eval_status,
            "verified_metrics": verified_eval.get("metrics"),
            "unsupervised_holdout_summary": bundle.get("metrics"),
            "limitations": verified_eval.get("limitations") or [
                "No independently verified real-world anomaly labels are available yet."
            ],
        },
        "artifact_path": f"app/ml/artifacts/{target.name}",
        "applicable_locations": [
            "Ahmedabad",
            "Maninagar, Ahmedabad",
            "Chandkheda, Ahmedabad",
            "Satellite, Ahmedabad",
        ],
    }


def evaluate_model_applicability(
    bundle: dict[str, Any],
    *,
    city: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    available_pollutants: Optional[list[str]] = None,
    sample_pm25_median: Optional[float] = None,
    has_weather_features: Optional[bool] = None,
) -> dict[str, Any]:
    """
    Evaluate whether the trained Ahmedabad Isolation Forest artifact is applicable
    for a target Indian location, pollutant set, and observed distribution.
    Never claims validated real-world accuracy for unsupported cities or missing labels.
    """
    params = bundle.get("model_params") or {}
    trained_city = str(params.get("city") or "ahmedabad").strip().lower()
    verified_eval = bundle.get("verified_evaluation") or {}
    eval_status = verified_eval.get("evaluation_status", "pending_verified_labels")
    medians = bundle.get("feature_medians") or {}
    iqrs = bundle.get("feature_iqr") or {}

    warnings: list[str] = []
    reasons: list[str] = []

    # 1. Geography check
    city_norm = (city or "").strip().lower()
    geo_match: Optional[bool] = None
    distance_from_train_km: Optional[float] = None

    if latitude is not None and longitude is not None:
        distance_from_train_km = round(
            haversine_km(
                float(latitude),
                float(longitude),
                AHMEDABAD_TRAINING_CENTER[0],
                AHMEDABAD_TRAINING_CENTER[1],
            ),
            2,
        )
        geo_match = distance_from_train_km <= AHMEDABAD_DOMAIN_RADIUS_KM
        if not geo_match:
            warnings.append(
                f"Target coordinates ({latitude:.4f}, {longitude:.4f}) are "
                f"{distance_from_train_km} km from {trained_city.title()} training domain "
                f"(max {AHMEDABAD_DOMAIN_RADIUS_KM:.0f} km); model is NOT geographically validated here."
            )
            reasons.append("geography_out_of_domain")
    elif city_norm:
        geo_match = any(place in city_norm for place in AHMEDABAD_KNOWN_PLACES)
        if not geo_match:
            warnings.append(
                f"Location '{city}' is outside the {trained_city.title()} training geography; "
                "scores should be treated as exploratory only."
            )
            reasons.append("geography_out_of_domain")

    # 2. Pollutant / feature coverage check
    feature_cols = list(bundle.get("feature_columns") or [])
    pollutant_ok = True
    missing_core_pollutants: list[str] = []
    if available_pollutants is not None:
        avail_upper = {p.strip().upper() for p in available_pollutants if p}
        has_pm = ("PM2.5" in avail_upper) or ("PM10" in avail_upper)
        core_hits = len(avail_upper.intersection({"PM2.5", "PM10", "NO2", "SO2", "CO", "O3"}))
        for req in ("PM2.5", "PM10"):
            if req not in avail_upper:
                missing_core_pollutants.append(req)
        if not has_pm or core_hits < 2:
            pollutant_ok = False
            warnings.append(
                f"Insufficient pollutant coverage ({sorted(avail_upper)}); at least PM2.5/PM10 and >=2 pollutants are recommended for trained schema."
            )
            reasons.append("insufficient_pollutants")

    # 3. Distribution shift check vs Ahmedabad training median/IQR
    distribution_shift = False
    if sample_pm25_median is not None and "pm25" in medians:
        train_med = float(medians["pm25"])
        train_iqr = max(1.0, float(iqrs.get("pm25", 20.0)))
        z_shift = abs(float(sample_pm25_median) - train_med) / train_iqr
        if z_shift > 4.0:
            distribution_shift = True
            warnings.append(
                f"Observed PM2.5 median ({sample_pm25_median:.1f} µg/m³) shifts strongly "
                f"from {trained_city.title()} training median ({train_med:.1f} µg/m³, "
                f"{z_shift:.1f}x IQR); anomaly threshold calibration may drift."
            )

    if has_weather_features is False and any(c.startswith("surface_pressure") or c.startswith("wind_") for c in feature_cols):
        warnings.append(
            "Weather features unavailable for inference; transformer falls back to training medians."
        )

    if eval_status != "evaluated":
        warnings.append(
            "Real-world precision and recall are unverified (pending independent verified labels)."
        )

    if geo_match is False:
        status_label = "out_of_domain_exploratory"
        is_applicable = False
    elif not pollutant_ok:
        status_label = "insufficient_features"
        is_applicable = False
    elif geo_match is None:
        status_label = "geography_unspecified_exploratory"
        is_applicable = True
    elif eval_status == "evaluated":
        status_label = "validated_applicable"
        is_applicable = True
    else:
        status_label = "in_domain_pending_verified_labels"
        is_applicable = True

    return {
        "model_name": "airza-anomaly-iforest",
        "model_version": str(bundle.get("version") or "iforest-v1-ahmedabad"),
        "is_applicable": is_applicable,
        "applicability_status": status_label,
        "geography_validated": bool(geo_match) and (eval_status == "evaluated"),
        "geography_in_training_domain": geo_match,
        "distance_from_training_center_km": distance_from_train_km,
        "training_geography": trained_city.title(),
        "training_period": {
            "start": params.get("train_start_timestamp"),
            "end": params.get("final_test_end_timestamp"),
        },
        "feature_schema_compatible": True,
        "feature_count": len(feature_cols),
        "pollutant_coverage_ok": pollutant_ok,
        "missing_core_pollutants": missing_core_pollutants,
        "distribution_shift_detected": distribution_shift,
        "verified_evaluation_status": eval_status,
        "reasons": reasons,
        "warnings": warnings,
    }
