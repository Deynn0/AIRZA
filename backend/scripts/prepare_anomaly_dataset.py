from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ml.data.city_config import list_supported_cities
from app.ml.data.pipeline import prepare_city_anomaly_dataset


def parse_args() -> argparse.Namespace:
    cities = ", ".join(c.slug for c in list_supported_cities())
    parser = argparse.ArgumentParser(
        description="Clean raw pollution data into data/processed/ and output data quality stats."
    )
    parser.add_argument(
        "--city",
        default="ahmedabad",
        help=f"Configured city slug (default: ahmedabad). Available: {cities}",
    )
    parser.add_argument(
        "--ground-only",
        action="store_true",
        help="Exclude gridded CAMS model estimates and keep physical monitoring stations only.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = prepare_city_anomaly_dataset(
        city_slug=args.city,
        ground_only=args.ground_only,
    )
    print("=== DATA QUALITY REPORT ===")
    print(json.dumps(result["quality_report"], indent=2))
    print("\n=== SAMPLE CLEANED RECORDS (FIRST 5) ===")
    print(json.dumps(result["sample_records"], indent=2))


if __name__ == "__main__":
    main()
