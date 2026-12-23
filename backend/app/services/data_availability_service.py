from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.db.observation_repository import (
    find_active_ingestion_jobs,
    find_nearby_location,
    get_location_by_id,
    query_air_quality_observations,
    query_forecast_observations,
    query_ingestion_metadata_for_location,
    query_latest_air_quality_observation,
    query_stations_by_ids,
    upsert_location,
)
from app.db.session import AsyncSessionLocal
from app.ml.data.schemas import POLLUTANT_FIELDS
from app.processing.cleaning import CANONICAL_POLLUTANT_ALIASES
from app.services.geocoding_service import reverse_geocode
from app.services.historical_ingestion_service import start_historical_ingestion

logger = get_logger(__name__)

# Concurrency guards preventing duplicate simultaneous fetches for the same scope
_ENSURE_FLIGHT_LOCK = asyncio.Lock()
_ACTIVE_ENSURE_FUTURES: dict[tuple[Any, ...], asyncio.Future[dict[str, Any]]] = {}

PROVIDER_DB_ALIAS: dict[str, str] = {
    "openaq": "openaq_v3",
    "openaq_v3": "openaq_v3",
    "cpcb": "cpcb_datagovin",
    "cpcb_datagovin": "cpcb_datagovin",
    "cpcb_csv": "cpcb_csv",
    "openmeteo": "open_meteo_cams",
    "openmeteo_aq": "open_meteo_cams",
    "open_meteo_cams": "open_meteo_cams",
    "openmeteo_weather": "open_meteo_weather",
    "open_meteo_weather": "open_meteo_weather",
}

PROVIDER_INGESTION_SOURCE: dict[str, str] = {
    "openaq": "openaq",
    "openaq_v3": "openaq",
    "cpcb": "cpcb",
    "cpcb_datagovin": "cpcb",
    "openmeteo": "openmeteo_aq",
    "openmeteo_aq": "openmeteo_aq",
    "open_meteo_cams": "openmeteo_aq",
}


def _normalize_pollutants(pollutants: Optional[list[str]]) -> list[str]:
    if not pollutants:
        return list(POLLUTANT_FIELDS)
    out: list[str] = []
    seen: set[str] = set()
    for p in pollutants:
        cleaned = (p or "").strip()
        if not cleaned:
            continue
        canon = CANONICAL_POLLUTANT_ALIASES.get(cleaned.lower(), cleaned.upper())
        if canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out or list(POLLUTANT_FIELDS)


def _resolve_db_provider(preferred_source: Optional[str]) -> Optional[str]:
    if not preferred_source:
        return None
    key = preferred_source.strip().lower()
    return PROVIDER_DB_ALIAS.get(key, key)


def _resolve_ingestion_sources(
    data_type: str,
    preferred_source: Optional[str],
) -> list[str]:
    if preferred_source:
        mapped = PROVIDER_INGESTION_SOURCE.get(preferred_source.strip().lower())
        if mapped:
            if data_type == "ground_station" and mapped in {"openaq", "cpcb"}:
                return [mapped]
            if data_type == "gridded_modelled" and mapped == "openmeteo_aq":
                return [mapped]
    if data_type == "gridded_modelled":
        return ["openmeteo_aq"]
    if data_type == "ground_station":
        return ["openaq", "cpcb"]
    return []


def _default_freshness_minutes(
    cache_policy: str,
    freshness_minutes: Optional[int],
) -> int:
    if freshness_minutes is not None:
        return int(freshness_minutes)
    if cache_policy == "current":
        return int(settings.cache_current_freshness_minutes)
    if cache_policy == "forecast":
        return int(settings.cache_forecast_freshness_minutes)
    return int(round(settings.cache_historical_max_stale_hours * 60))


