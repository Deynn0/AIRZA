from __future__ import annotations

import csv
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.ml.data.city_config import CityConfig
from app.ml.data.schemas import IngestionSourceReport
from app.processing.validation import (
    haversine_km,
    normalize_timestamp,
    validate_pollutant_value,
)

logger = get_logger(__name__)

CPCB_COLUMN_ALIASES: dict[str, str] = {
    "from date": "timestamp",
    "date": "timestamp",
    "timestamp": "timestamp",
    "sampling date": "timestamp",
    "pm2.5": "PM2.5",
    "pm2_5": "PM2.5",
    "pm10": "PM10",
    "no2": "NO2",
    "so2": "SO2",
    "co": "CO",
    "ozone": "O3",
    "o3": "O3",
}


def _parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"na", "n/a", "null", "none", "nan", "-"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _ingest_local_cpcb_csvs(city_cfg: CityConfig) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Read manually downloaded official CPCB CCR/CAAQMS CSV files from
    data/raw/cpcb_manual/<city_slug>/.
    """
    city_dir = settings.cpcb_drop_dir / city_cfg.slug
    if not city_dir.exists():
        return [], []

    csv_files = sorted(city_dir.glob("*.csv"))
    if not csv_files:
        return [], []

    collected_at = datetime.now(timezone.utc).isoformat()
    records: list[dict[str, Any]] = []
    files_used: list[str] = []

    for csv_path in csv_files:
        files_used.append(str(csv_path))
        station_name = csv_path.stem.replace("_", " ").strip()
        station_id = f"cpcb_csv_{city_cfg.slug}_{csv_path.stem.lower()}"

        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                continue

            col_map: dict[str, str] = {}
            for raw_col in reader.fieldnames:
                norm = raw_col.strip().lower()
                for alias, target in CPCB_COLUMN_ALIASES.items():
                    if norm == alias or norm.startswith(f"{alias} "):
                        col_map[raw_col] = target
                        break

            for row in reader:
                mapped: dict[str, Any] = {
                    "timestamp": None,
                    "station_id": row.get("station_id") or station_id,
                    "station_name": row.get("station_name") or station_name,
                    "city": city_cfg.city,
                    "state": city_cfg.state,
                    "latitude": _parse_float(row.get("latitude")) or city_cfg.latitude,
                    "longitude": _parse_float(row.get("longitude")) or city_cfg.longitude,
                    "PM2.5": None,
                    "PM2.5_unit": "µg/m³",
                    "PM10": None,
                    "PM10_unit": "µg/m³",
                    "NO2": None,
                    "NO2_unit": "µg/m³",
                    "SO2": None,
                    "SO2_unit": "µg/m³",
                    "CO": None,
                    "CO_unit": "mg/m³",
                    "O3": None,
                    "O3_unit": "µg/m³",
                    "source": "cpcb_csv",
                    "source_type": "government_monitoring_station",
                    "collected_at": collected_at,
                }
                for raw_col, target in col_map.items():
                    if target == "timestamp":
                        mapped["timestamp"] = row.get(raw_col)
                    else:
                        mapped[target] = _parse_float(row.get(raw_col))

                if mapped["timestamp"]:
                    records.append(mapped)

    return records, files_used


async def fetch_cpcb_city_data(
    city_cfg: CityConfig,
    limit: int = 1000,
) -> tuple[list[dict[str, Any]], IngestionSourceReport]:
    """
    Attempt to retrieve CPCB monitoring station records via:
      1. Local official CPCB CSV exports in data/raw/cpcb_manual/<city_slug>/
      2. Official data.gov.in CPCB CAAQMS API (if DATA_GOV_IN_API_KEY is configured)

    Does NOT scrape protected CPCB web pages or fabricate records.
    """
    local_records, local_files = _ingest_local_cpcb_csvs(city_cfg)
    if local_records:
        stations = {r["station_id"] for r in local_records}
        return local_records, IngestionSourceReport(
            source="cpcb_csv",
            status="ok",
            records_collected=len(local_records),
            stations_count=len(stations),
            message=f"Loaded {len(local_records)} records from {len(local_files)} CPCB CSV export(s).",
        )

    api_key = settings.data_gov_in_api_key
    if not api_key:
        return [], IngestionSourceReport(
            source="cpcb",
            status="unavailable",
            message=(
                "DATA_GOV_IN_API_KEY is not set in backend/.env and no official CPCB CSV exports "
                f"were found in {settings.cpcb_drop_dir / city_cfg.slug}."
            ),
        )

    params = {
        "api-key": api_key,
        "format": "json",
        "limit": limit,
        "filters[country]": "India",
        "filters[state]": city_cfg.state,
        "filters[city]": city_cfg.city,
    }

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.get(settings.cpcb_datagovin_url, params=params)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        return [], IngestionSourceReport(
            source="cpcb_datagovin",
            status="error",
            message=f"data.gov.in CPCB API request failed: {exc}",
        )

    raw_rows = payload.get("records") or []
    if not raw_rows:
        return [], IngestionSourceReport(
            source="cpcb_datagovin",
            status="unavailable",
            message=f"data.gov.in returned 0 CPCB records for {city_cfg.city}, {city_cfg.state}.",
        )

    # Pivot per-station pollutant rows from data.gov.in into canonical wide records
    collected_at = datetime.now(timezone.utc).isoformat()
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    pollutant_map = {
        "PM2.5": ("PM2.5", "µg/m³"),
        "PM10": ("PM10", "µg/m³"),
        "NO2": ("NO2", "µg/m³"),
        "SO2": ("SO2", "µg/m³"),
        "CO": ("CO", "mg/m³"),
        "OZONE": ("O3", "µg/m³"),
        "O3": ("O3", "µg/m³"),
    }

    for row in raw_rows:
        station_name = str(row.get("station") or "").strip()
        last_update = str(row.get("last_update") or "").strip()
        if not station_name or not last_update:
            continue

        station_id = f"cpcb_{city_cfg.slug}_{station_name.lower().replace(' ', '_')}"
        key = (station_id, last_update)
        if key not in grouped:
            grouped[key] = {
                "timestamp": last_update,
                "station_id": station_id,
                "station_name": station_name,
                "city": row.get("city") or city_cfg.city,
                "state": row.get("state") or city_cfg.state,
                "latitude": _parse_float(row.get("latitude")) or city_cfg.latitude,
                "longitude": _parse_float(row.get("longitude")) or city_cfg.longitude,
                "PM2.5": None,
                "PM2.5_unit": "µg/m³",
                "PM10": None,
                "PM10_unit": "µg/m³",
                "NO2": None,
                "NO2_unit": "µg/m³",
                "SO2": None,
                "SO2_unit": "µg/m³",
                "CO": None,
                "CO_unit": "mg/m³",
                "O3": None,
                "O3_unit": "µg/m³",
                "source": "cpcb_datagovin",
                "source_type": "government_monitoring_station",
                "collected_at": collected_at,
            }

        pid = str(row.get("pollutant_id") or "").strip().upper()
        if pid in pollutant_map:
            col, default_unit = pollutant_map[pid]
            val = _parse_float(row.get("avg_value"))
            grouped[key][col] = val
            grouped[key][f"{col}_unit"] = default_unit

    records = list(grouped.values())
    stations = {r["station_id"] for r in records}
    return records, IngestionSourceReport(
        source="cpcb_datagovin",
        status="ok",
        records_collected=len(records),
        stations_count=len(stations),
        message=f"Fetched {len(records)} station snapshot rows from data.gov.in CPCB API.",
    )


DATAGOV_POLLUTANT_MAP: dict[str, tuple[str, str]] = {
    "PM2.5": ("PM2.5", "µg/m³"),
    "PM10": ("PM10", "µg/m³"),
    "NO2": ("NO2", "µg/m³"),
    "SO2": ("SO2", "µg/m³"),
    "CO": ("CO", "mg/m³"),
    "OZONE": ("O3", "µg/m³"),
    "O3": ("O3", "µg/m³"),
    "NH3": ("NH3", "µg/m³"),
}


def _normalize_indian_state_for_datagovin(state_name: Optional[str]) -> Optional[str]:
    if not state_name:
        return None
    cleaned = state_name.strip()
    lower = cleaned.casefold()
    if "delhi" in lower:
        return "Delhi"
    if lower in {"nct of delhi", "national capital territory of delhi"}:
        return "Delhi"
    return cleaned


def _valid_wgs84(lat: Optional[float], lon: Optional[float]) -> bool:
    if lat is None or lon is None:
        return False
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and (-90.0 <= lat <= 90.0)
        and (-180.0 <= lon <= 180.0)
    )


async def discover_cpcb_nearby_stations(
    latitude: float,
    longitude: float,
    radius_km: float = 25.0,
    state_hint: Optional[str] = None,
    limit: int = 15,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Discover nearby CPCB CAAQMS stations via official data.gov.in resource.
    Strictly preserves coordinate availability (never substitutes search coordinates),
    separates listed pollutant metadata from valid observed avg_value readings, and
    handles API timeouts/unavailability cleanly.
    """
    api_key = settings.data_gov_in_api_key
    if not api_key:
        return [], {
            "provider": "cpcb_datagovin",
            "status": "unavailable",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": "DATA_GOV_IN_API_KEY is not configured.",
        }

    params: dict[str, Any] = {
        "api-key": api_key,
        "format": "json",
        "limit": max(500, min(2000, limit * 50)),
        "filters[country]": "India",
    }
    norm_state = _normalize_indian_state_for_datagovin(state_hint)
    if norm_state:
        params["filters[state]"] = norm_state

    try:
        async with httpx.AsyncClient(timeout=settings.station_provider_timeout_seconds) as client:
            resp = await client.get(settings.cpcb_datagovin_url, params=params)
            if resp.status_code in {401, 403}:
                return [], {
                    "provider": "cpcb_datagovin",
                    "status": "error",
                    "stations_found": 0,
                    "stations_within_radius": 0,
                    "skipped_missing_coordinates": 0,
                    "message": f"data.gov.in authentication failed ({resp.status_code}).",
                }
            if resp.status_code == 429:
                return [], {
                    "provider": "cpcb_datagovin",
                    "status": "error",
                    "stations_found": 0,
                    "stations_within_radius": 0,
                    "skipped_missing_coordinates": 0,
                    "message": "data.gov.in CPCB API rate limit exceeded (429).",
                }
            resp.raise_for_status()
            payload = resp.json()
    except httpx.TimeoutException:
        return [], {
            "provider": "cpcb_datagovin",
            "status": "error",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": "data.gov.in CPCB API request timed out.",
        }
    except Exception as exc:
        logger.warning("data.gov.in CPCB station discovery failed: %s", exc)
        return [], {
            "provider": "cpcb_datagovin",
            "status": "error",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": f"data.gov.in CPCB API failed: {exc}",
        }

    raw_rows = payload.get("records") or []
    if not raw_rows:
        return [], {
            "provider": "cpcb_datagovin",
            "status": "empty",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": (
                f"data.gov.in returned 0 CPCB records"
                + (f" for state={norm_state}." if norm_state else ".")
            ),
        }

    # Aggregate pollutant rows per unique CPCB station
    grouped: dict[str, dict[str, Any]] = {}
    skipped_missing_coords = 0
    seen_missing_keys: set[str] = set()

    for row in raw_rows:
        station_name = str(row.get("station") or "").strip()
        if not station_name:
            continue

        city_val = (str(row.get("city") or "").strip()) or None
        state_val = (str(row.get("state") or "").strip()) or None
        slug_key = f"{station_name}|{city_val or ''}|{state_val or ''}".casefold()

        s_lat = _parse_float(row.get("latitude"))
        s_lon = _parse_float(row.get("longitude"))
        if not _valid_wgs84(s_lat, s_lon):
            if slug_key not in seen_missing_keys:
                seen_missing_keys.add(slug_key)
                skipped_missing_coords += 1
            continue

        dist_km = round(haversine_km(latitude, longitude, float(s_lat), float(s_lon)), 2)
        if dist_km > radius_km:
            continue

        if slug_key not in grouped:
            safe_slug = "".join(c if c.isalnum() else "_" for c in station_name.lower()).strip("_")
            grouped[slug_key] = {
                "station_id": f"cpcb_dg_{safe_slug}",
                "provider_station_id": station_name,
                "station_name": station_name,
                "provider": "cpcb_datagovin",
                "upstream_provider": "CPCB",
                "owner": "Central Pollution Control Board / State PCB",
                "source_type": "government_monitoring_station",
                "latitude": round(float(s_lat), 6),
                "longitude": round(float(s_lon), 6),
                "distance_km": dist_km,
                "city": city_val,
                "state": state_val,
                "locality": None,
                "is_monitor": True,
                "is_mobile": False,
                "available_pollutants": [],
                "sensors_count": 0,
                "reporting_pollutants": [],
                "latest_measurements": {},
                "latest_measurement_at": None,
                "metadata_last_seen_at": None,
                "measurements_fetched": True,
            }

        entry = grouped[slug_key]
        raw_pid = str(row.get("pollutant_id") or "").strip().upper()
        if raw_pid not in DATAGOV_POLLUTANT_MAP:
            continue

        pollutant_label, unit = DATAGOV_POLLUTANT_MAP[raw_pid]
        if pollutant_label not in entry["available_pollutants"]:
            entry["available_pollutants"].append(pollutant_label)
            entry["sensors_count"] = len(entry["available_pollutants"])

        obs_ts = normalize_timestamp(row.get("last_update"))
        if obs_ts and (entry["metadata_last_seen_at"] is None or obs_ts > entry["metadata_last_seen_at"]):
            entry["metadata_last_seen_at"] = obs_ts

        raw_val = row.get("avg_value")
        if pollutant_label in {"PM2.5", "PM10", "NO2", "SO2", "CO", "O3"}:
            clean_val, is_invalid = validate_pollutant_value(pollutant_label, raw_val, unit=unit)
        else:
            parsed_num = _parse_float(raw_val)
            is_invalid = parsed_num is None or not math.isfinite(parsed_num) or parsed_num < 0.0
            clean_val = round(parsed_num, 4) if (parsed_num is not None and not is_invalid) else None

        if not is_invalid and clean_val is not None and obs_ts is not None:
            entry["latest_measurements"][pollutant_label] = {
                "pollutant": pollutant_label,
                "value": clean_val,
                "unit": unit,
                "observed_at": obs_ts,
                "sensor_id": None,
            }
            if pollutant_label not in entry["reporting_pollutants"]:
                entry["reporting_pollutants"].append(pollutant_label)
            if entry["latest_measurement_at"] is None or obs_ts > entry["latest_measurement_at"]:
                entry["latest_measurement_at"] = obs_ts

    stations = list(grouped.values())
    for st in stations:
        st["reporting_pollutants"] = sorted(st["reporting_pollutants"])
    stations.sort(key=lambda s: float(s["distance_km"]))

    return stations, {
        "provider": "cpcb_datagovin",
        "status": "ok" if stations else "empty",
        "stations_found": len({str(r.get("station") or "").strip() for r in raw_rows if r.get("station")}),
        "stations_within_radius": len(stations),
        "skipped_missing_coordinates": skipped_missing_coords,
        "message": (
            f"Discovered {len(stations)} CPCB station(s) within {radius_km:.1f} km."
            if stations
            else f"No CPCB stations with valid coordinates matched within {radius_km:.1f} km."
        ),
    }


