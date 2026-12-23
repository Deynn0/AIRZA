from __future__ import annotations

import argparse
import csv
import json
from typing import Any, Optional, Sequence

import numpy as np
from sklearn.ensemble import IsolationForest

from app.core.config import settings
from app.core.logging import get_logger
from app.ml.evaluation import (
    evaluate_against_verified_dataset,
    evaluate_real_holdout_distribution,
    load_verified_evaluation_dataset,
    run_contamination_study,
    summarize_score_distribution,
)
from app.ml.features import (
    AnomalyFeatureTransformer,
    FeatureConfig,
    extract_feature_matrix,
)
from app.ml.model_registry import ANOMALY_ARTIFACT_PATH, save_anomaly_bundle

logger = get_logger(__name__)

FEATURE_CANDIDATES: dict[str, tuple[str, ...]] = {
    "baseline_no_weather": ("pollutants", "temporal_causal"),
    "plus_thermo": ("pollutants", "temporal_causal", "weather_thermo"),
    "plus_wind": ("pollutants", "temporal_causal", "weather_wind"),
    "plus_synoptic": ("pollutants", "temporal_causal", "weather_synoptic"),
    "all_weather": (
        "pollutants",
        "temporal_causal",
        "weather_thermo",
        "weather_wind",
        "weather_synoptic",
    ),
}


def load_processed_dataset(city_slug: str) -> list[dict[str, Any]]:
    dataset_path = settings.processed_data_dir / city_slug / "anomaly_dataset.csv"
    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Validated dataset not found at {dataset_path}. "
            "Run scripts/download_pollution_data.py and scripts/prepare_anomaly_dataset.py first."
        )

    records: list[dict[str, Any]] = []
    with dataset_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            parsed = {k: (None if v == "" else v) for k, v in row.items()}
            records.append(parsed)

    records.sort(key=lambda r: (str(r.get("timestamp") or ""), str(r.get("station_id") or "")))
    logger.info("Loaded %d validated records from %s", len(records), dataset_path)
    return records


def _extract_causal_window(
    preceding_records: list[dict[str, Any]],
    target_records: list[dict[str, Any]],
    cfg: FeatureConfig,
    context_hours: int = 24,
) -> np.ndarray:
    """
    Extract causal features for `target_records` using up to `context_hours`
    of strictly preceding records without leaking future points.
    """
    tail = (
        preceding_records[-context_hours:]
        if len(preceding_records) > context_hours
        else preceding_records
    )
    X_combined, _ = extract_feature_matrix(list(tail) + list(target_records), config=cfg)
    return X_combined[len(tail) :]


def run_unsupervised_feature_comparison(
    train_records: list[dict[str, Any]],
    val_records: list[dict[str, Any]],
    contamination: float,
    random_state: int = 42,
) -> dict[str, Any]:
    """
    Compare candidate feature sets strictly on the validation slice using
    unsupervised tail calibration and wind-regime stability.
    Final test records are never accessed here.
    """
    candidates_summary: dict[str, dict[str, Any]] = {}

    for name, groups in FEATURE_CANDIDATES.items():
        cfg = FeatureConfig(enabled_groups=groups)
        X_train, _ = extract_feature_matrix(train_records, config=cfg)
        X_val = _extract_causal_window(train_records, val_records, cfg)

        transformer = AnomalyFeatureTransformer(cfg.feature_columns)
        X_train_scaled = transformer.fit_transform(X_train)
        X_val_scaled = transformer.transform(X_val)

        model = IsolationForest(
            n_estimators=200,
            contamination=contamination,
            max_samples="auto",
            random_state=random_state,
        )
        model.fit(X_train_scaled)

        val_scores = model.decision_function(X_val_scaled)
        val_preds = (model.predict(X_val_scaled) == -1).astype(int)
        val_stats = evaluate_real_holdout_distribution(val_scores, val_preds, val_records)

        candidates_summary[name] = {
            "enabled_groups": list(groups),
            "feature_count": len(cfg.feature_columns),
            "unsupervised_validation": val_stats,
        }

    def _stability_score(item: tuple[str, dict[str, Any]]) -> tuple[float, int]:
        _, info = item
        stats = info["unsupervised_validation"]
        rate_gap = abs(stats["holdout_flagged_rate"] - contamination)
        low_w = stats.get("low_wind_flagged_rate") or 0.0
        breezy_w = stats.get("breezy_flagged_rate") or 0.0
        stagnation_bias = abs(low_w - breezy_w)
        return (round(rate_gap + stagnation_bias * 0.5, 4), info["feature_count"])

    selected_name, selected_info = min(candidates_summary.items(), key=_stability_score)
    return {
        "methodology": "unsupervised_chronological_validation",
        "selected_config_name": selected_name,
        "selected_groups": selected_info["enabled_groups"],
        "candidates": candidates_summary,
    }


