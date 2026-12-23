from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.ml.data.schemas import EVALUATION_COLUMNS
from app.ml.evaluation import (
    evaluate_against_verified_dataset,
    load_verified_evaluation_dataset,
)
from app.ml.features import FeatureConfig
from app.ml.model_registry import ANOMALY_ARTIFACT_PATH, load_anomaly_bundle
from app.ml.training.train_anomaly import load_processed_dataset


def ensure_evaluation_template(city_slug: str) -> Path:
    eval_dir = settings.evaluation_data_dir / city_slug
    eval_dir.mkdir(parents=True, exist_ok=True)
    csv_path = eval_dir / "verified_anomalies.csv"
    if not csv_path.exists():
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(EVALUATION_COLUMNS)
    return csv_path


def run_evaluation(city_slug: str) -> dict:
    eval_csv = ensure_evaluation_template(city_slug)
    bundle = load_anomaly_bundle(ANOMALY_ARTIFACT_PATH)
    model = bundle["model"]
    transformer = bundle["transformer"]
    cfg = FeatureConfig.from_dict(bundle["feature_config"])

    train_end_ts = bundle["model_params"].get("train_end_timestamp")
    train_keys: set[tuple[str, str]] = set()
    context_records: list[dict] = []

    try:
        processed = load_processed_dataset(city_slug)
        split_idx = int(len(processed) * 0.75)
        train_slice = processed[:split_idx]
        if not train_end_ts and train_slice:
            train_end_ts = str(train_slice[-1].get("timestamp") or "")
        train_keys = {
            (str(r.get("station_id") or ""), str(r.get("timestamp") or ""))
            for r in train_slice
        }
        context_records = train_slice[-24:]
    except FileNotFoundError:
        pass

    eval_bundle = load_verified_evaluation_dataset(
        city_slug=city_slug,
        evaluation_path=eval_csv,
        train_end_timestamp=train_end_ts,
        train_observation_keys=train_keys,
    )

    report = evaluate_against_verified_dataset(
        model=model,
        transformer=transformer,
        feature_config=cfg,
        eval_bundle=eval_bundle,
        causal_context_records=context_records,
    )
    report["city"] = city_slug
    report["model_params"] = bundle["model_params"]
    report["unsupervised_holdout_diagnostics"] = bundle["metrics"]

    report_path = settings.evaluation_data_dir / city_slug / "evaluation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate AIRZA Isolation Forest against independently verified observations."
    )
    parser.add_argument(
        "--city",
        default=settings.default_city,
        help="City slug (default: ahmedabad).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    result = run_evaluation(args.city)
    print(json.dumps(result, indent=2))
