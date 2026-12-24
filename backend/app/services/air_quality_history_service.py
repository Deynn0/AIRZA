from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import math
from typing import Any, Callable, Optional

from app.core.logging import get_logger
from app.db.observation_repository import (
    create_or_update_ingestion_metadata,
    find_nearby_location,
    get_location_by_id,
    query_stations_by_ids,
    query_weather_observations,
    upsert_location,
    upsert_weather_observations,
)
from app.db.session import AsyncSessionLocal
from app.ingestion.weather_client import fetch_openmeteo_weather_for_coords
from app.ml.data.schemas import POLLUTANT_FIELDS
from app.processing.cleaning import normalize_weather_observation_set
from app.services.data_availability_service import (
    ensure_data_availability,
    inspect_data_availability,
)
from app.services.geocoding_service import reverse_geocode

logger = get_logger(__name__)


def _bucket_timestamp(dt: datetime, aggregation: str) -> str:
    dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if aggregation == "daily":
        return dt_utc.date().isoformat()
    if aggregation == "hourly":
        return dt_utc.replace(minute=0, second=0, microsecond=0).isoformat()
    return dt_utc.isoformat()


def _aggregate_pollutant_observations(
    rows: list[Any],
    aggregation: str,
    station_meta: dict[int, Any],
) -> list[dict[str, Any]]:
    """
    Aggregate valid non-null air-quality observations without fabricating missing values.
    """
    if aggregation == "raw":
        items: list[dict[str, Any]] = []
        for r in rows:
            val = r["value"] if isinstance(r, dict) else r.value
            q_status = r["data_quality_status"] if isinstance(r, dict) else r.data_quality_status
            if val is None or q_status != "valid":
                continue
            sid = r["station_id"] if isinstance(r, dict) else r.station_id
            obs_at = r["observed_at"] if isinstance(r, dict) else r.observed_at
            st_obj = station_meta.get(sid) if sid is not None else None
            items.append(
                {
                    "timestamp": obs_at.isoformat() if isinstance(obs_at, datetime) else str(obs_at),
                    "pollutant": r["pollutant"] if isinstance(r, dict) else r.pollutant,
                    "value": round(float(val), 4),
                    "unit": r["unit"] if isinstance(r, dict) else r.unit,
                    "min_value": round(float(val), 4),
                    "max_value": round(float(val), 4),
                    "sample_count": 1,
                    "provider": r["provider"] if isinstance(r, dict) else r.provider,
                    "observation_category": (
                        r["observation_category"] if isinstance(r, dict) else r.observation_category
                    ),
                    "station_id": sid,
                    "station_name": st_obj.station_name if st_obj else None,
                }
            )
        items.sort(key=lambda x: (x["timestamp"], x["pollutant"]))
        return items

    groups: dict[tuple[str, str, str, Optional[int]], list[tuple[float, str, str]]] = defaultdict(list)
    for r in rows:
        val = r["value"] if isinstance(r, dict) else r.value
        q_status = r["data_quality_status"] if isinstance(r, dict) else r.data_quality_status
        if val is None or q_status != "valid":
            continue
        obs_at = r["observed_at"] if isinstance(r, dict) else r.observed_at
        obs_dt = (
            obs_at
            if isinstance(obs_at, datetime)
            else datetime.fromisoformat(str(obs_at).replace("Z", "+00:00"))
        )
        bucket = _bucket_timestamp(obs_dt, aggregation)
        pol = r["pollutant"] if isinstance(r, dict) else r.pollutant
        cat = r["observation_category"] if isinstance(r, dict) else r.observation_category
        sid = r["station_id"] if isinstance(r, dict) else r.station_id
        unit = r["unit"] if isinstance(r, dict) else r.unit
        prov = r["provider"] if isinstance(r, dict) else r.provider
        groups[(bucket, pol, cat, sid)].append((float(val), unit, prov))

    aggregated: list[dict[str, Any]] = []
    for (bucket, pol, cat, sid), vals in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        nums = [v[0] for v in vals]
        unit = vals[0][1]
        prov = vals[0][2]
        st_obj = station_meta.get(sid) if sid is not None else None
        aggregated.append(
            {
                "timestamp": bucket,
                "pollutant": pol,
                "value": round(sum(nums) / len(nums), 4),
                "unit": unit,
                "min_value": round(min(nums), 4),
                "max_value": round(max(nums), 4),
                "sample_count": len(nums),
                "provider": prov,
                "observation_category": cat,
                "station_id": sid,
                "station_name": st_obj.station_name if st_obj else None,
            }
        )
    return aggregated