async def fetch_cpcb_historical_for_location(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    radius_km: float = 25.0,
    state_hint: Optional[str] = None,
    pollutants: Optional[list[str]] = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], IngestionSourceReport]:
    """
    Attempt to retrieve CPCB readings for a coordinate window and date range from
    official data.gov.in API. Because data.gov.in exposes only current/latest
    CAAQMS snapshots (not historical time-series archives), records outside
    [start_date, end_date] are filtered out and coverage limitations are
    explicitly reported rather than fabricating history.
    """
    wanted = (
        {p.strip().upper() for p in pollutants if p and p.strip()}
        if pollutants
        else None
    )

    api_key = settings.data_gov_in_api_key
    if not api_key:
        return [], {}, IngestionSourceReport(
            source="cpcb_datagovin",
            status="unavailable",
            message="DATA_GOV_IN_API_KEY is not configured.",
        )

    stations, report = await discover_cpcb_nearby_stations(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        state_hint=state_hint,
        limit=50,
    )
    if report["status"] in {"unavailable", "error"}:
        return [], {}, IngestionSourceReport(
            source="cpcb_datagovin",
            status=report["status"],
            message=report["message"],
        )

    rows: list[dict[str, Any]] = []
    matched_stations: set[str] = set()
    outside_range_count = 0

    for st in stations:
        ext_id = str(st.get("provider_station_id") or "")
        for pollutant, reading in (st.get("latest_measurements") or {}).items():
            if wanted and pollutant.upper() not in wanted:
                continue
            obs_ts = str(reading.get("observed_at") or "")
            date_part = obs_ts[:10]
            if not date_part or date_part < start_date or date_part > end_date:
                outside_range_count += 1
                continue
            matched_stations.add(ext_id)
            rows.append(
                {
                    "timestamp": obs_ts,
                    "timezone": "Asia/Kolkata",
                    "provider": "cpcb_datagovin",
                    "provider_station_id": ext_id,
                    "sensor_id": None,
                    "pollutant": pollutant,
                    "value": reading.get("value"),
                    "unit": reading.get("unit") or "",
                    "observation_category": "ground_station",
                    "measurement_type": "government_monitoring_station",
                    "source_attribution": st.get("owner") or "CPCB / data.gov.in",
                    "source_license": "Open Government Data License India",
                }
            )

    if not rows:
        note = (
            "data.gov.in CPCB API provides only live CAAQMS station snapshots; "
            f"{outside_range_count} snapshot reading(s) fell outside {start_date}..{end_date}."
            if outside_range_count
            else report["message"]
        )
        return [], {"stations": stations}, IngestionSourceReport(
            source="cpcb_datagovin",
            status="unavailable",
            stations_count=0,
            message=note,
        )

    return rows, {"stations": stations}, IngestionSourceReport(
        source="cpcb_datagovin",
        status="ok",
        records_collected=len(rows),
        stations_count=len(matched_stations),
        message=(
            f"Collected {len(rows)} CPCB snapshot reading(s) within {start_date}..{end_date} "
            "from data.gov.in (note: data.gov.in does not serve full multi-day history)."
        ),
    )
