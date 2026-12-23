from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.ml.training.train_anomaly import train_and_save_anomaly_model


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate Isolation Forest contamination candidates on validation split."
    )
    parser.add_argument(
        "--city",
        default=settings.default_city,
        help="Processed city slug (default: ahmedabad).",
    )
    parser.add_argument(
        "--save-model",
        action="store_true",
        help="Persist retrained artifact alongside the contamination report.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    bundle = train_and_save_anomaly_model(
        city_slug=args.city,
        save_artifact=args.save_model,
    )

    report = {
        "city": args.city,
        "split_policy": bundle["model_params"]["split_policy"],
        "split_sizes": {
            "train": bundle["model_params"]["trained_samples"],
            "validation": bundle["model_params"]["validation_samples"],
            "final_test": bundle["model_params"]["final_test_samples"],
        },
        "split_boundaries": {
            "train_start": bundle["model_params"]["train_start_timestamp"],
            "train_end": bundle["model_params"]["train_end_timestamp"],
            "validation_end": bundle["model_params"]["validation_end_timestamp"],
            "final_test_end": bundle["model_params"]["final_test_end_timestamp"],
        },
        "selected_feature_config": bundle["model_params"]["selected_feature_config"],
        "feature_columns": bundle["feature_columns"],
        "contamination_study": bundle["contamination_study"],
        "final_heldout_test_diagnostics": bundle["metrics"],
        "verified_final_test_evaluation": bundle["verified_evaluation"],
    }

    out_dir = settings.evaluation_data_dir / args.city
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "contamination_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Saved contamination report to: {out_path}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