def train_and_save_anomaly_model(
    city_slug: str = settings.default_city,
    save_artifact: bool = True,
    contamination: Optional[float] = None,
    contamination_candidates: Optional[Sequence[float]] = None,
    force_groups: Optional[tuple[str, ...]] = None,
    records_override: Optional[list[dict[str, Any]]] = None,
    verified_validation_records: Optional[dict[str, Any]] = None,
    verified_test_records: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    Unsupervised Isolation Forest training using validated real pollution and
    weather observations with a strict 3-way chronological split:
      - Train (60%): fit imputer, RobustScaler, and Isolation Forest
      - Validation (20%): feature comparison and contamination study
      - Final Test (20%): strictly held out from fitting and threshold selection
    """
    configured_contamination = (
        float(contamination)
        if contamination is not None
        else settings.anomaly_contamination
    )
    if not (0.0 < configured_contamination <= 0.5):
        raise ValueError(
            f"contamination must be in (0.0, 0.5], got {configured_contamination}"
        )

    candidates = tuple(
        contamination_candidates or settings.anomaly_contamination_candidates
    )

    if records_override is not None:
        records = sorted(
            records_override,
            key=lambda r: (str(r.get("timestamp") or ""), str(r.get("station_id") or "")),
        )
        data_source = "records_override"
    else:
        records = load_processed_dataset(city_slug)
        data_source = f"processed_real_dataset:{city_slug}"

    if len(records) < 60:
        raise ValueError(
            f"Need at least 60 chronological records for 3-way split; got {len(records)}."
        )

    n_total = len(records)
    train_end = int(n_total * 0.60)
    val_end = int(n_total * 0.80)

    train_records = records[:train_end]
    val_records = records[train_end:val_end]
    test_records = records[val_end:]

    train_end_ts = str(train_records[-1].get("timestamp") or "")
    val_end_ts = str(val_records[-1].get("timestamp") or "")
    train_keys = {
        (str(r.get("station_id") or ""), str(r.get("timestamp") or ""))
        for r in train_records
    }
    train_val_keys = train_keys | {
        (str(r.get("station_id") or ""), str(r.get("timestamp") or ""))
        for r in val_records
    }

    logger.info(
        "Training Isolation Forest for city=%s (train=%d, val=%d, test=%d, contamination=%.3f)",
        city_slug,
        len(train_records),
        len(val_records),
        len(test_records),
        configured_contamination,
    )

    feature_comparison = run_unsupervised_feature_comparison(
        train_records=train_records,
        val_records=val_records,
        contamination=configured_contamination,
    )

    selected_groups = force_groups or tuple(feature_comparison["selected_groups"])
    cfg = FeatureConfig(enabled_groups=selected_groups)

    X_train, _ = extract_feature_matrix(train_records, config=cfg)
    X_val = _extract_causal_window(train_records, val_records, cfg)
    X_test = _extract_causal_window(train_records + val_records, test_records, cfg)

    transformer = AnomalyFeatureTransformer(cfg.feature_columns)
    X_train_scaled = transformer.fit_transform(X_train)
    X_val_scaled = transformer.transform(X_val)
    X_test_scaled = transformer.transform(X_test)

    val_eval_bundle = verified_validation_records
    test_eval_bundle = verified_test_records

    if records_override is None and (val_eval_bundle is None or test_eval_bundle is None):
        full_verified = load_verified_evaluation_dataset(
            city_slug=city_slug,
            train_end_timestamp=train_end_ts,
            train_observation_keys=train_keys,
        )
        all_v_records = list(full_verified.get("records") or [])
        val_slice_records = [
            r for r in all_v_records if str(r["timestamp"]) <= val_end_ts
        ]
        test_slice_records = [
            r
            for r in all_v_records
            if str(r["timestamp"]) > val_end_ts
            and (str(r["station_id"]), str(r["timestamp"])) not in train_val_keys
        ]
        if val_eval_bundle is None:
            val_eval_bundle = {
                **full_verified,
                "records": val_slice_records,
            }
        if test_eval_bundle is None:
            test_eval_bundle = {
                **full_verified,
                "records": test_slice_records,
            }

    contamination_study = run_contamination_study(
        X_train_scaled=X_train_scaled,
        X_val_scaled=X_val_scaled,
        candidates=candidates,
        configured_contamination=configured_contamination,
        transformer=transformer,
        feature_config=cfg,
        verified_val_bundle=val_eval_bundle,
        causal_context_records=train_records[-24:],
    )

    selected_contamination = float(contamination_study["selected_contamination"])

    model = IsolationForest(
        n_estimators=200,
        contamination=selected_contamination,
        max_samples="auto",
        random_state=42,
    )
    model.fit(X_train_scaled)

    test_scores = model.decision_function(X_test_scaled)
    test_preds = (model.predict(X_test_scaled) == -1).astype(int)
    final_test_unsupervised = {
        **evaluate_real_holdout_distribution(test_scores, test_preds, test_records),
        **summarize_score_distribution(
            test_scores, test_preds, decision_offset=float(model.offset_)
        ),
    }

    if records_override is not None:
        verified_test_eval = {
            "evaluation_status": "skipped_records_override",
            "metrics": None,
            "limitations": ["In-memory override dataset is not an external verified benchmark."],
        }
    else:
        assert test_eval_bundle is not None
        verified_test_eval = evaluate_against_verified_dataset(
            model=model,
            transformer=transformer,
            feature_config=cfg,
            eval_bundle=test_eval_bundle,
            causal_context_records=(train_records + val_records)[-24:],
        )

    selected_key = "forced" if force_groups else feature_comparison["selected_config_name"]

    bundle = {
        "model": model,
        "transformer": transformer,
        "feature_config": cfg.to_dict(),
        "feature_columns": cfg.feature_columns,
        "feature_medians": transformer.medians_,
        "feature_iqr": transformer.iqr_,
        "unsupervised_feature_comparison": feature_comparison,
        "contamination_study": contamination_study,
        "metrics": final_test_unsupervised,
        "verified_evaluation": verified_test_eval,
        "model_params": {
            "algorithm": "IsolationForest",
            "training_mode": "unsupervised",
            "synthetic_anomaly_injection": False,
            "n_estimators": 200,
            "contamination": selected_contamination,
            "configured_contamination": configured_contamination,
            "contamination_selection_status": contamination_study["selection_status"],
            "contamination_rationale": contamination_study["selection_rationale"],
            "scaler": "RobustScaler",
            "imputer": "SimpleImputer(median, train-fit)",
            "city": city_slug,
            "data_source": data_source,
            "split_policy": "chronological_60_20_20_train_val_test",
            "trained_samples": len(train_records),
            "validation_samples": len(val_records),
            "final_test_samples": len(test_records),
            "train_start_timestamp": str(train_records[0].get("timestamp") or ""),
            "train_end_timestamp": train_end_ts,
            "validation_end_timestamp": val_end_ts,
            "final_test_end_timestamp": str(test_records[-1].get("timestamp") or ""),
            "selected_feature_config": selected_key,
        },
    }

    if save_artifact:
        saved_path = save_anomaly_bundle(bundle, ANOMALY_ARTIFACT_PATH)
        logger.info("Saved unsupervised Isolation Forest artifact to %s", saved_path)

    return bundle


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Unsupervised training for AIRZA Isolation Forest using real validated data."
    )
    parser.add_argument("--city", default=settings.default_city, help="Processed city slug.")
    parser.add_argument(
        "--contamination",
        type=float,
        default=None,
        help="Override configured AIRZA_ANOMALY_CONTAMINATION.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    artifact = train_and_save_anomaly_model(
        city_slug=args.city,
        save_artifact=True,
        contamination=args.contamination,
    )
    print(f"Saved Isolation Forest artifact to: {ANOMALY_ARTIFACT_PATH}")
    print("Selection status:", artifact["contamination_study"]["selection_status"])
    print("Final test diagnostics:", json.dumps(artifact["metrics"], indent=2))
