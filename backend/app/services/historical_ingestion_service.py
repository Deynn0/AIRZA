from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable, Optional
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.db.observation_repository import (
    create_or_update_ingestion_metadata,
    get_ingestion_job_records,
    get_location_by_id,
    upsert_air_quality_observations,
    upsert_location,
    upsert_monitoring_stations,
    upsert_weather_observations,
)
from app.models.location import MonitoringStationRecord
from app.db.session import AsyncSessionLocal
from app.ingestion.cpcb_client import fetch_cpcb_historical_for_location
from app.ingestion.openaq_client import fetch_openaq_historical_measurements
from app.ingestion.openmeteo_client import fetch_openmeteo_aq_long_observations
from app.ingestion.weather_client import fetch_openmeteo_weather_for_coords
from app.processing.cleaning import (
    normalize_historical_observations,
    normalize_weather_observation_set,
)
from app.services.geocoding_service import reverse_geocode
from app.services.station_discovery_service import discover_nearby_stations

logger = get_logger(__name__)

# Keep strong references to running background tasks so Python GC never drops them
_BACKGROUND_TASKS: dict[str, asyncio.Task[Any]] = {}

SOURCE_TO_META_KEY: dict[str, tuple[str, str]] = {
    "openaq": ("openaq_v3", "air_quality"),
    "cpcb": ("cpcb_datagovin", "air_quality"),
    "openmeteo_aq": ("open_meteo_cams", "air_quality"),
    "openmeteo_weather": ("open_meteo_weather", "weather"),
}


def _date_bounds_utc(start_date: str, end_date: str) -> tuple[datetime, datetime]:
    s_dt = datetime.combine(datetime.strptime(start_date, "%Y-%m-%d").date(), time.min, tzinfo=timezone.utc)
    e_dt = datetime.combine(datetime.strptime(end_date, "%Y-%m-%d").date(), time(23, 59, 59), tzinfo=timezone.utc)
    return s_dt, e_dt


def _compute_missing_date_ranges(
    req_start: datetime,
    req_end: datetime,
    dl_start: Optional[datetime],
    dl_end: Optional[datetime],
) -> list[dict[str, str]]:
    if dl_start is None or dl_end is None:
        return [{"start": req_start.isoformat(), "end": req_end.isoformat()}]
    gaps: list[dict[str, str]] = []
    if (dl_start - req_start) > timedelta(hours=2):
        gaps.append({"start": req_start.isoformat(), "end": dl_start.isoformat()})
    if (req_end - dl_end) > timedelta(hours=2):
        gaps.append({"start": dl_end.isoformat(), "end": req_end.isoformat()})
    return gaps


def _map_source_status(status: str, records_upserted: int) -> str:
    if status in {"error", "partial", "unavailable"}:
        return status
    return "success" if records_upserted > 0 else "empty"


async def _resolve_or_upsert_location(
    db: AsyncSession,
    *,
    location_id: Optional[int],
    latitude: Optional[float],
    longitude: Optional[float],
    location_name: Optional[str],
    city: Optional[str],
    state: Optional[str],
) -> tuple[Any, dict[str, Any]]:
    if location_id is not None:
        loc = await get_location_by_id(db, location_id)
        if loc is None:
            raise ValueError(f"Location id={location_id} was not found.")
        return loc, {
            "name": loc.name,
            "city": loc.city,
            "state": loc.state,
            "latitude": loc.latitude,
            "longitude": loc.longitude,
        }

    assert latitude is not None and longitude is not None
    rev_meta: dict[str, Any] = {}
    if not location_name or not state:
        try:
            rev = await asyncio.wait_for(reverse_geocode(latitude, longitude), timeout=3.0)
            rev_meta = rev.get("location") or {}
        except Exception:
            rev_meta = {}

    final_name = (location_name or rev_meta.get("name") or f"Location ({latitude:.4f}, {longitude:.4f})").strip()
    final_city = city or rev_meta.get("city")
    final_state = state or rev_meta.get("state") or "Unknown"

    loc = await upsert_location(
        db,
        name=final_name,
        display_name=rev_meta.get("display_name"),
        city=final_city,
        district=rev_meta.get("district"),
        state=final_state,
        country=rev_meta.get("country") or "India",
        country_code=rev_meta.get("country_code") or "IN",
        latitude=latitude,
        longitude=longitude,
        location_type=rev_meta.get("location_type") or "locality",
        geocoding_provider=rev_meta.get("provider"),
    )
    return loc, {
        "name": loc.name,
        "city": loc.city,
        "state": loc.state,
        "latitude": loc.latitude,
        "longitude": loc.longitude,
    }


