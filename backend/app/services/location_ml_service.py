from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timezone
import statistics
from typing import Any, Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.observation_repository import (
    find_nearby_location,
    get_location_by_id,
    query_air_quality_observations,
    query_stations_by_ids,
    query_weather_observations,
)
from app.db.session import AsyncSessionLocal
from app.ml.inference.anomaly_service import anomaly_detection_service
from app.ml.model_registry import (
    ANOMALY_ARTIFACT_PATH,
    evaluate_model_applicability,
    get_anomaly_model_metadata,
    load_anomaly_bundle,
)

logger = get_logger(__name__)

DB_POLLUTANT_TO_ML: dict[str, str] = {
    "PM2.5": "pm25",
    "PM10": "pm10",
    "NO2": "no2",
    "O3": "o3",
    "CO": "co_mg",
    "SO2": "so2",
}


def run_physical_consistency_checks(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Evaluate deterministic physical sensor consistency checks independently from
    unsupervised Isolation Forest scores (never conflating sensor faults with ML scores).
    """
    flags: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        pm25 = rec.get("pm25")
        pm10 = rec.get("pm10")
        issues: list[str] = []

        if pm25 is not None and pm10 is not None and pm25 > pm10 * 1.15 and pm25 >= 25.0:
            issues.append(f"PM2.5 ({pm25:.1f}) exceeds PM10 ({pm10:.1f}) by >15%")

        if idx >= 2 and pm25 is not None:
            p1 = records[idx - 1].get("pm25")
            p2 = records[idx - 2].get("pm25")
            if p1 is not None and p2 is not None and pm25 == p1 == p2:
                issues.append(f"Flatline constant PM2.5 reading ({pm25:.1f}) across 3 consecutive steps")

        if issues:
            flags.append(
                {
                    "timestamp": rec.get("timestamp"),
                    "station_id": rec.get("station_id"),
                    "issues": issues,
                }
            )
    return flags


async def run_location_historical_anomaly_detection(
    db: AsyncSession,
    *,
    location_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    city: Optional[str] = None,
    station_id: Optional[int] = None,
    start_date: str,
    end_date: str,
    data_type: str = "ground_station",
    persist: bool = True,
) -> dict[str, Any]:
    """
    Fetch historical PostgreSQL air-quality + weather observations for a location/station,
    validate physical consistency separately, assess Ahmedabad model applicability,
    run Isolation Forest inference, and optionally persist flagged events.
    """
    loc = None
    if location_id is not None:
        loc = await get_location_by_id(db, location_id)
        if loc is None:
            raise ValueError(f"Location id={location_id} was not found.")
    elif latitude is not None and longitude is not None:
        loc = await find_nearby_location(db, latitude=latitude, longitude=longitude, max_distance_km=5.0)

    if loc is None:
        raise ValueError(
            "No stored PostgreSQL Location matches the request; run Phase 5/6 ingestion first."
        )

    s_date = date.fromisoformat(start_date)
    e_date = date.fromisoformat(end_date)
    if e_date < s_date:
        raise ValueError("end_date must be greater than or equal to start_date.")

    start_dt_utc = datetime.combine(s_date, time.min, tzinfo=timezone.utc)
    end_dt_utc = datetime.combine(e_date, time(23, 59, 59), tzinfo=timezone.utc)

    aq_rows = await query_air_quality_observations(
        db,
        location_id=loc.id,
        start_dt_utc=start_dt_utc,
        end_dt_utc=end_dt_utc,
        observation_category=data_type,
        valid_only=True,
    )
    if station_id is not None:
        aq_rows = [r for r in aq_rows if r.station_id == station_id]

    if not aq_rows:
        raise ValueError(
            f"Insufficient valid {data_type} historical observations in PostgreSQL for location '{loc.name}' ({start_date}..{end_date})."
        )

    w_rows = await query_weather_observations(
        db,
        location_id=loc.id,
        start_dt_utc=start_dt_utc,
        end_dt_utc=end_dt_utc,
        station_id=station_id,
    )
    weather_by_ts: dict[datetime, Any] = {}
    for wr in w_rows:
        ts_u = wr.observed_at.replace(tzinfo=timezone.utc) if wr.observed_at.tzinfo is None else wr.observed_at.astimezone(timezone.utc)
        weather_by_ts[ts_u] = wr

    station_ids = sorted({r.station_id for r in aq_rows if r.station_id is not None})
    st_map = await query_stations_by_ids(db, station_ids)

    # Pivot per (station_id, observed_at) without fabricating missing readings
    grouped: dict[tuple[Optional[int], datetime], dict[str, Any]] = {}
    observed_pollutants: set[str] = set()
    pm25_values: list[float] = []

    for r in aq_rows:
        ts_u = r.observed_at.replace(tzinfo=timezone.utc) if r.observed_at.tzinfo is None else r.observed_at.astimezone(timezone.utc)
        ml_key = DB_POLLUTANT_TO_ML.get(r.pollutant)
        if not ml_key:
            continue
        observed_pollutants.add(r.pollutant)
        if r.pollutant == "PM2.5" and r.value is not None:
            pm25_values.append(float(r.value))

        gk = (r.station_id, ts_u)
        if gk not in grouped:
            st_obj = st_map.get(r.station_id) if r.station_id is not None else None
            ext_sid = (
                f"{st_obj.provider}_{st_obj.provider_station_id}"
                if st_obj
                else f"loc_{loc.id}_gridded"
            )
            grouped[gk] = {
                "timestamp": ts_u.isoformat(),
                "station_id": ext_sid,
                "city": loc.city or loc.name,
                "state": loc.state,
                "latitude": st_obj.latitude if st_obj else loc.latitude,
                "longitude": st_obj.longitude if st_obj else loc.longitude,
            }
        grouped[gk][ml_key] = float(r.value)

        wr = weather_by_ts.get(ts_u)
        if wr is not None:
            if wr.temperature_2m is not None:
                grouped[gk]["temperature_2m"] = wr.temperature_2m
            if wr.relative_humidity_2m is not None:
                grouped[gk]["relative_humidity_2m"] = wr.relative_humidity_2m
            if wr.wind_speed_10m is not None:
                grouped[gk]["wind_speed_10m"] = wr.wind_speed_10m
            if wr.wind_direction_10m is not None:
                grouped[gk]["wind_direction_10m"] = wr.wind_direction_10m
            if wr.surface_pressure is not None:
                grouped[gk]["surface_pressure"] = wr.surface_pressure
            if wr.precipitation is not None:
                grouped[gk]["precipitation"] = wr.precipitation

    ordered_records = [grouped[k] for k in sorted(grouped.keys(), key=lambda x: (x[1], str(x[0] or 0)))]
    if not ordered_records:
        raise ValueError("No valid pollutant rows compatible with anomaly feature schema.")

    physical_checks = run_physical_consistency_checks(ordered_records)
    bundle = load_anomaly_bundle(ANOMALY_ARTIFACT_PATH)
    applicability = evaluate_model_applicability(
        bundle,
        city=city or loc.city or loc.name,
        latitude=loc.latitude,
        longitude=loc.longitude,
        available_pollutants=sorted(observed_pollutants),
        sample_pm25_median=statistics.median(pm25_values) if pm25_values else None,
        has_weather_features=bool(weather_by_ts),
    )

    ml_result = anomaly_detection_service.detect_anomalies(
        hourly_readings=ordered_records,
        persist_detections=persist,
    )
    pending_to_store = ml_result.pop("pending_storage_records", [])
    stored_ids: list[int] = []
    if persist and pending_to_store:
        stored_ids = await anomaly_detection_service.persist_to_db(db, pending_to_store)
    ml_result["stored_record_ids"] = stored_ids
    ml_result["physical_consistency_checks"] = {
        "flags_count": len(physical_checks),
        "flags": physical_checks[:20],
        "note": "Physical consistency rules evaluated independently of Isolation Forest score.",
    }
    ml_result["model_applicability"] = applicability
    ml_result["location"] = {
        "location_id": loc.id,
        "name": loc.name,
        "city": loc.city,
        "state": loc.state,
        "latitude": loc.latitude,
        "longitude": loc.longitude,
    }
    return ml_result


async def get_registered_model_status(
    *,
    city: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_id: Optional[int] = None,
    pollutants: Optional[list[str]] = None,
    session_factory: Callable[..., Any] = AsyncSessionLocal,
) -> dict[str, Any]:
    meta = get_anomaly_model_metadata()

    if location_id is not None:
        async with session_factory() as db:
            loc = await get_location_by_id(db, location_id)
        if loc is None:
            raise ValueError(f"Location id={location_id} was not found.")
        city = city or loc.city or loc.name
        latitude = loc.latitude if latitude is None else latitude
        longitude = loc.longitude if longitude is None else longitude

    applicability = None
    if meta.get("model_status") != "artifact_missing" and (
        city is not None or (latitude is not None and longitude is not None) or pollutants is not None
    ):
        bundle = load_anomaly_bundle(ANOMALY_ARTIFACT_PATH)
        applicability = evaluate_model_applicability(
            bundle,
            city=city,
            latitude=latitude,
            longitude=longitude,
            available_pollutants=pollutants,
        )

    return {
        "success": True,
        "anomaly_model": meta,
        "forecast_strategy": {
            "primary_provider": "open_meteo_forecast",
            "local_ml_fallback_model": "RidgeRegressor(chronological_lag_weather)",
            "policy": (
                "Prefer external Open-Meteo hourly forecasts when PM2.5/PM10 coverage "
                "is sufficient; evaluate local Ridge vs persistence baseline only "
                "when >= 72h historical DB records exist without training unnecessary per-locality models."
            ),
        },
        "applicability_assessment": applicability,
    }
