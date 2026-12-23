from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Optional

from app.ml.data.schemas import POLLUTANT_FIELDS, WEATHER_DEFAULT_UNITS, WEATHER_FIELDS
from app.processing.validation import (
    has_any_pollutant,
    haversine_km,
    normalize_timestamp,
    validate_pollutant_value,
    validate_weather_value,
)


def _count_non_null_pollutants(rec: dict[str, Any]) -> int:
    return sum(1 for col in POLLUTANT_FIELDS if rec.get(col) is not None)


def align_weather_to_pollution_records(
    records: list[dict[str, Any]],
    weather_sets: list[Any],
    tz_name: str = "Asia/Kolkata",
    max_distance_km: float = 25.0,
    max_lag_minutes: int = 60,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Causally and geographically align weather observations to pollution records.

    Rules:
      1. Geographic guard: only consider weather sets within `max_distance_km`
         of the pollution station's (latitude, longitude). Unrelated distant weather
         stations are never joined.
      2. Causal temporal guard: only match weather observations with
         `weather_ts <= pollution_ts` and `(pollution_ts - weather_ts) <= max_lag_minutes`.
         Future weather observations are never used.
      3. Sampling frequency handling: 15-min/30-min/irregular pollution readings
         receive the latest causal hourly weather observation within `max_lag_minutes`.
    """
    stats = {
        "weather_matched_count": 0,
        "weather_unmatched_future_or_gap": 0,
        "weather_rejected_distance_count": 0,
        "weather_missing_coords_or_ts": 0,
    }

    if not records or not weather_sets:
        return [dict(r) for r in records], stats

    # Precompute epoch arrays for each WeatherObservationSet
    indexed_sets = []
    for wset in weather_sets:
        epochs = [item[0] for item in wset.observations]
        indexed_sets.append((wset, epochs))

    max_lag_sec = max(0, max_lag_minutes) * 60.0
    aligned: list[dict[str, Any]] = []

    for rec in records:
        out = dict(rec)
        norm_ts = normalize_timestamp(out.get("timestamp"), tz_name=tz_name)
        if norm_ts is None:
            stats["weather_missing_coords_or_ts"] += 1
            aligned.append(out)
            continue

        try:
            lat = float(out["latitude"])
            lon = float(out["longitude"])
        except (KeyError, TypeError, ValueError):
            stats["weather_missing_coords_or_ts"] += 1
            aligned.append(out)
            continue

        p_epoch = datetime.fromisoformat(norm_ts).astimezone(timezone.utc).timestamp()

        # Select geographically nearest weather observation set within max_distance_km
        nearest = None
        nearest_dist = float("inf")
        for wset, epochs in indexed_sets:
            if not epochs:
                continue
            dist = haversine_km(lat, lon, wset.latitude, wset.longitude)
            if dist < nearest_dist:
                nearest_dist = dist
                nearest = (wset, epochs)

        if nearest is None or nearest_dist > max_distance_km:
            stats["weather_rejected_distance_count"] += 1
            aligned.append(out)
            continue

        wset, epochs = nearest
        # Find rightmost observation with w_epoch <= p_epoch (strictly causal)
        pos = bisect_right(epochs, p_epoch) - 1
        if pos < 0:
            stats["weather_unmatched_future_or_gap"] += 1
            aligned.append(out)
            continue

        w_epoch, w_ts, w_obs = wset.observations[pos]
        if (p_epoch - w_epoch) > max_lag_sec:
            stats["weather_unmatched_future_or_gap"] += 1
            aligned.append(out)
            continue

        for col in WEATHER_FIELDS:
            out[col] = w_obs.get(col)
            out[f"{col}_unit"] = w_obs.get(f"{col}_unit", WEATHER_DEFAULT_UNITS[col])

        out["weather_timestamp"] = w_ts
        out["weather_latitude"] = w_obs.get("weather_latitude", wset.latitude)
        out["weather_longitude"] = w_obs.get("weather_longitude", wset.longitude)
        out["weather_distance_km"] = round(nearest_dist, 3)
        out["weather_source"] = w_obs.get("weather_source", wset.source)
        stats["weather_matched_count"] += 1
        aligned.append(out)

    return aligned, stats


def clean_pollution_records(
    raw_records: list[dict[str, Any]],
    tz_name: str = "Asia/Kolkata",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Clean raw air-quality + weather records while strictly preserving original units
    and NEVER fabricating missing pollution or weather measurements.
    """
    invalid_timestamps_dropped = 0
    all_missing_dropped = 0
    invalid_readings_nulled: Counter[str] = Counter()
    invalid_weather_nulled: Counter[str] = Counter()

    valid_rows: list[dict[str, Any]] = []

    for raw in raw_records:
        norm_ts = normalize_timestamp(raw.get("timestamp"), tz_name=tz_name)
        if norm_ts is None:
            invalid_timestamps_dropped += 1
            continue

        cleaned = dict(raw)
        cleaned["timestamp"] = norm_ts
        cleaned["timezone"] = tz_name

        # Normalize weather_timestamp if present and verify causality
        raw_wts = cleaned.get("weather_timestamp")
        if raw_wts not in (None, ""):
            norm_wts = normalize_timestamp(raw_wts, tz_name=tz_name)
            if norm_wts is None or norm_wts > norm_ts:
                # Reject unparseable or non-causal future weather alignment
                for wcol in WEATHER_FIELDS:
                    cleaned[wcol] = None
                cleaned["weather_timestamp"] = None
                cleaned["weather_distance_km"] = None
                cleaned["weather_source"] = None
            else:
                cleaned["weather_timestamp"] = norm_wts

        for col in POLLUTANT_FIELDS:
            unit = str(cleaned.get(f"{col}_unit") or "")
            val, was_invalid = validate_pollutant_value(col, cleaned.get(col), unit=unit)
            if was_invalid:
                invalid_readings_nulled[col] += 1
            cleaned[col] = val

        for wcol in WEATHER_FIELDS:
            wunit = str(cleaned.get(f"{wcol}_unit") or WEATHER_DEFAULT_UNITS[wcol])
            if not cleaned.get(f"{wcol}_unit") and cleaned.get(wcol) not in (None, ""):
                cleaned[f"{wcol}_unit"] = wunit
            wval, w_invalid = validate_weather_value(wcol, cleaned.get(wcol), unit=wunit)
            if w_invalid:
                invalid_weather_nulled[wcol] += 1
            cleaned[wcol] = wval

        if not has_any_pollutant(cleaned):
            all_missing_dropped += 1
            continue

        valid_rows.append(cleaned)

    # Deduplicate on (station_id, timestamp, source)
    deduped_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    duplicates_removed = 0

    for row in valid_rows:
        key = (
            str(row.get("station_id") or ""),
            str(row["timestamp"]),
            str(row.get("source") or ""),
        )
        if key not in deduped_map:
            deduped_map[key] = row
        else:
            duplicates_removed += 1
            existing = deduped_map[key]
            if _count_non_null_pollutants(row) > _count_non_null_pollutants(existing) or (
                _count_non_null_pollutants(row) == _count_non_null_pollutants(existing)
                and str(row.get("collected_at") or "") > str(existing.get("collected_at") or "")
            ):
                deduped_map[key] = row

    cleaned_records = sorted(
        deduped_map.values(),
        key=lambda r: (str(r["timestamp"]), str(r.get("station_id") or "")),
    )

    total_clean = len(cleaned_records)
    missing_counts = {
        col: sum(1 for r in cleaned_records if r.get(col) is None)
        for col in POLLUTANT_FIELDS + WEATHER_FIELDS
    }
    missing_pct = {
        col: round((count / total_clean) * 100.0, 2) if total_clean else 100.0
        for col, count in missing_counts.items()
    }

    units_observed = {
        col: sorted(
            {
                str(r.get(f"{col}_unit") or "")
                for r in cleaned_records
                if r.get(col) is not None and r.get(f"{col}_unit")
            }
        )
        for col in POLLUTANT_FIELDS + WEATHER_FIELDS
    }

    sources_breakdown = dict(Counter(str(r.get("source") or "unknown") for r in cleaned_records))
    weather_sources_breakdown = dict(
        Counter(
            str(r.get("weather_source"))
            for r in cleaned_records
            if r.get("weather_source") not in (None, "")
        )
    )
    stations = sorted({str(r.get("station_id") or "") for r in cleaned_records})
    timestamps = [str(r["timestamp"]) for r in cleaned_records]

    quality_report = {
        "timezone": tz_name,
        "raw_records_count": len(raw_records),
        "cleaned_records_count": total_clean,
        "invalid_timestamps_dropped": invalid_timestamps_dropped,
        "all_pollutants_missing_dropped": all_missing_dropped,
        "duplicates_removed": duplicates_removed,
        "invalid_readings_nulled": dict(invalid_readings_nulled),
        "invalid_weather_nulled": dict(invalid_weather_nulled),
        "missing_counts": missing_counts,
        "missing_percentage": missing_pct,
        "units_preserved": units_observed,
        "sources_breakdown": sources_breakdown,
        "weather_sources_breakdown": weather_sources_breakdown,
        "stations_count": len(stations),
        "station_ids": stations,
        "time_range": {
            "start": timestamps[0] if timestamps else None,
            "end": timestamps[-1] if timestamps else None,
        },
    }

    return cleaned_records, quality_report


CANONICAL_POLLUTANT_ALIASES: dict[str, str] = {
    "pm25": "PM2.5",
    "pm2.5": "PM2.5",
    "pm2_5": "PM2.5",
    "pm10": "PM10",
    "no2": "NO2",
    "nitrogen_dioxide": "NO2",
    "so2": "SO2",
    "sulphur_dioxide": "SO2",
    "co": "CO",
    "carbon_monoxide": "CO",
    "o3": "O3",
    "ozone": "O3",
    "no": "NO",
    "nox": "NOx",
    "nh3": "NH3",
    "pm1": "PM1",
    "pm4": "PM4",
    "bc": "BC",
}


def normalize_unit_and_value(
    pollutant: str,
    raw_value: Any,
    raw_unit: str = "",
) -> tuple[Optional[float], str, str]:
    """
    Normalize pollutant unit strings and convert compatible mass units cleanly:
      - PM2.5/PM10/NO2/SO2/O3/NH3/NO -> canonical 'µg/m³' (converts mg/m³ -> µg/m³)
      - CO -> canonical 'mg/m³' (converts µg/m³ -> mg/m³)
    Preserves explicit missing (`None`) values without fabricating zeros and flags
    invalid values cleanly (`data_quality_status='invalid_rejected'`).

    Returns:
      (normalized_value_or_None, canonical_unit, data_quality_status)
    """
    cleaned_unit = (raw_unit or "").strip()
    lower_u = cleaned_unit.lower().replace("μ", "u").replace("µ", "u")
    if lower_u in {"ug/m3", "ug/m³", "ugm3", "ug/m^3"}:
        std_unit = "µg/m³"
    elif lower_u in {"mg/m3", "mg/m³", "mgm3", "mg/m^3"}:
        std_unit = "mg/m³"
    else:
        std_unit = cleaned_unit

    if raw_value is None or raw_value == "":
        default_u = "mg/m³" if pollutant == "CO" and not std_unit else (std_unit or "µg/m³")
        return None, default_u, "missing"

    try:
        numeric = float(raw_value)
    except (TypeError, ValueError):
        return None, std_unit, "invalid_rejected"

    import math

    if not math.isfinite(numeric) or numeric < 0.0:
        return None, std_unit, "invalid_rejected"

    # Unit harmonization
    if pollutant == "CO" and std_unit == "µg/m³":
        numeric = round(numeric / 1000.0, 4)
        std_unit = "mg/m³"
    elif pollutant != "CO" and std_unit == "mg/m³":
        numeric = round(numeric * 1000.0, 4)
        std_unit = "µg/m³"

    if pollutant in POLLUTANT_FIELDS:
        clean_val, is_invalid = validate_pollutant_value(
            pollutant, numeric, unit=std_unit
        )
        if is_invalid or clean_val is None:
            return None, std_unit, "invalid_rejected"
        return clean_val, std_unit, "valid"

    return round(numeric, 4), std_unit, "valid"


def normalize_historical_observations(
    raw_rows: list[dict[str, Any]],
    *,
    location_id: int,
    station_id_map: dict[tuple[str, str], int],
    requested_pollutants: Optional[list[str]] = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Validate, convert units/pollutants, normalize timestamps to UTC, and deduplicate
    historical long-format observations for PostgreSQL `AirQualityObservation` storage.
    Never fabricates missing readings and rejects physically invalid measurements.
    """
    wanted = (
        {
            CANONICAL_POLLUTANT_ALIASES.get(p.strip().lower(), p.strip().upper())
            for p in requested_pollutants
            if p and p.strip()
        }
        if requested_pollutants
        else None
    )

    stats = {
        "raw_count": len(raw_rows),
        "valid_count": 0,
        "missing_count": 0,
        "invalid_rejected_count": 0,
        "invalid_timestamp_dropped": 0,
        "duplicates_collapsed": 0,
    }

    deduped: dict[tuple[str, str, Optional[int], Optional[str], str, datetime], dict[str, Any]] = {}

    for row in raw_rows:
        tz_hint = str(row.get("timezone") or "UTC")
        norm_iso = normalize_timestamp(row.get("timestamp"), tz_name=tz_hint)
        if norm_iso is None:
            stats["invalid_timestamp_dropped"] += 1
            continue
        obs_dt_utc = datetime.fromisoformat(norm_iso).astimezone(timezone.utc)

        raw_pol = str(row.get("pollutant") or "").strip()
        canon_pol = CANONICAL_POLLUTANT_ALIASES.get(raw_pol.lower(), raw_pol.upper())
        if not canon_pol:
            continue
        if wanted and canon_pol not in wanted:
            continue

        val, canon_unit, quality_status = normalize_unit_and_value(
            canon_pol, row.get("value"), str(row.get("unit") or "")
        )
        if quality_status == "invalid_rejected":
            stats["invalid_rejected_count"] += 1
            continue
        if quality_status == "missing":
            stats["missing_count"] += 1
        else:
            stats["valid_count"] += 1

        provider = str(row.get("provider") or "").strip()
        category = str(row.get("observation_category") or "ground_station").strip()
        ext_station_id = row.get("provider_station_id")

        db_station_id: Optional[int] = None
        if ext_station_id not in (None, ""):
            ext_key = str(ext_station_id).strip()
            lookup_provider = "openaq" if provider.startswith("openaq") else provider
            db_station_id = station_id_map.get((lookup_provider, ext_key)) or station_id_map.get(
                (provider, ext_key)
            )

        sensor_id = (
            str(row.get("sensor_id")).strip()
            if row.get("sensor_id") not in (None, "")
            else None
        )

        dedup_key = (
            provider.lower(),
            category.lower(),
            db_station_id,
            sensor_id.lower() if sensor_id else None,
            canon_pol,
            obs_dt_utc,
        )
        if dedup_key in deduped:
            stats["duplicates_collapsed"] += 1
            prev = deduped[dedup_key]
            if prev["value"] is None and val is not None:
                deduped[dedup_key]["value"] = val
                deduped[dedup_key]["data_quality_status"] = quality_status
            continue

        deduped[dedup_key] = {
            "location_id": location_id,
            "station_id": db_station_id,
            "sensor_id": sensor_id,
            "pollutant": canon_pol,
            "value": val,
            "unit": canon_unit,
            "observed_at": obs_dt_utc,
            "provider": provider,
            "observation_category": category,
            "measurement_type": str(row.get("measurement_type") or "monitoring_station"),
            "data_quality_status": quality_status,
            "source_attribution": row.get("source_attribution"),
            "source_license": row.get("source_license"),
        }

    return list(deduped.values()), stats


def normalize_weather_observation_set(
    weather_set: Any,
    *,
    location_id: int,
    station_id: Optional[int] = None,
    ref_lat: Optional[float] = None,
    ref_lon: Optional[float] = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Validate and convert a WeatherObservationSet into UTC-normalized records
    ready for PostgreSQL `WeatherObservation` storage.
    """
    if weather_set is None or not getattr(weather_set, "observations", None):
        return [], {"weather_rows": 0, "weather_invalid_fields": 0}

    dist_km: Optional[float] = None
    if ref_lat is not None and ref_lon is not None:
        dist_km = round(haversine_km(ref_lat, ref_lon, weather_set.latitude, weather_set.longitude), 3)

    rows: list[dict[str, Any]] = []
    invalid_fields = 0

    for _epoch, raw_ts, wobs in weather_set.observations:
        obs_dt_utc = datetime.fromisoformat(raw_ts).astimezone(timezone.utc)
        rec: dict[str, Any] = {
            "location_id": location_id,
            "station_id": station_id,
            "observed_at": obs_dt_utc,
            "source": str(wobs.get("weather_source") or weather_set.source),
            "source_type": "gridded_reanalysis",
            "weather_latitude": wobs.get("weather_latitude", weather_set.latitude),
            "weather_longitude": wobs.get("weather_longitude", weather_set.longitude),
            "distance_km": dist_km,
            "wind_speed_unit": str(
                wobs.get("wind_speed_10m_unit") or WEATHER_DEFAULT_UNITS["wind_speed_10m"]
            ),
        }
        for wcol in WEATHER_FIELDS:
            wunit = str(wobs.get(f"{wcol}_unit") or WEATHER_DEFAULT_UNITS[wcol])
            wval, is_inv = validate_weather_value(wcol, wobs.get(wcol), unit=wunit)
            if is_inv:
                invalid_fields += 1
            rec[wcol] = wval
        rows.append(rec)

    return rows, {"weather_rows": len(rows), "weather_invalid_fields": invalid_fields}