def _aggregate_job_response(
    job_id: str,
    loc: Any,
    start_date: str,
    end_date: str,
    rows: list[Any],
    stations_discovered: int = 0,
    override_message: Optional[str] = None,
) -> dict[str, Any]:
    statuses = [r.fetch_status for r in rows]
    total_upserted = sum(int(r.records_upserted or 0) for r in rows)

    if any(s == "running" for s in statuses):
        overall = "running"
    elif any(s == "queued" for s in statuses) and not any(s in {"success", "error", "partial", "empty", "unavailable"} for s in statuses):
        overall = "queued"
    elif any(s == "interrupted" for s in statuses):
        overall = "interrupted"
    elif statuses and all(s in {"error", "unavailable"} for s in statuses):
        overall = "error" if any(s == "error" for s in statuses) else "unavailable"
    elif any(s in {"error", "partial", "unavailable"} for s in statuses):
        overall = "partial"
    elif any(s == "success" for s in statuses):
        overall = "success"
    else:
        overall = "empty"

    providers_out = [
        {
            "provider": r.provider,
            "dataset_kind": r.dataset_kind,
            "fetch_status": r.fetch_status,
            "records_upserted": int(r.records_upserted or 0),
            "requested_start_at": r.requested_start_at,
            "requested_end_at": r.requested_end_at,
            "downloaded_start_at": r.downloaded_start_at,
            "downloaded_end_at": r.downloaded_end_at,
            "missing_date_ranges": list(r.missing_date_ranges or []),
            "checkpoint_state": dict(r.checkpoint_state or {}),
            "error_message": r.error_message,
            "last_successful_ingestion_at": r.last_successful_ingestion_at,
        }
        for r in rows
    ]

    return {
        "success": True,
        "job_id": job_id,
        "status": overall,
        "location_id": loc.id,
        "location_name": loc.name,
        "latitude": loc.latitude,
        "longitude": loc.longitude,
        "start_date": start_date,
        "end_date": end_date,
        "stations_discovered": stations_discovered,
        "total_records_upserted": total_upserted,
        "providers": providers_out,
        "message": override_message
        or f"Historical ingestion job {job_id} status={overall} ({total_upserted} records persisted).",
    }