def _days_to_ranges(days_sorted: list[date]) -> list[dict[str, str]]:
    if not days_sorted:
        return []
    ranges: list[dict[str, str]] = []
    span_start = days_sorted[0]
    span_prev = days_sorted[0]
    for d in days_sorted[1:]:
        if (d - span_prev).days == 1:
            span_prev = d
        else:
            ranges.append({"start": span_start.isoformat(), "end": span_prev.isoformat()})
            span_start = d
            span_prev = d
    ranges.append({"start": span_start.isoformat(), "end": span_prev.isoformat()})
    return ranges


def _group_missing_fetch_slices(
    missing_by_day: dict[date, set[str]],
    sources: list[str],
) -> list[dict[str, Any]]:
    """
    Collapse consecutive calendar days sharing the exact same missing pollutant
    set into minimal (start_date, end_date, pollutants) Phase 4 fetch slices.
    """
    if not missing_by_day or not sources:
        return []
    ordered_days = sorted(d for d, pset in missing_by_day.items() if pset)
    if not ordered_days:
        return []

    slices: list[dict[str, Any]] = []
    cur_start = ordered_days[0]
    cur_prev = ordered_days[0]
    cur_pols = tuple(sorted(missing_by_day[cur_start]))

    for d in ordered_days[1:]:
        d_pols = tuple(sorted(missing_by_day[d]))
        if (d - cur_prev).days == 1 and d_pols == cur_pols:
            cur_prev = d
        else:
            slices.append(
                {
                    "start_date": cur_start.isoformat(),
                    "end_date": cur_prev.isoformat(),
                    "pollutants": list(cur_pols),
                    "sources": list(sources),
                }
            )
            cur_start = d
            cur_prev = d
            cur_pols = d_pols

    slices.append(
        {
            "start_date": cur_start.isoformat(),
            "end_date": cur_prev.isoformat(),
            "pollutants": list(cur_pols),
            "sources": list(sources),
        }
    )
    return slices