async def get_historical_air_quality(
    *,
    location_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    start_date: str,
    end_date: str,
    pollutants: Optional[list[str]] = None,
    station_id: Optional[int] = None,
    preferred_source: Optional[str] = None,
    data_type: str = "ground_station",
    aggregation: str = "hourly",
    ensure_fresh: bool = True,
    page: int = 1,
    page_size: int = 200,
    session_factory: Callable[..., Any] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Retrieve historical air-quality time series backed by Phase 5 intelligent
    caching & PostgreSQL persistence, supporting hourly/daily/raw aggregation.
    """
    s_date = date.fromisoformat(start_date)
    e_date = date.fromisoformat(end_date)
    if e_date < s_date:
        raise ValueError("end_date must be greater than or equal to start_date.")
    if (e_date - s_date).days > 366:
        raise ValueError("Date range cannot exceed 366 days.")

    warnings: list[str] = []
    if ensure_fresh:
        ens = await ensure_data_availability(
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            pollutants=pollutants,
            preferred_source=preferred_source,
            data_type=data_type,
            cache_policy="historical",
            run_in_background=False,
            include_observations=True,
            max_observations=10000,
            session_factory=session_factory,
        )
        availability = ens["availability"]
        obs_rows = ens["observations"]
        is_stale_or_partial = bool(ens["is_stale_or_partial"])
        warnings.extend(ens.get("provider_warnings") or [])
        cache_decision = ens["cache_decision"]
    else:
        async with session_factory() as db:
            availability, obs_rows, _slices = await inspect_data_availability(
                db,
                location_id=location_id,
                latitude=latitude,
                longitude=longitude,
                start_date=start_date,
                end_date=end_date,
                pollutants=pollutants,
                preferred_source=preferred_source,
                data_type=data_type,
                cache_policy="historical",
            )
        is_stale_or_partial = availability["cache_status"] != "complete_hit"
        cache_decision = availability["cache_status"]

    if station_id is not None:
        obs_rows = [
            r
            for r in obs_rows
            if (r["station_id"] if isinstance(r, dict) else r.station_id) == station_id
        ]

    station_ids = sorted(
        {
            (r["station_id"] if isinstance(r, dict) else r.station_id)
            for r in obs_rows
            if (r["station_id"] if isinstance(r, dict) else r.station_id) is not None
        }
    )
    async with session_factory() as db:
        station_meta = await query_stations_by_ids(db, station_ids)

    series = _aggregate_pollutant_observations(obs_rows, aggregation, station_meta)
    total_records = len(series)
    total_pages = max(1, math.ceil(total_records / max(1, page_size)))
    start_idx = (max(1, page) - 1) * page_size
    page_items = series[start_idx : start_idx + page_size]

    return {
        "success": True,
        "location_id": availability.get("location_id"),
        "location_name": availability.get("location_name"),
        "latitude": availability.get("latitude"),
        "longitude": availability.get("longitude"),
        "start_date": start_date,
        "end_date": end_date,
        "data_type": data_type,
        "aggregation": aggregation,
        "cache_decision": cache_decision,
        "is_stale_or_partial": is_stale_or_partial,
        "warnings": warnings,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_records": total_records,
            "total_pages": total_pages,
        },
        "availability": {
            "cache_status": availability["cache_status"],
            "data_freshness": availability.get("data_freshness"),
            "available_date_ranges": availability["available_date_ranges"],
            "missing_date_ranges": availability["missing_date_ranges"],
            "available_pollutants": availability["available_pollutants"],
            "missing_pollutants": availability["missing_pollutants"],
        },
        "data": page_items,
    }


def _aggregate_weather_rows(rows: list[Any], aggregation: str) -> list[dict[str, Any]]:
    if aggregation == "hourly":
        return [
            {
                "timestamp": r.observed_at.isoformat(),
                "temperature_2m": r.temperature_2m,
                "relative_humidity_2m": r.relative_humidity_2m,
                "wind_speed_10m": r.wind_speed_10m,
                "wind_direction_10m": r.wind_direction_10m,
                "surface_pressure": r.surface_pressure,
                "precipitation": r.precipitation,
                "wind_speed_unit": r.wind_speed_unit,
                "source": r.source,
            }
            for r in rows
        ]

    # Daily aggregation without inventing missing values
    by_day: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        dt_utc = (
            r.observed_at.replace(tzinfo=timezone.utc)
            if r.observed_at.tzinfo is None
            else r.observed_at.astimezone(timezone.utc)
        )
        by_day[dt_utc.date().isoformat()].append(r)

    def _mean(vals: list[Optional[float]]) -> Optional[float]:
        valid = [v for v in vals if v is not None]
        return round(sum(valid) / len(valid), 2) if valid else None

    def _sum(vals: list[Optional[float]]) -> Optional[float]:
        valid = [v for v in vals if v is not None]
        return round(sum(valid), 2) if valid else None

    daily_out: list[dict[str, Any]] = []
    for day_str in sorted(by_day.keys()):
        drows = by_day[day_str]
        daily_out.append(
            {
                "timestamp": day_str,
                "temperature_2m": _mean([r.temperature_2m for r in drows]),
                "relative_humidity_2m": _mean([r.relative_humidity_2m for r in drows]),
                "wind_speed_10m": _mean([r.wind_speed_10m for r in drows]),
                "wind_direction_10m": _mean([r.wind_direction_10m for r in drows]),
                "surface_pressure": _mean([r.surface_pressure for r in drows]),
                "precipitation": _sum([r.precipitation for r in drows]),
                "wind_speed_unit": drows[0].wind_speed_unit,
                "source": drows[0].source,
            }
        )
    return daily_out


async def get_historical_weather(
    *,
    location_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    start_date: str,
    end_date: str,
    station_id: Optional[int] = None,
    aggregation: str = "hourly",
    ensure_fresh: bool = True,
    page: int = 1,
    page_size: int = 200,
    session_factory: Callable[..., Any] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Retrieve historical meteorological observations from PostgreSQL `weather_observations`,
    refreshing uncovered days from Open-Meteo archive/recent weather when `ensure_fresh=True`.
    """
    s_date = date.fromisoformat(start_date)
    e_date = date.fromisoformat(end_date)
    if e_date < s_date:
        raise ValueError("end_date must be greater than or equal to start_date.")
    if (e_date - s_date).days > 366:
        raise ValueError("Date range cannot exceed 366 days.")
    if location_id is None and (latitude is None or longitude is None):
        raise ValueError("Provide location_id or both latitude and longitude.")

    start_dt_utc = datetime.combine(s_date, time.min, tzinfo=timezone.utc)
    end_dt_utc = datetime.combine(e_date, time(23, 59, 59), tzinfo=timezone.utc)
    warnings: list[str] = []
    source_used = "postgresql_cache"
    is_partial = False

    async with session_factory() as db:
        loc = None
        if location_id is not None:
            loc = await get_location_by_id(db, location_id)
            if loc is None:
                raise ValueError(f"Location id={location_id} was not found.")
        else:
            assert latitude is not None and longitude is not None
            loc = await find_nearby_location(db, latitude=latitude, longitude=longitude, max_distance_km=5.0)
            if loc is None and ensure_fresh:
                rev_meta: dict[str, Any] = {}
                try:
                    rev = await reverse_geocode(latitude, longitude)
                    rev_meta = rev.get("location") or {}
                except Exception:
                    rev_meta = {}
                loc = await upsert_location(
                    db,
                    name=rev_meta.get("name") or f"Location ({latitude:.4f}, {longitude:.4f})",
                    city=rev_meta.get("city"),
                    district=rev_meta.get("district"),
                    state=rev_meta.get("state") or "Unknown",
                    latitude=latitude,
                    longitude=longitude,
                    location_type=rev_meta.get("location_type") or "locality",
                    geocoding_provider=rev_meta.get("provider"),
                )

        existing_rows = (
            await query_weather_observations(
                db,
                location_id=loc.id,
                start_dt_utc=start_dt_utc,
                end_dt_utc=end_dt_utc,
                station_id=station_id,
            )
            if loc is not None
            else []
        )

        expected_days = {s_date + timedelta(days=i) for i in range((e_date - s_date).days + 1)}
        covered_days = {
            (
                r.observed_at.replace(tzinfo=timezone.utc)
                if r.observed_at.tzinfo is None
                else r.observed_at.astimezone(timezone.utc)
            ).date()
            for r in existing_rows
        }
        missing_days = sorted(expected_days - covered_days)

        if ensure_fresh and missing_days and loc is not None:
            fetch_start = missing_days[0].isoformat()
            fetch_end = missing_days[-1].isoformat()
            try:
                wset, w_report = await fetch_openmeteo_weather_for_coords(
                    latitude=loc.latitude,
                    longitude=loc.longitude,
                    start_date=fetch_start,
                    end_date=fetch_end,
                )
                if wset is not None:
                    w_rows, _wstats = normalize_weather_observation_set(
                        wset,
                        location_id=loc.id,
                        station_id=station_id,
                        ref_lat=loc.latitude,
                        ref_lon=loc.longitude,
                    )
                    upserted = await upsert_weather_observations(db, w_rows)
                    await create_or_update_ingestion_metadata(
                        db,
                        job_id=f"weather_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
                        provider="open_meteo_weather",
                        dataset_kind="weather",
                        location_id=loc.id,
                        station_id=station_id,
                        requested_start_at=start_dt_utc,
                        requested_end_at=end_dt_utc,
                        fetch_status="success" if upserted > 0 else "empty",
                        records_upserted=upserted,
                        last_successful_ingestion_at=datetime.now(timezone.utc),
                    )
                    existing_rows = await query_weather_observations(
                        db,
                        location_id=loc.id,
                        start_dt_utc=start_dt_utc,
                        end_dt_utc=end_dt_utc,
                        station_id=station_id,
                    )
                    source_used = "open_meteo_weather"
                else:
                    is_partial = True
                    warnings.append(w_report.message)
            except Exception as exc:
                is_partial = True
                warnings.append(f"Open-Meteo weather fetch failed: {exc}")
        elif not missing_days:
            source_used = "postgresql_cache"
        else:
            is_partial = bool(missing_days)

    series = _aggregate_weather_rows(existing_rows, aggregation)
    total_records = len(series)
    total_pages = max(1, math.ceil(total_records / max(1, page_size)))
    start_idx = (max(1, page) - 1) * page_size

    return {
        "success": True,
        "location_id": loc.id if loc else None,
        "location_name": loc.name if loc else None,
        "latitude": loc.latitude if loc else latitude,
        "longitude": loc.longitude if loc else longitude,
        "start_date": start_date,
        "end_date": end_date,
        "aggregation": aggregation,
        "data_source": source_used,
        "is_stale_or_partial": is_partial,
        "warnings": warnings,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_records": total_records,
            "total_pages": total_pages,
        },
        "data": series[start_idx : start_idx + page_size],
    }