async def _execute_ingestion_job(
    *,
    job_id: str,
    location_id: int,
    start_date: str,
    end_date: str,
    pollutants: Optional[list[str]],
    sources: list[str],
    radius_km: float,
    max_stations: int,
    session_factory: Callable[[], AsyncSession],
) -> None:
    req_start_dt, req_end_dt = _date_bounds_utc(start_date, end_date)

    async with session_factory() as db:
        loc = await get_location_by_id(db, location_id)
        if loc is None:
            logger.error("Ingestion job %s aborted: location %s missing.", job_id, location_id)
            return

        existing_rows = await get_ingestion_job_records(db, job_id)
        meta_by_key = {(r.provider, r.dataset_kind): r for r in existing_rows}

        # Discover nearby ground stations when ground providers are requested
        openaq_stations: list[dict[str, Any]] = []
        station_id_map: dict[tuple[str, str], int] = {}

        if any(s in {"openaq", "cpcb"} for s in sources):
            try:
                discovery = await discover_nearby_stations(
                    latitude=loc.latitude,
                    longitude=loc.longitude,
                    radius_km=radius_km,
                    limit=max(10, max_stations),
                    include_latest=False,
                )
                discovered_stations = discovery.get("stations") or []
                upserted_map = await upsert_monitoring_stations(
                    db, discovered_stations, location_id=loc.id
                )
                for (prov, ext_id), st_row in upserted_map.items():
                    station_id_map[(prov, ext_id)] = st_row.id
                openaq_stations = [
                    st for st in discovered_stations if st.get("provider") == "openaq"
                ][:max_stations]
            except Exception as exc:
                logger.warning("Station discovery during ingestion job %s failed: %s", job_id, exc)

        base_job_params = {
            "start_date": start_date,
            "end_date": end_date,
            "pollutants": pollutants,
            "sources": sources,
            "radius_km": radius_km,
            "max_stations": max_stations,
        }

        try:
            for src in sources:
                provider_name, dataset_kind = SOURCE_TO_META_KEY[src]
                existing_meta = meta_by_key.get((provider_name, dataset_kind))
                existing_cp = dict((existing_meta.checkpoint_state or {}) if existing_meta else {})

                if existing_meta and existing_meta.fetch_status == "success":
                    logger.info("Job %s skipping completed provider %s", job_id, provider_name)
                    continue

                checkpoint_payload = {**base_job_params, **existing_cp, "completed": False}
                prev_upserted = int(existing_meta.records_upserted or 0) if existing_meta else 0

                await create_or_update_ingestion_metadata(
                    db,
                    job_id=job_id,
                    provider=provider_name,
                    dataset_kind=dataset_kind,
                    location_id=loc.id,
                    station_id=None,
                    requested_start_at=req_start_dt,
                    requested_end_at=req_end_dt,
                    fetch_status="running",
                    checkpoint_state=checkpoint_payload,
                    records_upserted=prev_upserted,
                    error_message=None,
                )

                if src == "openaq":
                    async def _on_openaq_checkpoint(sensor_state: dict[str, Any]) -> None:
                        await create_or_update_ingestion_metadata(
                            db,
                            job_id=job_id,
                            provider="openaq_v3",
                            dataset_kind="air_quality",
                            location_id=loc.id,
                            station_id=None,
                            requested_start_at=req_start_dt,
                            requested_end_at=req_end_dt,
                            fetch_status="running",
                            checkpoint_state={**checkpoint_payload, **sensor_state},
                            records_upserted=prev_upserted,
                        )

                    raw_oa, oa_state, oa_report = await fetch_openaq_historical_measurements(
                        stations=openaq_stations,
                        start_date=start_date,
                        end_date=end_date,
                        pollutants=pollutants,
                        max_stations=max_stations,
                        resume_state=existing_cp,
                        on_checkpoint=_on_openaq_checkpoint,
                    )
                    norm_rows, _stats = normalize_historical_observations(
                        raw_oa,
                        location_id=loc.id,
                        station_id_map=station_id_map,
                        requested_pollutants=pollutants,
                    )
                    inserted = await upsert_air_quality_observations(db, norm_rows)
                    total_for_provider = prev_upserted + inserted
                    dl_start = min((r["observed_at"] for r in norm_rows), default=None)
                    dl_end = max((r["observed_at"] for r in norm_rows), default=None)
                    final_status = _map_source_status(oa_report.status, total_for_provider)
                    missing_gaps = _compute_missing_date_ranges(req_start_dt, req_end_dt, dl_start, dl_end)
                    final_cp = {**checkpoint_payload, **oa_state, "completed": final_status in {"success", "empty"}}

                    await create_or_update_ingestion_metadata(
                        db,
                        job_id=job_id,
                        provider="openaq_v3",
                        dataset_kind="air_quality",
                        location_id=loc.id,
                        station_id=None,
                        requested_start_at=req_start_dt,
                        requested_end_at=req_end_dt,
                        fetch_status=final_status,
                        downloaded_start_at=dl_start,
                        downloaded_end_at=dl_end,
                        missing_date_ranges=missing_gaps,
                        checkpoint_state=final_cp,
                        records_upserted=total_for_provider,
                        error_message=oa_report.message if final_status in {"error", "unavailable", "partial"} else None,
                        last_successful_ingestion_at=datetime.now(timezone.utc) if total_for_provider > 0 else None,
                    )

                elif src == "cpcb":
                    raw_cpcb, cpcb_extra, cpcb_report = await fetch_cpcb_historical_for_location(
                        latitude=loc.latitude,
                        longitude=loc.longitude,
                        start_date=start_date,
                        end_date=end_date,
                        radius_km=radius_km,
                        state_hint=loc.state if loc.state != "Unknown" else None,
                        pollutants=pollutants,
                    )
                    if cpcb_extra.get("stations"):
                        st_map = await upsert_monitoring_stations(
                            db, cpcb_extra["stations"], location_id=loc.id
                        )
                        for (prov, ext_id), st_row in st_map.items():
                            station_id_map[(prov, ext_id)] = st_row.id

                    norm_rows, _stats = normalize_historical_observations(
                        raw_cpcb,
                        location_id=loc.id,
                        station_id_map=station_id_map,
                        requested_pollutants=pollutants,
                    )
                    inserted = await upsert_air_quality_observations(db, norm_rows)
                    total_for_provider = prev_upserted + inserted
                    dl_start = min((r["observed_at"] for r in norm_rows), default=None)
                    dl_end = max((r["observed_at"] for r in norm_rows), default=None)
                    final_status = _map_source_status(cpcb_report.status, total_for_provider)
                    missing_gaps = _compute_missing_date_ranges(req_start_dt, req_end_dt, dl_start, dl_end)
                    final_cp = {**checkpoint_payload, "completed": final_status in {"success", "empty"}}

                    await create_or_update_ingestion_metadata(
                        db,
                        job_id=job_id,
                        provider="cpcb_datagovin",
                        dataset_kind="air_quality",
                        location_id=loc.id,
                        station_id=None,
                        requested_start_at=req_start_dt,
                        requested_end_at=req_end_dt,
                        fetch_status=final_status,
                        downloaded_start_at=dl_start,
                        downloaded_end_at=dl_end,
                        missing_date_ranges=missing_gaps,
                        checkpoint_state=final_cp,
                        records_upserted=total_for_provider,
                        error_message=cpcb_report.message if final_status in {"error", "unavailable", "partial"} else None,
                        last_successful_ingestion_at=datetime.now(timezone.utc) if total_for_provider > 0 else None,
                    )

                elif src == "openmeteo_aq":
                    raw_om, om_report = await fetch_openmeteo_aq_long_observations(
                        latitude=loc.latitude,
                        longitude=loc.longitude,
                        start_date=start_date,
                        end_date=end_date,
                        pollutants=pollutants,
                    )
                    norm_rows, _stats = normalize_historical_observations(
                        raw_om,
                        location_id=loc.id,
                        station_id_map={},  # gridded estimates always keep station_id=None
                        requested_pollutants=pollutants,
                    )
                    inserted = await upsert_air_quality_observations(db, norm_rows)
                    total_for_provider = prev_upserted + inserted
                    dl_start = min((r["observed_at"] for r in norm_rows), default=None)
                    dl_end = max((r["observed_at"] for r in norm_rows), default=None)
                    final_status = _map_source_status(om_report.status, total_for_provider)
                    missing_gaps = _compute_missing_date_ranges(req_start_dt, req_end_dt, dl_start, dl_end)
                    final_cp = {**checkpoint_payload, "completed": final_status in {"success", "empty"}}

                    await create_or_update_ingestion_metadata(
                        db,
                        job_id=job_id,
                        provider="open_meteo_cams",
                        dataset_kind="air_quality",
                        location_id=loc.id,
                        station_id=None,
                        requested_start_at=req_start_dt,
                        requested_end_at=req_end_dt,
                        fetch_status=final_status,
                        downloaded_start_at=dl_start,
                        downloaded_end_at=dl_end,
                        missing_date_ranges=missing_gaps,
                        checkpoint_state=final_cp,
                        records_upserted=total_for_provider,
                        error_message=om_report.message if final_status in {"error", "unavailable", "partial"} else None,
                        last_successful_ingestion_at=datetime.now(timezone.utc) if total_for_provider > 0 else None,
                    )

                elif src == "openmeteo_weather":
                    wset, w_report = await fetch_openmeteo_weather_for_coords(
                        latitude=loc.latitude,
                        longitude=loc.longitude,
                        start_date=start_date,
                        end_date=end_date,
                    )
                    weather_rows, _wstats = normalize_weather_observation_set(
                        wset,
                        location_id=loc.id,
                        station_id=None,
                        ref_lat=loc.latitude,
                        ref_lon=loc.longitude,
                    )
                    inserted = await upsert_weather_observations(db, weather_rows)
                    total_for_provider = prev_upserted + inserted
                    dl_start = min((r["observed_at"] for r in weather_rows), default=None)
                    dl_end = max((r["observed_at"] for r in weather_rows), default=None)
                    final_status = _map_source_status(w_report.status, total_for_provider)
                    missing_gaps = _compute_missing_date_ranges(req_start_dt, req_end_dt, dl_start, dl_end)
                    final_cp = {**checkpoint_payload, "completed": final_status in {"success", "empty"}}

                    await create_or_update_ingestion_metadata(
                        db,
                        job_id=job_id,
                        provider="open_meteo_weather",
                        dataset_kind="weather",
                        location_id=loc.id,
                        station_id=None,
                        requested_start_at=req_start_dt,
                        requested_end_at=req_end_dt,
                        fetch_status=final_status,
                        downloaded_start_at=dl_start,
                        downloaded_end_at=dl_end,
                        missing_date_ranges=missing_gaps,
                        checkpoint_state=final_cp,
                        records_upserted=total_for_provider,
                        error_message=w_report.message if final_status in {"error", "unavailable", "partial"} else None,
                        last_successful_ingestion_at=datetime.now(timezone.utc) if total_for_provider > 0 else None,
                    )

        except (asyncio.CancelledError, Exception) as exc:
            logger.warning("Ingestion job %s interrupted: %s", job_id, exc)
            rows_now = await get_ingestion_job_records(db, job_id)
            for row in rows_now:
                if row.fetch_status in {"queued", "running"}:
                    await create_or_update_ingestion_metadata(
                        db,
                        job_id=job_id,
                        provider=row.provider,
                        dataset_kind=row.dataset_kind,
                        location_id=row.location_id,
                        station_id=row.station_id,
                        requested_start_at=row.requested_start_at,
                        requested_end_at=row.requested_end_at,
                        fetch_status="interrupted",
                        checkpoint_state=row.checkpoint_state,
                        records_upserted=row.records_upserted,
                        error_message=f"Interrupted: {exc}",
                    )
            if isinstance(exc, asyncio.CancelledError):
                raise