def _ensure_utc_dt(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def _find_location_readonly(
    db: AsyncSession,
    *,
    location_id: Optional[int],
    latitude: Optional[float],
    longitude: Optional[float],
) -> Any:
    if location_id is not None:
        return await get_location_by_id(db, location_id)
    if latitude is not None and longitude is not None:
        return await find_nearby_location(
            db,
            latitude=latitude,
            longitude=longitude,
            max_distance_km=settings.cache_coordinate_match_km,
        )
    return None


async def inspect_data_availability(
    db: AsyncSession,
    *,
    location_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    start_date: str,
    end_date: str,
    pollutants: Optional[list[str]] = None,
    preferred_source: Optional[str] = None,
    data_type: str = "ground_station",
    cache_policy: str = "historical",
    freshness_minutes: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> tuple[dict[str, Any], list[Any], list[dict[str, Any]]]:
    """
    Inspect PostgreSQL stored observations, pollutant/station/provider coverage,
    freshness, and minimal missing (date_range, pollutant) fetch slices without
    triggering external APIs or mixing ground-station and gridded data.
    """
    if location_id is None and (latitude is None or longitude is None):
        raise ValueError("Provide either location_id or both latitude and longitude.")

    s_date = date.fromisoformat(start_date)
    e_date = date.fromisoformat(end_date)
    if e_date < s_date:
        raise ValueError("end_date must be greater than or equal to start_date.")

    req_pollutants = _normalize_pollutants(pollutants)
    db_provider = _resolve_db_provider(preferred_source)
    ingest_sources = _resolve_ingestion_sources(data_type, preferred_source)
    thresh_min = _default_freshness_minutes(cache_policy, freshness_minutes)
    ref_now = _ensure_utc_dt(now_utc) or datetime.now(timezone.utc)
    today_utc = ref_now.date()

    expected_days = [
        s_date + timedelta(days=offset)
        for offset in range((e_date - s_date).days + 1)
    ]

    loc = await _find_location_readonly(
        db,
        location_id=location_id,
        latitude=latitude,
        longitude=longitude,
    )

    if loc is None:
        empty_per_pol = [
            {
                "pollutant": p,
                "record_count": 0,
                "missing_flagged_count": 0,
                "covered_days": 0,
                "expected_days": len(expected_days),
                "coverage_ratio": 0.0,
                "available_date_ranges": [],
                "missing_date_ranges": [{"start": start_date, "end": end_date}],
                "earliest_observed_at": None,
                "latest_observed_at": None,
                "is_fresh": False,
            }
            for p in req_pollutants
        ]
        missing_by_day = {d: set(req_pollutants) for d in expected_days}
        slices = _group_missing_fetch_slices(missing_by_day, ingest_sources)
        report = {
            "success": True,
            "location_id": location_id,
            "location_name": None,
            "latitude": latitude,
            "longitude": longitude,
            "data_type": data_type,
            "cache_policy": cache_policy,
            "preferred_source": preferred_source,
            "requested_start_date": start_date,
            "requested_end_date": end_date,
            "requested_pollutants": req_pollutants,
            "cache_status": "cache_miss",
            "data_freshness": "missing",
            "freshness_threshold_minutes": thresh_min,
            "latest_observation_age_minutes": None,
            "last_successful_ingestion_at": None,
            "available_date_ranges": [],
            "missing_date_ranges": [{"start": start_date, "end": end_date}],
            "available_pollutants": [],
            "missing_pollutants": list(req_pollutants),
            "record_counts": {"total": 0, "valid": 0, "missing_flagged": 0},
            "per_pollutant": empty_per_pol,
            "station_coverage": [],
            "provider_coverage": [],
            "notes": ["No matching Location record stored in PostgreSQL yet."],
        }
        return report, [], slices

    start_dt_utc = datetime.combine(s_date, time.min, tzinfo=timezone.utc)
    end_dt_utc = datetime.combine(e_date, time(23, 59, 59), tzinfo=timezone.utc)

    # Forecast cache policy branch (kept strictly isolated from historical observations)
    if data_type == "forecast" or cache_policy == "forecast":
        fc_rows = await query_forecast_observations(
            db,
            location_id=loc.id,
            start_dt_utc=start_dt_utc,
            end_dt_utc=end_dt_utc,
            provider=db_provider,
        )
        latest_issued = max((_ensure_utc_dt(r.issued_at) for r in fc_rows), default=None)
        age_min = (
            round(max(0.0, (ref_now - latest_issued).total_seconds() / 60.0), 2)
            if latest_issued
            else None
        )
        is_fresh = age_min is not None and age_min <= thresh_min
        cache_status = (
            "cache_miss"
            if not fc_rows
            else ("complete_hit" if is_fresh else "stale")
        )
        return (
            {
                "success": True,
                "location_id": loc.id,
                "location_name": loc.name,
                "latitude": loc.latitude,
                "longitude": loc.longitude,
                "data_type": "forecast",
                "cache_policy": "forecast",
                "preferred_source": preferred_source,
                "requested_start_date": start_date,
                "requested_end_date": end_date,
                "requested_pollutants": req_pollutants,
                "cache_status": cache_status,
                "data_freshness": "fresh" if is_fresh else ("stale" if fc_rows else "missing"),
                "freshness_threshold_minutes": thresh_min,
                "latest_observation_age_minutes": age_min,
                "last_successful_ingestion_at": latest_issued,
                "available_date_ranges": [{"start": start_date, "end": end_date}] if fc_rows else [],
                "missing_date_ranges": [] if (fc_rows and is_fresh) else [{"start": start_date, "end": end_date}],
                "available_pollutants": req_pollutants if fc_rows else [],
                "missing_pollutants": [] if (fc_rows and is_fresh) else list(req_pollutants),
                "record_counts": {"total": len(fc_rows), "valid": len(fc_rows), "missing_flagged": 0},
                "per_pollutant": [],
                "station_coverage": [],
                "provider_coverage": [],
                "notes": ["Forecast cache policy checks issued_at freshness without mixing historical data."],
            },
            fc_rows,
            [],
        )

    # Ground-station or gridded historical/current inspection
    all_rows = await query_air_quality_observations(
        db,
        location_id=loc.id,
        start_dt_utc=start_dt_utc,
        end_dt_utc=end_dt_utc,
        observation_category=data_type,
        pollutants=req_pollutants,
        provider=db_provider,
        valid_only=False,
    )
    valid_rows = [
        r for r in all_rows if r.data_quality_status == "valid" and r.value is not None
    ]
    missing_flagged_rows = [
        r for r in all_rows if r.data_quality_status != "valid" or r.value is None
    ]

    # Also check latest valid reading overall for "current" policy if requested window ends today
    latest_overall_row = await query_latest_air_quality_observation(
        db,
        location_id=loc.id,
        observation_category=data_type,
        pollutants=req_pollutants,
        provider=db_provider,
    )

    latest_ts = max(
        (_ensure_utc_dt(r.observed_at) for r in valid_rows if r.observed_at is not None),
        default=_ensure_utc_dt(latest_overall_row.observed_at) if latest_overall_row else None,
    )
    latest_age_min: Optional[float] = (
        round(max(0.0, (ref_now - latest_ts).total_seconds() / 60.0), 2)
        if latest_ts is not None
        else None
    )

    # Per-pollutant day coverage & freshness (independent per pollutant!)
    per_pol_items: list[dict[str, Any]] = []
    missing_by_day: dict[date, set[str]] = defaultdict(set)
    available_pollutants: list[str] = []
    missing_pollutants: list[str] = []
    any_pol_stale = False

    for p in req_pollutants:
        p_valid = [r for r in valid_rows if r.pollutant == p]
        p_missing_cnt = sum(1 for r in missing_flagged_rows if r.pollutant == p)
        p_days = sorted(
            {
                _ensure_utc_dt(r.observed_at).date()
                for r in p_valid
                if r.observed_at is not None
            }
        )
        p_day_set = set(p_days)
        p_earliest = min((_ensure_utc_dt(r.observed_at) for r in p_valid), default=None)
        p_latest = max((_ensure_utc_dt(r.observed_at) for r in p_valid), default=None)

        p_age_min = (
            (ref_now - p_latest).total_seconds() / 60.0
            if p_latest is not None
            else None
        )
        p_is_fresh = p_age_min is not None and p_age_min <= thresh_min

        if cache_policy == "current":
            # Current policy checks recency within freshness threshold
            p_missing_days = [] if p_is_fresh else [today_utc]
            p_avail_days = [today_utc] if p_is_fresh else []
            if p_valid and not p_is_fresh:
                any_pol_stale = True
        else:
            p_missing_days = [d for d in expected_days if d not in p_day_set]
            # If requested end_date reaches today and today's trailing data is stale past threshold, mark today stale/missing
            if (
                e_date >= today_utc
                and today_utc in p_day_set
                and not p_is_fresh
            ):
                p_missing_days.append(today_utc)
                p_missing_days = sorted(set(p_missing_days))
                any_pol_stale = True
            p_avail_days = [d for d in expected_days if d in p_day_set]

        for md in p_missing_days:
            missing_by_day[md].add(p)

        if p_avail_days:
            available_pollutants.append(p)
        if p_missing_days:
            missing_pollutants.append(p)

        per_pol_items.append(
            {
                "pollutant": p,
                "record_count": len(p_valid),
                "missing_flagged_count": p_missing_cnt,
                "covered_days": len(p_avail_days),
                "expected_days": 1 if cache_policy == "current" else len(expected_days),
                "coverage_ratio": round(
                    len(p_avail_days) / max(1, (1 if cache_policy == "current" else len(expected_days))),
                    2,
                ),
                "available_date_ranges": _days_to_ranges(p_avail_days),
                "missing_date_ranges": _days_to_ranges(p_missing_days),
                "earliest_observed_at": p_earliest,
                "latest_observed_at": p_latest,
                "is_fresh": bool(p_is_fresh),
            }
        )

    # Aggregate available/missing date ranges across requested window
    all_valid_days = sorted(
        {
            _ensure_utc_dt(r.observed_at).date()
            for r in valid_rows
            if r.observed_at is not None
        }
    )
    fully_covered_days = [
        d
        for d in expected_days
        if not missing_by_day.get(d)
    ]
    any_missing_days = sorted(d for d, pset in missing_by_day.items() if pset)

    # Station-wise coverage (ground stations only)
    station_ids = sorted({r.station_id for r in valid_rows if r.station_id is not None})
    station_map = await query_stations_by_ids(db, station_ids)
    st_groups: dict[int, list[Any]] = defaultdict(list)
    for r in valid_rows:
        if r.station_id is not None:
            st_groups[r.station_id].append(r)

    station_cov: list[dict[str, Any]] = []
    for sid, srows in st_groups.items():
        st_obj = station_map.get(sid)
        station_cov.append(
            {
                "station_id": sid,
                "provider": st_obj.provider if st_obj else srows[0].provider,
                "provider_station_id": st_obj.provider_station_id if st_obj else str(sid),
                "station_name": st_obj.station_name if st_obj else f"Station {sid}",
                "monitor_type": st_obj.monitor_type if st_obj else "unknown",
                "record_count": len(srows),
                "pollutants": sorted({r.pollutant for r in srows}),
                "earliest_observed_at": min((_ensure_utc_dt(r.observed_at) for r in srows), default=None),
                "latest_observed_at": max((_ensure_utc_dt(r.observed_at) for r in srows), default=None),
            }
        )
    station_cov.sort(key=lambda item: item["record_count"], reverse=True)

    # Provider-wise coverage & ingestion metadata
    meta_rows = await query_ingestion_metadata_for_location(
        db,
        location_id=loc.id,
        dataset_kind="air_quality",
        provider=db_provider,
    )
    meta_by_prov: dict[str, Any] = {}
    for m in meta_rows:
        if m.provider not in meta_by_prov:
            meta_by_prov[m.provider] = m

    prov_groups: dict[str, list[Any]] = defaultdict(list)
    for r in valid_rows:
        prov_groups[r.provider].append(r)

    seen_providers = sorted(set(prov_groups.keys()) | set(meta_by_prov.keys()))
    provider_cov: list[dict[str, Any]] = []
    for prov in seen_providers:
        prows = prov_groups.get(prov, [])
        meta = meta_by_prov.get(prov)
        if db_provider and prov != db_provider:
            continue
        provider_cov.append(
            {
                "provider": prov,
                "observation_category": (
                    prows[0].observation_category if prows else data_type
                ),
                "record_count": len(prows),
                "pollutants": sorted({r.pollutant for r in prows}),
                "earliest_observed_at": min((_ensure_utc_dt(r.observed_at) for r in prows), default=None),
                "latest_observed_at": max((_ensure_utc_dt(r.observed_at) for r in prows), default=None),
                "last_successful_ingestion_at": (
                    _ensure_utc_dt(meta.last_successful_ingestion_at) if meta else None
                ),
                "latest_job_id": meta.job_id if meta else None,
                "latest_job_status": meta.fetch_status if meta else None,
                "last_error_message": meta.error_message if meta else None,
            }
        )

    last_success_at = max(
        (
            _ensure_utc_dt(m.last_successful_ingestion_at)
            for m in meta_rows
            if m.last_successful_ingestion_at is not None
        ),
        default=None,
    )

    # Determine overall cache_status and freshness
    if not valid_rows and not (cache_policy == "current" and latest_overall_row is not None):
        cache_status = "cache_miss"
        data_freshness = "missing"
    elif cache_policy == "current":
        is_overall_fresh = latest_age_min is not None and latest_age_min <= thresh_min and not any_missing_days
        if is_overall_fresh:
            cache_status = "complete_hit"
            data_freshness = "fresh"
        else:
            cache_status = "stale"
            data_freshness = "stale"
    else:
        if not any_missing_days:
            cache_status = "complete_hit"
            data_freshness = "fresh"
        elif all_valid_days:
            cache_status = "stale" if any_pol_stale and not set(expected_days) - set(all_valid_days) else "partial_hit"
            data_freshness = "stale" if any_pol_stale else "fresh"
        else:
            cache_status = "cache_miss"
            data_freshness = "missing"

    fetch_slices = _group_missing_fetch_slices(missing_by_day, ingest_sources)

    notes: list[str] = []
    if missing_flagged_rows:
        notes.append(
            f"{len(missing_flagged_rows)} observation row(s) flagged 'missing' or invalid were excluded from valid coverage counts."
        )
    if data_type == "ground_station":
        notes.append("Ground-station records only; Open-Meteo gridded estimates excluded.")
    elif data_type == "gridded_modelled":
        notes.append("Gridded CAMS reanalysis estimates only; ground-station readings excluded.")

    report = {
        "success": True,
        "location_id": loc.id,
        "location_name": loc.name,
        "latitude": loc.latitude,
        "longitude": loc.longitude,
        "data_type": data_type,
        "cache_policy": cache_policy,
        "preferred_source": preferred_source,
        "requested_start_date": start_date,
        "requested_end_date": end_date,
        "requested_pollutants": req_pollutants,
        "cache_status": cache_status,
        "data_freshness": data_freshness,
        "freshness_threshold_minutes": thresh_min,
        "latest_observation_age_minutes": latest_age_min,
        "last_successful_ingestion_at": last_success_at,
        "available_date_ranges": _days_to_ranges(
            fully_covered_days if cache_policy != "current" else ([today_utc] if data_freshness == "fresh" else [])
        ),
        "missing_date_ranges": _days_to_ranges(any_missing_days),
        "available_pollutants": sorted(set(available_pollutants)),
        "missing_pollutants": sorted(set(missing_pollutants)),
        "record_counts": {
            "total": len(all_rows),
            "valid": len(valid_rows),
            "missing_flagged": len(missing_flagged_rows),
        },
        "per_pollutant": per_pol_items,
        "station_coverage": station_cov,
        "provider_coverage": provider_cov,
        "notes": notes,
    }
    return report, valid_rows, fetch_slices


def _serialize_observations(rows: list[Any], max_observations: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows[: max(1, max_observations)]:
        out.append(
            {
                "id": r.id,
                "location_id": r.location_id,
                "station_id": r.station_id,
                "sensor_id": r.sensor_id,
                "pollutant": r.pollutant,
                "value": r.value,
                "unit": r.unit,
                "observed_at": r.observed_at,
                "provider": r.provider,
                "observation_category": r.observation_category,
                "measurement_type": r.measurement_type,
                "data_quality_status": r.data_quality_status,
            }
        )
    return out


async def ensure_data_availability(
    *,
    location_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_name: Optional[str] = None,
    city: Optional[str] = None,
    state: Optional[str] = None,
    start_date: str,
    end_date: str,
    pollutants: Optional[list[str]] = None,
    preferred_source: Optional[str] = None,
    data_type: str = "ground_station",
    cache_policy: str = "historical",
    freshness_minutes: Optional[int] = None,
    radius_km: float = 25.0,
    max_stations: int = 5,
    run_in_background: bool = False,
    include_observations: bool = True,
    max_observations: int = 1000,
    now_utc: Optional[datetime] = None,
    session_factory: Callable[[], AsyncSession] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Intelligent cache coordinator implementing Cases A-E:
      A: Complete cache hit -> return DB records without external calls.
      B: Partial cache hit -> fetch ONLY missing (date_range, pollutant) slices.
      C: Cache miss -> trigger Phase 4 ingestion for requested scope.
      D: Stale current data -> refresh current window against freshness threshold.
      E: Provider unavailable -> return existing cached records with explicit warning.
      + Concurrent request / active-job deduplication.
    """
    req_pollutants = _normalize_pollutants(pollutants)
    db_provider = _resolve_db_provider(preferred_source)
    ingest_sources = _resolve_ingestion_sources(data_type, preferred_source)
    ingest_provider_names = [
        PROVIDER_DB_ALIAS[s] for s in ingest_sources if s in PROVIDER_DB_ALIAS
    ]

    # Step 1: Initial inspection against PostgreSQL
    async with session_factory() as db:
        report, cached_rows, fetch_slices = await inspect_data_availability(
            db,
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            pollutants=req_pollutants,
            preferred_source=preferred_source,
            data_type=data_type,
            cache_policy=cache_policy,
            freshness_minutes=freshness_minutes,
            now_utc=now_utc,
        )

        # Case A: Complete cache hit -> return stored PostgreSQL records cleanly
        if report["cache_status"] == "complete_hit" or not fetch_slices:
            return {
                "success": True,
                "cache_decision": "cache_hit",
                "external_calls_made": False,
                "is_stale_or_partial": False,
                "triggered_job_ids": [],
                "fetch_slices": [],
                "provider_warnings": [],
                "availability": report,
                "observations_count": len(cached_rows),
                "observations": (
                    _serialize_observations(cached_rows, max_observations)
                    if include_observations
                    else []
                ),
            }

        # Ensure a Location row exists before checking/starting ingestion jobs
        resolved_loc_id = report.get("location_id")
        if resolved_loc_id is None:
            assert latitude is not None and longitude is not None
            rev_meta: dict[str, Any] = {}
            if not location_name or not state:
                try:
                    rev = await asyncio.wait_for(reverse_geocode(latitude, longitude), timeout=3.0)
                    rev_meta = rev.get("location") or {}
                except Exception:
                    rev_meta = {}
            loc_obj = await upsert_location(
                db,
                name=(location_name or rev_meta.get("name") or f"Location ({latitude:.4f}, {longitude:.4f})"),
                display_name=rev_meta.get("display_name"),
                city=city or rev_meta.get("city"),
                district=rev_meta.get("district"),
                state=state or rev_meta.get("state") or "Unknown",
                country=rev_meta.get("country") or "India",
                country_code=rev_meta.get("country_code") or "IN",
                latitude=latitude,
                longitude=longitude,
                location_type=rev_meta.get("location_type") or "locality",
                geocoding_provider=rev_meta.get("provider"),
            )
            resolved_loc_id = loc_obj.id

        # Check persisted active DB ingestion jobs to prevent duplicate ingestion
        s_dt = datetime.combine(date.fromisoformat(start_date), time.min, tzinfo=timezone.utc)
        e_dt = datetime.combine(date.fromisoformat(end_date), time(23, 59, 59), tzinfo=timezone.utc)
        active_db_jobs = await find_active_ingestion_jobs(
            db,
            location_id=resolved_loc_id,
            start_dt_utc=s_dt,
            end_dt_utc=e_dt,
            providers=ingest_provider_names or ([db_provider] if db_provider else None),
        )
        if active_db_jobs:
            active_ids = sorted({j.job_id for j in active_db_jobs})
            return {
                "success": True,
                "cache_decision": "deduplicated_inflight_job",
                "external_calls_made": False,
                "is_stale_or_partial": True,
                "triggered_job_ids": active_ids,
                "fetch_slices": fetch_slices,
                "provider_warnings": [
                    f"Active ingestion job(s) {active_ids} already running/queued for this location and window."
                ],
                "availability": report,
                "observations_count": len(cached_rows),
                "observations": (
                    _serialize_observations(cached_rows, max_observations)
                    if include_observations
                    else []
                ),
            }

    # Step 2: Concurrency-safe in-flight deduplication for this request scope
    flight_key = (
        resolved_loc_id,
        start_date,
        end_date,
        data_type,
        cache_policy,
        preferred_source or "",
        tuple(req_pollutants),
    )

    shared_future: Optional[asyncio.Future[dict[str, Any]]] = None
    is_leader = False

    async with _ENSURE_FLIGHT_LOCK:
        existing_fut = _ACTIVE_ENSURE_FUTURES.get(flight_key)
        if existing_fut is not None and not existing_fut.done():
            shared_future = existing_fut
        else:
            loop = asyncio.get_running_loop()
            shared_future = loop.create_future()
            _ACTIVE_ENSURE_FUTURES[flight_key] = shared_future
            is_leader = True

    if not is_leader and shared_future is not None:
        leader_result = await shared_future
        out = dict(leader_result)
        out["provider_warnings"] = list(out.get("provider_warnings") or []) + [
            "Coalesced concurrent request onto in-flight ensure execution (duplicate ingestion prevented)."
        ]
        return out

    # Step 3: Leader executes ONLY missing slices via Phase 4
    assert shared_future is not None
    try:
        initial_cache_status = report["cache_status"]
        triggered_jobs: list[str] = []
        provider_warnings: list[str] = []
        provider_errors = 0
        provider_total = 0

        for sl in fetch_slices:
            job_res = await start_historical_ingestion(
                location_id=resolved_loc_id,
                start_date=sl["start_date"],
                end_date=sl["end_date"],
                pollutants=sl["pollutants"],
                sources=sl["sources"],
                radius_km=radius_km,
                max_stations=max_stations,
                run_in_background=run_in_background,
                session_factory=session_factory,
            )
            triggered_jobs.append(job_res["job_id"])
            for p_rep in job_res.get("providers") or []:
                provider_total += 1
                if p_rep["fetch_status"] in {"error", "unavailable", "partial"}:
                    if p_rep["fetch_status"] in {"error", "unavailable"}:
                        provider_errors += 1
                    if p_rep.get("error_message"):
                        provider_warnings.append(
                            f"{p_rep['provider']}: {p_rep['error_message']}"
                        )

        async with session_factory() as db:
            final_report, final_rows, _remaining_slices = await inspect_data_availability(
                db,
                location_id=resolved_loc_id,
                start_date=start_date,
                end_date=end_date,
                pollutants=req_pollutants,
                preferred_source=preferred_source,
                data_type=data_type,
                cache_policy=cache_policy,
                freshness_minutes=freshness_minutes,
                now_utc=now_utc,
            )

        if run_in_background:
            decision = "ingestion_queued"
            is_stale_or_partial = initial_cache_status != "complete_hit"
        elif provider_total > 0 and provider_errors >= provider_total:
            # Case E: Provider unavailable -> return existing cached records with stale/partial flag
            is_stale_or_partial = True
            decision = (
                "stale_fallback"
                if initial_cache_status == "stale"
                else "partial_fallback"
            )
        elif initial_cache_status == "stale":
            decision = "current_refreshed"
            is_stale_or_partial = final_report["cache_status"] != "complete_hit"
        elif initial_cache_status == "partial_hit":
            decision = "partial_refreshed"
            is_stale_or_partial = final_report["cache_status"] != "complete_hit"
        else:
            decision = "cache_miss_ingested"
            is_stale_or_partial = final_report["cache_status"] != "complete_hit"

        response_payload = {
            "success": True,
            "cache_decision": decision,
            "external_calls_made": True,
            "is_stale_or_partial": is_stale_or_partial,
            "triggered_job_ids": triggered_jobs,
            "fetch_slices": fetch_slices,
            "provider_warnings": provider_warnings,
            "availability": final_report,
            "observations_count": len(final_rows),
            "observations": (
                _serialize_observations(final_rows, max_observations)
                if include_observations
                else []
            ),
        }
        if not shared_future.done():
            shared_future.set_result(response_payload)
        return response_payload
    except Exception as exc:
        if not shared_future.done():
            shared_future.set_exception(exc)
        raise
    finally:
        async with _ENSURE_FLIGHT_LOCK:
            _ACTIVE_ENSURE_FUTURES.pop(flight_key, None)
