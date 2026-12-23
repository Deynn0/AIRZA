from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ml.data.city_config import list_supported_cities
from app.ml.data.pipeline import download_city_pollution_data


def parse_args() -> argparse.Namespace:
    cities = ", ".join(c.slug for c in list_supported_cities())
    parser = argparse.ArgumentParser(
        description="Download real historical air-quality and weather data into data/raw/."
    )
    parser.add_argument(
        "--city",
        default="ahmedabad",
        help=f"Configured city slug (default: ahmedabad). Available: {cities}",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=180,
        help="Number of past days to download if --start-date is omitted (default: 180).",
    )
    parser.add_argument("--start-date", default=None, help="Start date YYYY-MM-DD.")
    parser.add_argument("--end-date", default=None, help="End date YYYY-MM-DD.")
    parser.add_argument(
        "--openaq-location-ids",
        default="",
        help="Comma-separated OpenAQ location IDs.",
    )
    parser.add_argument(
        "--max-openaq-stations",
        type=int,
        default=5,
        help="Maximum number of prioritized OpenAQ ground stations to download (default: 5).",
    )
    parser.add_argument(
        "--source-mode",
        choices=["ground_preferred", "ground_only", "all_sources"],
        default="ground_preferred",
        help="Prefer physical ground stations, ground only, or download all sources separately.",
    )
    parser.add_argument("--skip-cpcb", action="store_true", help="Skip CPCB ingestion.")
    parser.add_argument("--skip-openaq", action="store_true", help="Skip OpenAQ ingestion.")
    parser.add_argument("--skip-openmeteo", action="store_true", help="Skip Open-Meteo AQ.")
    parser.add_argument("--skip-weather", action="store_true", help="Skip weather history.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    loc_ids = [
        int(item.strip())
        for item in args.openaq_location_ids.split(",")
        if item.strip().isdigit()
    ]

    manifest = asyncio.run(
        download_city_pollution_data(
            city_slug=args.city,
            days=args.days,
            start_date=args.start_date,
            end_date=args.end_date,
            include_cpcb=not args.skip_cpcb,
            include_openaq=not args.skip_openaq,
            include_openmeteo=(
                not args.skip_openmeteo and args.source_mode != "ground_only"
            ),
            include_weather=not args.skip_weather,
            openaq_location_ids=loc_ids or None,
            max_openaq_stations=args.max_openaq_stations,
            source_mode=args.source_mode,
        )
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