async def _count_location_stations(db: AsyncSession, location_id: int) -> int:
    res = await db.execute(
        select(func.count(MonitoringStationRecord.id)).where(
            MonitoringStationRecord.location_id == location_id
        )
    )
    return int(res.scalar_one() or 0)


async def start_historical_ingestion(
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
    sources: Optional[list[str]] = None,
    radius_km: float = 25.0,
    max_stations: int = 5,
    run_in_background: bool = True,
    background_scheduler: Optional[Callable[..., Any]] = None,
    session_factory: Callable[[], AsyncSession] = AsyncSessionLocal,
) -> dict[str, Any]:
    """
    Create a persistent location-based historical ingestion job and run it either
    in the background (returning job_id immediately) or synchronously.
    """
    chosen_sources = list(sources or ["openaq", "cpcb", "openmeteo_aq", "openmeteo_weather"])
    req_start_dt, req_end_dt = _date_bounds_utc(start_date, end_date)
    job_id = f"ing_{uuid.uuid4().hex[:12]}"

    async with session_factory() as db:
        loc, _ = await _resolve_or_upsert_location(
            db,
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            location_name=location_name,
            city=city,
            state=state,
        )
        base_cp = {
            "start_date": start_date,
            "end_date": end_date,
            "pollutants": pollutants,
            "sources": chosen_sources,
            "radius_km": radius_km,
            "max_stations": max_stations,
            "completed": False,
        }
        for src in chosen_sources:
            provider_name, dataset_kind = SOURCE_TO_META_KEY[src]
            await create_or_update_ingestion_metadata(
                db,
                job_id=job_id,
                provider=provider_name,
                dataset_kind=dataset_kind,
                location_id=loc.id,
                station_id=None,
                requested_start_at=req_start_dt,
                requested_end_at=req_end_dt,
                fetch_status="queued",
                checkpoint_state=base_cp,
                records_upserted=0,
            )

    if run_in_background:
        job_kwargs = {
            "job_id": job_id,
            "location_id": loc.id,
            "start_date": start_date,
            "end_date": end_date,
            "pollutants": pollutants,
            "sources": chosen_sources,
            "radius_km": radius_km,
            "max_stations": max_stations,
            "session_factory": session_factory,
        }
        if background_scheduler is not None:
            background_scheduler(_execute_ingestion_job, **job_kwargs)
        else:
            task = asyncio.create_task(_execute_ingestion_job(**job_kwargs))
            _BACKGROUND_TASKS[job_id] = task
            task.add_done_callback(lambda _t, jid=job_id: _BACKGROUND_TASKS.pop(jid, None))

        async with session_factory() as db:
            rows = await get_ingestion_job_records(db, job_id)
            return _aggregate_job_response(
                job_id,
                loc,
                start_date,
                end_date,
                rows,
                override_message=f"Historical ingestion job {job_id} queued in background.",
            )

    await _execute_ingestion_job(
        job_id=job_id,
        location_id=loc.id,
        start_date=start_date,
        end_date=end_date,
        pollutants=pollutants,
        sources=chosen_sources,
        radius_km=radius_km,
        max_stations=max_stations,
        session_factory=session_factory,
    )
    async with session_factory() as db:
        rows = await get_ingestion_job_records(db, job_id)
        stations_cnt = await _count_location_stations(db, loc.id)
        return _aggregate_job_response(
            job_id, loc, start_date, end_date, rows, stations_discovered=stations_cnt
        )


