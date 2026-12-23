from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from app.core.config import settings
from app.ingestion.cpcb_client import fetch_cpcb_city_data
from app.ingestion.openaq_client import fetch_openaq_city_data
from app.ingestion.openmeteo_client import fetch_openmeteo_air_quality_history
from app.ingestion.weather_client import (
    WeatherObservationSet,
    fetch_openmeteo_weather_for_coords,
)
from app.ml.data.city_config import CityConfig, get_city_config
from app.ml.data.schemas import CANONICAL_COLUMNS, IngestionSourceReport
from app.processing.cleaning import align_weather_to_pollution_records, clean_pollution_records
from app.processing.validation import haversine_km


def _write_csv(path: Path, records: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            row = {col: ("" if rec.get(col) is None else rec.get(col)) for col in columns}
            writer.writerow(row)


def _read_csv(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows: list[dict[str, Any]] = []
        for row in reader:
            parsed = dict(row)
            for key, val in list(parsed.items()):
                if val == "":
                    parsed[key] = None
            rows.append(parsed)
        return rows


def _cluster_station_coords(
    records: list[dict[str, Any]],
    default_lat: float,
    default_lon: float,
    cluster_radius_km: float = 10.0,
) -> list[tuple[float, float]]:
    """Group station coordinates within `cluster_radius_km` to avoid redundant weather fetches."""
    clusters: list[tuple[float, float]] = [(default_lat, default_lon)]
    for rec in records:
        try:
            lat = float(rec["latitude"])
            lon = float(rec["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if all(haversine_km(lat, lon, clat, clon) > cluster_radius_km for clat, clon in clusters):
            clusters.append((lat, lon))
    return clusters


async def download_city_pollution_data(
    city_slug: str = "ahmedabad",
    days: int = 180,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    include_cpcb: bool = True,
    include_openaq: bool = True,
    include_openmeteo: bool = True,
    include_weather: bool = True,
    openaq_location_ids: Optional[list[int]] = None,
    max_openaq_stations: int = 5,
    source_mode: str = "all_sources",
) -> dict[str, Any]:
    """
    Download real historical air-quality and weather data into data/raw/<city_slug>/,
    aligning weather causally and geographically per station coordinate cluster.
    """
    city_cfg: CityConfig = get_city_config(city_slug)

    if end_date is None:
        end_dt = datetime.now(timezone.utc).date()
        end_date = end_dt.isoformat()
    else:
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()

    if start_date is None:
        start_dt = end_dt - timedelta(days=max(1, days))
        start_date = start_dt.isoformat()

    raw_dir = settings.raw_data_dir / city_cfg.slug
    raw_dir.mkdir(parents=True, exist_ok=True)
    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    reports: list[IngestionSourceReport] = []
    source_batches: list[tuple[str, str, list[dict[str, Any]], IngestionSourceReport]] = []

    if include_cpcb:
        cpcb_rows, cpcb_report = await fetch_cpcb_city_data(city_cfg=city_cfg)
        if cpcb_rows:
            source_batches.append(("cpcb", f"cpcb_{run_stamp}.csv", cpcb_rows, cpcb_report))
        else:
            reports.append(cpcb_report)

    if include_openaq:
        openaq_rows, openaq_report = await fetch_openaq_city_data(
            city_cfg=city_cfg,
            start_date=start_date,
            end_date=end_date,
            location_ids=openaq_location_ids,
            max_stations=max_openaq_stations,
        )
        if openaq_rows:
            source_batches.append(
                ("openaq", f"openaq_{run_stamp}.csv", openaq_rows, openaq_report)
            )
        else:
            reports.append(openaq_report)

    has_ground_data = len(source_batches) > 0
    should_fetch_cams = include_openmeteo and (
        source_mode == "all_sources"
        or (source_mode == "ground_preferred" and not has_ground_data)
    )
    if should_fetch_cams:
        om_rows, om_report = await fetch_openmeteo_air_quality_history(
            city_cfg=city_cfg,
            start_date=start_date,
            end_date=end_date,
        )
        if om_rows:
            source_batches.append(
                ("openmeteo", f"openmeteo_aq_{run_stamp}.csv", om_rows, om_report)
            )
        else:
            reports.append(om_report)
    elif include_openmeteo and source_mode == "ground_preferred" and has_ground_data:
        reports.append(
            IngestionSourceReport(
                source="open_meteo_air_quality",
                status="skipped",
                message="Skipped gridded CAMS download because ground-station data was collected (source_mode=ground_preferred).",
            )
        )

    weather_sets: list[WeatherObservationSet] = []
    if include_weather:
        all_rows = [row for _, _, rows, _ in source_batches for row in rows]
        coord_clusters = _cluster_station_coords(
            all_rows,
            default_lat=city_cfg.latitude,
            default_lon=city_cfg.longitude,
        )
        for clat, clon in coord_clusters:
            wset, w_report = await fetch_openmeteo_weather_for_coords(
                latitude=clat,
                longitude=clon,
                start_date=start_date,
                end_date=end_date,
                tz_name=city_cfg.timezone,
            )
            reports.append(w_report)
            if wset is not None:
                weather_sets.append(wset)

    alignment_summary: dict[str, dict[str, int]] = {}
    for batch_name, filename, rows, report in source_batches:
        if weather_sets:
            enriched_rows, align_stats = align_weather_to_pollution_records(
                records=rows,
                weather_sets=weather_sets,
                tz_name=city_cfg.timezone,
                max_distance_km=settings.max_weather_station_distance_km,
                max_lag_minutes=settings.max_weather_time_lag_minutes,
            )
            alignment_summary[batch_name] = align_stats
        else:
            enriched_rows = rows

        out_path = raw_dir / filename
        _write_csv(out_path, enriched_rows, CANONICAL_COLUMNS)
        report.raw_file = str(out_path)
        reports.append(report)

    manifest = {
        "city": city_cfg.city,
        "state": city_cfg.state,
        "slug": city_cfg.slug,
        "latitude": city_cfg.latitude,
        "longitude": city_cfg.longitude,
        "timezone": city_cfg.timezone,
        "date_range": {"start": start_date, "end": end_date},
        "weather_alignment_policy": {
            "max_distance_km": settings.max_weather_station_distance_km,
            "max_causal_lag_minutes": settings.max_weather_time_lag_minutes,
            "allow_future_weather": False,
        },
        "weather_alignment_stats": alignment_summary,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "sources": [r.to_dict() for r in reports],
    }
    manifest_path = raw_dir / f"manifest_{run_stamp}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return manifest


def prepare_city_anomaly_dataset(
    city_slug: str = "ahmedabad",
    ground_only: bool = False,
) -> dict[str, Any]:
    """
    Read raw CSVs from data/raw/<city_slug>/, run cleaning & validation
    (preserving units, normalizing timezones, and never fabricating missing values),
    and write the processed dataset and quality report into data/processed/<city_slug>/.

    If `ground_only=True`, excludes gridded CAMS model estimates so training uses
    physical monitoring-station measurements exclusively.
    """
    city_cfg = get_city_config(city_slug)
    raw_dir = settings.raw_data_dir / city_cfg.slug
    if not raw_dir.exists():
        raise FileNotFoundError(
            f"Raw data directory not found: {raw_dir}. Run scripts/download_pollution_data.py first."
        )

    raw_csvs = sorted(raw_dir.glob("*.csv"))
    if not raw_csvs:
        raise FileNotFoundError(
            f"No raw CSV files found in {raw_dir}. Run scripts/download_pollution_data.py first."
        )

    raw_records: list[dict[str, Any]] = []
    for path in raw_csvs:
        raw_records.extend(_read_csv(path))

    if ground_only:
        raw_records = [
            r
            for r in raw_records
            if str(r.get("source_type") or "") != "gridded_cams_reanalysis"
        ]
        if not raw_records:
            raise ValueError(
                f"No ground-station records available in {raw_dir} when ground_only=True."
            )

    cleaned_records, quality_report = clean_pollution_records(
        raw_records=raw_records,
        tz_name=city_cfg.timezone,
    )

    processed_dir = settings.processed_data_dir / city_cfg.slug
    processed_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = processed_dir / "anomaly_dataset.csv"
    _write_csv(dataset_path, cleaned_records, CANONICAL_COLUMNS)

    report_payload = {
        "city": city_cfg.city,
        "state": city_cfg.state,
        "slug": city_cfg.slug,
        "processed_at_utc": datetime.now(timezone.utc).isoformat(),
        "raw_files": [str(p) for p in raw_csvs],
        "output_dataset": str(dataset_path),
        **quality_report,
    }
    report_path = processed_dir / "quality_report.json"
    report_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    return {
        "dataset_path": str(dataset_path),
        "quality_report_path": str(report_path),
        "quality_report": report_payload,
        "sample_records": cleaned_records[:5],
    }
