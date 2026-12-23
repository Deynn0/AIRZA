from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from app.core.config import settings
from app.ml.features import AnomalyFeatureTransformer, FeatureConfig, extract_feature_matrix
from app.processing.validation import normalize_timestamp

LABEL_ALIASES: dict[str, str] = {
    "normal": "normal",
    "verified pollution event": "verified_pollution_event",
    "verified_pollution_event": "verified_pollution_event",
    "pollution_event": "verified_pollution_event",
    "verified sensor malfunction": "verified_sensor_malfunction",
    "verified_sensor_malfunction": "verified_sensor_malfunction",
    "sensor_malfunction": "verified_sensor_malfunction",
    "unknown": "unknown",
    "unverified": "unknown",
    "unknown / unverified": "unknown",
    "unknown/unverified": "unknown",
    "": "unknown",
}


def normalize_evaluation_label(raw_label: Any) -> str:
    if raw_label is None:
        return "unknown"
    key = " ".join(str(raw_label).strip().lower().split())
    return LABEL_ALIASES.get(key, "unknown")


def compute_binary_classification_metrics(
    y_true: Sequence[int],
    y_pred: Sequence[int],
) -> dict[str, Any]:
    """
    Compute binary anomaly evaluation metrics:
      Precision, Recall, F1-score, Confusion Matrix, FPR, FNR.
    """
    y_true_arr = np.asarray(y_true, dtype=int)
    y_pred_arr = np.asarray(y_pred, dtype=int)

    if len(y_true_arr) == 0:
        return {
            "sample_count": 0,
            "support_positive": 0,
            "support_negative": 0,
            "precision": None,
            "recall": None,
            "f1_score": None,
            "false_positive_rate": None,
            "false_negative_rate": None,
            "confusion_matrix": None,
        }

    cm = confusion_matrix(y_true_arr, y_pred_arr, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))

    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else None
    fnr = (fn / (fn + tp)) if (fn + tp) > 0 else None

    return {
        "sample_count": int(len(y_true_arr)),
        "support_positive": int(tp + fn),
        "support_negative": int(tn + fp),
        "precision": round(float(precision_score(y_true_arr, y_pred_arr, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true_arr, y_pred_arr, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true_arr, y_pred_arr, zero_division=0)), 4),
        "false_positive_rate": round(float(fpr), 4) if fpr is not None else None,
        "false_negative_rate": round(float(fnr), 4) if fnr is not None else None,
        "confusion_matrix": {
            "labels": ["normal (0)", "anomaly (1)"],
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "tp": tp,
            "matrix": [[tn, fp], [fn, tp]],
        },
    }