async def get_historical_ingestion_status(
    job_id: str,
    session_factory: Callable[[], AsyncSession] = AsyncSessionLocal,
) -> Optional[dict[str, Any]]:
    async with session_factory() as db:
        rows = await get_ingestion_job_records(db, job_id)
        if not rows:
            return None
        loc = await get_location_by_id(db, rows[0].location_id)
        if loc is None:
            return None
        cp0 = rows[0].checkpoint_state or {}
        start_date = str(cp0.get("start_date") or rows[0].requested_start_at.date().isoformat())
        end_date = str(cp0.get("end_date") or rows[0].requested_end_at.date().isoformat())
        stations_cnt = await _count_location_stations(db, loc.id)
        return _aggregate_job_response(
            job_id, loc, start_date, end_date, rows, stations_discovered=stations_cnt
        )


async def resume_historical_ingestion(
    job_id: str,
    *,
    run_in_background: bool = False,
    session_factory: Callable[[], AsyncSession] = AsyncSessionLocal,
) -> Optional[dict[str, Any]]:
    """
    Resume an interrupted, partial, or failed historical ingestion job using
    persisted checkpoint_state without re-downloading completed providers/sensors.
    """
    async with session_factory() as db:
        rows = await get_ingestion_job_records(db, job_id)
        if not rows:
            return None
        loc = await get_location_by_id(db, rows[0].location_id)
        if loc is None:
            return None
        cp0 = rows[0].checkpoint_state or {}
        start_date = str(cp0.get("start_date") or rows[0].requested_start_at.date().isoformat())
        end_date = str(cp0.get("end_date") or rows[0].requested_end_at.date().isoformat())
        pollutants = cp0.get("pollutants")
        sources = list(cp0.get("sources") or ["openaq", "cpcb", "openmeteo_aq", "openmeteo_weather"])
        radius_km = float(cp0.get("radius_km", 25.0))
        max_stations = int(cp0.get("max_stations", 5))

    if run_in_background:
        task = asyncio.create_task(
            _execute_ingestion_job(
                job_id=job_id,
                location_id=loc.id,
                start_date=start_date,
                end_date=end_date,
                pollutants=pollutants,
                sources=sources,
                radius_km=radius_km,
                max_stations=max_stations,
                session_factory=session_factory,
            )
        )
        _BACKGROUND_TASKS[job_id] = task
        task.add_done_callback(lambda _t, jid=job_id: _BACKGROUND_TASKS.pop(jid, None))
        return await get_historical_ingestion_status(job_id, session_factory=session_factory)

    await _execute_ingestion_job(
        job_id=job_id,
        location_id=loc.id,
        start_date=start_date,
        end_date=end_date,
        pollutants=pollutants,
        sources=sources,
        radius_km=radius_km,
        max_stations=max_stations,
        session_factory=session_factory,
    )
    return await get_historical_ingestion_status(job_id, session_factory=session_factory)
