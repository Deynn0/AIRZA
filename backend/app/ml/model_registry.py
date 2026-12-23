from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
import joblib

from app.core.logging import get_logger
from app.ml.features import FeatureConfig

logger = get_logger(__name__)

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
ANOMALY_ARTIFACT_PATH = ARTIFACT_DIR / "anomaly_iforest.joblib"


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