def evaluate_real_holdout_distribution(
    scores: Sequence[float],
    preds: Sequence[int],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Unsupervised score-distribution diagnostics on a chronological holdout slice.
    Does not claim supervised precision/recall without verified labels.
    """
    scores_arr = np.asarray(scores, dtype=float)
    preds_arr = np.asarray(preds, dtype=int)

    low_wind_flags: list[int] = []
    breezy_flags: list[int] = []
    for rec, flag in zip(records, preds_arr):
        ws = rec.get("wind_speed_10m")
        if ws is None or ws == "":
            continue
        try:
            ws_val = float(ws)
        except (ValueError, TypeError):
            continue
        if ws_val < 5.0:
            low_wind_flags.append(int(flag))
        elif ws_val >= 8.0:
            breezy_flags.append(int(flag))

    return {
        "holdout_count": int(len(scores_arr)),
        "holdout_flagged_rate": round(float(np.mean(preds_arr)), 4) if len(preds_arr) else 0.0,
        "score_p01": round(float(np.percentile(scores_arr, 1)), 4) if len(scores_arr) else 0.0,
        "score_p05": round(float(np.percentile(scores_arr, 5)), 4) if len(scores_arr) else 0.0,
        "score_p50": round(float(np.percentile(scores_arr, 50)), 4) if len(scores_arr) else 0.0,
        "low_wind_flagged_rate": round(float(np.mean(low_wind_flags)), 4) if low_wind_flags else None,
        "breezy_flagged_rate": round(float(np.mean(breezy_flags)), 4) if breezy_flags else None,
    }


def load_verified_evaluation_dataset(
    city_slug: str,
    tz_name: str = "Asia/Kolkata",
    evaluation_path: Optional[Path] = None,
    train_end_timestamp: Optional[str] = None,
    train_observation_keys: Optional[set[tuple[str, str]]] = None,
) -> dict[str, Any]:
    """
    Load an independently verified evaluation dataset and enforce:
      - Required provenance (`timestamp`, `station_id`, `source`, `verification_evidence`)
      - Downgrade to `unknown` if verification_evidence or source is missing
      - Strict separation from training observations and chronological train boundary
    """
    path = evaluation_path or (
        settings.evaluation_data_dir / city_slug / "verified_anomalies.csv"
    )
    if not path.exists():
        return {
            "dataset_path": str(path),
            "file_exists": False,
            "total_raw_rows": 0,
            "excluded_invalid_metadata": 0,
            "excluded_overlap_or_pre_train": 0,
            "downgraded_missing_evidence": 0,
            "records": [],
        }

    train_end_epoch: Optional[float] = None
    if train_end_timestamp:
        norm_train_end = normalize_timestamp(train_end_timestamp, tz_name=tz_name)
        if norm_train_end:
            train_end_epoch = (
                datetime.fromisoformat(norm_train_end).astimezone(timezone.utc).timestamp()
            )

    train_keys = train_observation_keys or set()

    total_raw_rows = 0
    excluded_invalid_metadata = 0
    excluded_overlap_or_pre_train = 0
    downgraded_missing_evidence = 0
    records: list[dict[str, Any]] = []

    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_raw_rows += 1
            parsed = {k: (None if v == "" else v) for k, v in row.items()}

            norm_ts = normalize_timestamp(parsed.get("timestamp"), tz_name=tz_name)
            station_id = str(parsed.get("station_id") or "").strip()
            source = str(parsed.get("source") or "").strip()
            evidence = str(parsed.get("verification_evidence") or "").strip()

            if norm_ts is None or not station_id or not source:
                excluded_invalid_metadata += 1
                continue

            parsed["timestamp"] = norm_ts
            parsed["station_id"] = station_id
            parsed["source"] = source

            label = normalize_evaluation_label(parsed.get("label"))
            if label != "unknown" and not evidence:
                # Never allow unverified records without evidence into supervised metrics
                label = "unknown"
                downgraded_missing_evidence += 1
            parsed["label"] = label

            row_epoch = datetime.fromisoformat(norm_ts).astimezone(timezone.utc).timestamp()
            if (station_id, norm_ts) in train_keys or (
                train_end_epoch is not None and row_epoch <= train_end_epoch
            ):
                excluded_overlap_or_pre_train += 1
                continue

            records.append(parsed)

    records.sort(key=lambda r: (str(r["timestamp"]), str(r["station_id"])))
    return {
        "dataset_path": str(path),
        "file_exists": True,
        "total_raw_rows": total_raw_rows,
        "excluded_invalid_metadata": excluded_invalid_metadata,
        "excluded_overlap_or_pre_train": excluded_overlap_or_pre_train,
        "downgraded_missing_evidence": downgraded_missing_evidence,
        "records": records,
    }


def evaluate_against_verified_dataset(
    model: Any,
    transformer: AnomalyFeatureTransformer,
    feature_config: FeatureConfig,
    eval_bundle: dict[str, Any],
    causal_context_records: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    Evaluate an unsupervised Isolation Forest model on an independent,
    verified evaluation dataset.

    - Excludes `unknown` records from supervised metrics.
    - Reports separate metrics for overall anomalies, verified pollution events,
      and verified sensor malfunctions.
    - Reports `pending_verified_labels` when no verified labels are available.
    """
    records: list[dict[str, Any]] = list(eval_bundle.get("records") or [])
    label_counts = Counter(r["label"] for r in records)
    known_records = [r for r in records if r["label"] != "unknown"]
    unknown_count = int(label_counts.get("unknown", 0))

    base_report = {
        "dataset_path": eval_bundle.get("dataset_path"),
        "dataset_exists": bool(eval_bundle.get("file_exists", False)),
        "dataset_size": {
            "total_raw_rows": int(eval_bundle.get("total_raw_rows", 0)),
            "eligible_post_train_rows": len(records),
            "known_verified_rows": len(known_records),
            "unknown_excluded_from_metrics": unknown_count,
            "excluded_invalid_metadata": int(eval_bundle.get("excluded_invalid_metadata", 0)),
            "excluded_overlap_or_pre_train": int(
                eval_bundle.get("excluded_overlap_or_pre_train", 0)
            ),
            "downgraded_missing_evidence": int(
                eval_bundle.get("downgraded_missing_evidence", 0)
            ),
        },
        "label_distribution": {
            "normal": int(label_counts.get("normal", 0)),
            "verified_pollution_event": int(label_counts.get("verified_pollution_event", 0)),
            "verified_sensor_malfunction": int(
                label_counts.get("verified_sensor_malfunction", 0)
            ),
            "unknown": unknown_count,
        },
    }

    limitations: list[str] = [
        "Isolation Forest training is strictly unsupervised; it cannot distinguish pollution events from sensor malfunctions without downstream diagnostic rules.",
        "Any `unknown` or evidence-lacking records are excluded from supervised Precision/Recall/F1/FPR/FNR calculations.",
    ]

    if not records or not known_records:
        limitations.insert(
            0,
            "No independently verified labeled observations are available yet; supervised metrics are pending external ground-truth verification.",
        )
        return {
            **base_report,
            "evaluation_status": "pending_verified_labels",
            "metrics": None,
            "limitations": limitations,
        }

    # Build strictly causal features (optional past context precedes eval_records chronologically)
    context = list(causal_context_records or [])
    if context and records:
        first_eval_ts = str(records[0]["timestamp"])
        context = [c for c in context if str(c.get("timestamp") or "") < first_eval_ts]

    X_all, _ = extract_feature_matrix(context + records, config=feature_config)
    X_eval = X_all[len(context) :]
    X_eval_scaled = transformer.transform(X_eval)

    scores = model.decision_function(X_eval_scaled)
    preds = (model.predict(X_eval_scaled) == -1).astype(int)

    # Filter indices to known (non-unknown) labels only
    known_indices = [i for i, r in enumerate(records) if r["label"] != "unknown"]
    known_labels = [records[i]["label"] for i in known_indices]
    known_preds = [int(preds[i]) for i in known_indices]
    known_scores = [float(scores[i]) for i in known_indices]

    # 1. Overall anomaly detection (pollution event OR sensor malfunction vs normal)
    y_true_overall = [0 if lbl == "normal" else 1 for lbl in known_labels]
    overall_metrics = compute_binary_classification_metrics(y_true_overall, known_preds)

    # 2. Verified pollution events only (vs normal)
    pol_idx = [
        j for j, lbl in enumerate(known_labels) if lbl in {"normal", "verified_pollution_event"}
    ]
    pollution_metrics = compute_binary_classification_metrics(
        [1 if known_labels[j] == "verified_pollution_event" else 0 for j in pol_idx],
        [known_preds[j] for j in pol_idx],
    )

    # 3. Verified sensor malfunctions only (vs normal)
    sen_idx = [
        j
        for j, lbl in enumerate(known_labels)
        if lbl in {"normal", "verified_sensor_malfunction"}
    ]
    sensor_metrics = compute_binary_classification_metrics(
        [1 if known_labels[j] == "verified_sensor_malfunction" else 0 for j in sen_idx],
        [known_preds[j] for j in sen_idx],
    )

    if label_counts.get("verified_pollution_event", 0) == 0:
        limitations.append("Zero `verified_pollution_event` labels present; recall/FNR for pollution events cannot be assessed.")
    if label_counts.get("verified_sensor_malfunction", 0) == 0:
        limitations.append("Zero `verified_sensor_malfunction` labels present; recall/FNR for sensor faults cannot be assessed.")
    if label_counts.get("normal", 0) == 0:
        limitations.append("Zero `normal` labels present; precision/FPR cannot be assessed.")

    return {
        **base_report,
        "evaluation_status": "verified_evaluation_complete",
        "score_summary_known": {
            "mean_score_normal": round(
                float(np.mean([s for s, lbl in zip(known_scores, known_labels) if lbl == "normal"]))
                if any(lbl == "normal" for lbl in known_labels)
                else 0.0,
                4,
            ),
            "mean_score_pollution_event": round(
                float(
                    np.mean(
                        [
                            s
                            for s, lbl in zip(known_scores, known_labels)
                            if lbl == "verified_pollution_event"
                        ]
                    )
                )
                if any(lbl == "verified_pollution_event" for lbl in known_labels)
                else 0.0,
                4,
            ),
            "mean_score_sensor_malfunction": round(
                float(
                    np.mean(
                        [
                            s
                            for s, lbl in zip(known_scores, known_labels)
                            if lbl == "verified_sensor_malfunction"
                        ]
                    )
                )
                if any(lbl == "verified_sensor_malfunction" for lbl in known_labels)
                else 0.0,
                4,
            ),
        },
        "metrics": {
            "overall_anomalies": overall_metrics,
            "pollution_events_only": pollution_metrics,
            "sensor_malfunctions_only": sensor_metrics,
        },
        "limitations": limitations,
    }


def summarize_score_distribution(
    scores: Sequence[float],
    preds: Sequence[int],
    decision_offset: Optional[float] = None,
) -> dict[str, Any]:
    """Summarize Isolation Forest decision_function score distribution and anomaly counts."""
    scores_arr = np.asarray(scores, dtype=float)
    preds_arr = np.asarray(preds, dtype=int)
    n = int(len(scores_arr))
    if n == 0:
        return {
            "total_samples": 0,
            "flagged_count": 0,
            "normal_count": 0,
            "flagged_rate": 0.0,
            "decision_offset": decision_offset,
        }

    flagged_scores = scores_arr[preds_arr == 1]
    normal_scores = scores_arr[preds_arr == 0]
    flagged_count = int(np.sum(preds_arr == 1))

    return {
        "total_samples": n,
        "flagged_count": flagged_count,
        "normal_count": n - flagged_count,
        "flagged_rate": round(flagged_count / n, 4),
        "decision_offset": round(float(decision_offset), 4)
        if decision_offset is not None
        else None,
        "score_min": round(float(np.min(scores_arr)), 4),
        "score_p01": round(float(np.percentile(scores_arr, 1)), 4),
        "score_p05": round(float(np.percentile(scores_arr, 5)), 4),
        "score_p10": round(float(np.percentile(scores_arr, 10)), 4),
        "score_p50": round(float(np.percentile(scores_arr, 50)), 4),
        "score_max": round(float(np.max(scores_arr)), 4),
        "score_mean": round(float(np.mean(scores_arr)), 4),
        "score_std": round(float(np.std(scores_arr)), 4),
        "mean_flagged_score": round(float(np.mean(flagged_scores)), 4)
        if len(flagged_scores)
        else None,
        "mean_normal_score": round(float(np.mean(normal_scores)), 4)
        if len(normal_scores)
        else None,
    }


def run_contamination_study(
    X_train_scaled: np.ndarray,
    X_val_scaled: np.ndarray,
    candidates: Sequence[float],
    configured_contamination: float,
    transformer: AnomalyFeatureTransformer,
    feature_config: FeatureConfig,
    verified_val_bundle: Optional[dict[str, Any]] = None,
    causal_context_records: Optional[list[dict[str, Any]]] = None,
    random_state: int = 42,
) -> dict[str, Any]:
    """
    Evaluate candidate contamination values strictly on validation data
    (never touching final test data).

    - Compares anomaly counts and score distributions on the validation slice.
    - When independently verified validation labels are available, compares
      precision, recall, F1-score, and false positive rate and selects the
      highest-F1 threshold (breaking ties by lowest FPR).
    - When verified labels are unavailable, reports the comparison as exploratory,
      retains `configured_contamination` from application settings, and never
      claims an optimal contamination or assumes 4% is the true frequency.
    """
    candidate_results: list[dict[str, Any]] = []
    has_verified_val = False

    for c in candidates:
        if not (0.0 < float(c) <= 0.5):
            raise ValueError(f"Contamination candidate must be in (0, 0.5], got {c}")

        model = IsolationForest(
            n_estimators=200,
            contamination=float(c),
            max_samples="auto",
            random_state=random_state,
        )
        model.fit(X_train_scaled)

        val_scores = model.decision_function(X_val_scaled)
        val_preds = (model.predict(X_val_scaled) == -1).astype(int)
        dist = summarize_score_distribution(
            val_scores, val_preds, decision_offset=float(model.offset_)
        )

        entry: dict[str, Any] = {
            "contamination": float(c),
            "validation_distribution": dist,
            "verified_validation_metrics": None,
        }

        if verified_val_bundle is not None:
            v_eval = evaluate_against_verified_dataset(
                model=model,
                transformer=transformer,
                feature_config=feature_config,
                eval_bundle=verified_val_bundle,
                causal_context_records=causal_context_records,
            )
            if v_eval.get("evaluation_status") == "verified_evaluation_complete":
                has_verified_val = True
                overall = v_eval["metrics"]["overall_anomalies"]
                entry["verified_validation_metrics"] = {
                    "known_verified_rows": v_eval["dataset_size"]["known_verified_rows"],
                    "precision": overall["precision"],
                    "recall": overall["recall"],
                    "f1_score": overall["f1_score"],
                    "false_positive_rate": overall["false_positive_rate"],
                    "false_negative_rate": overall["false_negative_rate"],
                    "confusion_matrix": overall["confusion_matrix"],
                }

        candidate_results.append(entry)

    if has_verified_val:
        scored_candidates = [
            item
            for item in candidate_results
            if item["verified_validation_metrics"] is not None
        ]

        def _val_rank(item: dict[str, Any]) -> tuple[float, float, float]:
            m = item["verified_validation_metrics"]
            f1 = m["f1_score"] if m["f1_score"] is not None else -1.0
            fpr = m["false_positive_rate"] if m["false_positive_rate"] is not None else 1.0
            dist_from_cfg = abs(item["contamination"] - configured_contamination)
            return (f1, -fpr, -dist_from_cfg)

        best = max(scored_candidates, key=_val_rank)
        selected_contamination = float(best["contamination"])
        best_m = best["verified_validation_metrics"]
        selection_status = "selected_on_verified_validation"
        selection_rationale = (
            f"Selected contamination={selected_contamination} based on independently verified "
            f"validation data (F1={best_m['f1_score']}, Precision={best_m['precision']}, "
            f"Recall={best_m['recall']}, FPR={best_m['false_positive_rate']}). "
            "Final test observations remained strictly excluded during selection."
        )
    else:
        selected_contamination = float(configured_contamination)
        selection_status = "exploratory_pending_verified_labels"
        selection_rationale = (
            f"Independently verified validation labels are unavailable; this contamination "
            f"comparison across {list(candidates)} is strictly exploratory and no optimal "
            f"value is claimed. Retained configured AIRZA_ANOMALY_CONTAMINATION={selected_contamination} "
            "as a conservative prior (rather than assuming 4% reflects true real-world anomaly "
            "frequency or choosing a value for a target anomaly count) until verified labels are added."
        )

    return {
        "selection_status": selection_status,
        "selected_contamination": selected_contamination,
        "configured_contamination": float(configured_contamination),
        "selection_rationale": selection_rationale,
        "candidates": candidate_results,
    }
