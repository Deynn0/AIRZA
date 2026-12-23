from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.air_quality import AirQualityObservation, IngestionMetadata
from app.models.forecast import ForecastObservation
from app.models.location import Location, MonitoringStationRecord
from app.models.weather import WeatherObservation


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_location_canonical_key(
    name: str,
    state: str,
    country_code: str,
    latitude: float,
    longitude: float,
) -> str:
    norm_name = re.sub(r"\s+", " ", (name or "").strip().lower())
    norm_state = re.sub(r"\s+", " ", (state or "").strip().lower())
    norm_cc = (country_code or "IN").strip().upper()
    return f"{norm_cc}|{norm_state}|{norm_name}|{round(latitude, 3):.3f},{round(longitude, 3):.3f}"


def compute_aq_observation_key(
    provider: str,
    observation_category: str,
    location_id: int,
    station_id: Optional[int],
    sensor_id: Optional[str],
    pollutant: str,
    observed_at_utc: datetime,
) -> str:
    raw = "|".join(
        [
            provider.strip().lower(),
            observation_category.strip().lower(),
            str(location_id),
            str(station_id) if station_id is not None else "none",
            (sensor_id or "none").strip().lower(),
            pollutant.strip().upper(),
            _ensure_utc(observed_at_utc).isoformat(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_weather_observation_key(
    source: str,
    location_id: int,
    station_id: Optional[int],
    observed_at_utc: datetime,
) -> str:
    raw = "|".join(
        [
            source.strip().lower(),
            str(location_id),
            str(station_id) if station_id is not None else "none",
            _ensure_utc(observed_at_utc).isoformat(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_forecast_key(
    provider: str,
    model_name: Optional[str],
    location_id: int,
    issued_at_utc: datetime,
    forecast_for_utc: datetime,
) -> str:
    raw = "|".join(
        [
            provider.strip().lower(),
            (model_name or "default").strip().lower(),
            str(location_id),
            _ensure_utc(issued_at_utc).isoformat(),
            _ensure_utc(forecast_for_utc).isoformat(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _build_upsert(db: AsyncSession, model: Any, values: list[dict[str, Any]], index_elements: list[str], update_cols: list[str]):
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "postgresql"
    if dialect_name == "sqlite":
        stmt = sqlite_insert(model).values(values)
    else:
        stmt = pg_insert(model).values(values)
    update_map = {col: getattr(stmt.excluded, col) for col in update_cols}
    return stmt.on_conflict_do_update(index_elements=index_elements, set_=update_map)


def _infer_monitor_type(station: dict[str, Any]) -> str:
    explicit = str(station.get("monitor_type") or "").strip().lower()
    if explicit in {"government", "community", "private", "unknown"}:
        return explicit
    source_type = str(station.get("source_type") or "").lower()
    upstream = str(station.get("upstream_provider") or "").lower()
    if "government" in source_type or any(
        tag in upstream for tag in ("cpcb", "gpcb", "dpcc", "mpcb", "iitm", "spcb", "caaqm")
    ):
        return "government"
    if station.get("is_monitor") is False or "airgradient" in upstream:
        return "community"
    if station.get("is_monitor") is True:
        return "government" if "airnow" in upstream else "unknown"
    return "unknown"


async def upsert_location(
    db: AsyncSession,
    *,
    name: str,
    latitude: float,
    longitude: float,
    state: str = "Unknown",
    city: Optional[str] = None,
    district: Optional[str] = None,
    display_name: Optional[str] = None,
    country: str = "India",
    country_code: str = "IN",
    location_type: str = "locality",
    geocoding_provider: Optional[str] = None,
) -> Location:
    canonical_key = compute_location_canonical_key(
        name=name,
        state=state,
        country_code=country_code,
        latitude=latitude,
        longitude=longitude,
    )
    now_utc = datetime.now(timezone.utc)
    payload = {
        "canonical_key": canonical_key,
        "name": name.strip()[:160],
        "display_name": display_name[:350] if display_name else None,
        "city": city[:120] if city else None,
        "district": district[:120] if district else None,
        "state": (state or "Unknown")[:120],
        "country": (country or "India")[:80],
        "country_code": (country_code or "IN")[:4].upper(),
        "latitude": round(float(latitude), 6),
        "longitude": round(float(longitude), 6),
        "location_type": (location_type or "locality")[:50],
        "geocoding_provider": geocoding_provider[:40] if geocoding_provider else None,
        "updated_at": now_utc,
    }
    stmt = _build_upsert(
        db,
        Location,
        [payload],
        index_elements=["canonical_key"],
        update_cols=[
            "display_name",
            "city",
            "district",
            "state",
            "location_type",
            "geocoding_provider",
            "updated_at",
        ],
    )
    await db.execute(stmt)
    await db.commit()
    res = await db.execute(select(Location).where(Location.canonical_key == canonical_key))
    return res.scalar_one()


async def get_location_by_id(db: AsyncSession, location_id: int) -> Optional[Location]:
    res = await db.execute(select(Location).where(Location.id == location_id))
    return res.scalar_one_or_none()


async def upsert_monitoring_stations(
    db: AsyncSession,
    stations: list[dict[str, Any]],
    location_id: Optional[int] = None,
) -> dict[tuple[str, str], MonitoringStationRecord]:
    """
    Idempotently upsert provider-specific station records keyed on
    (provider, provider_station_id) and return a mapping back to ORM rows.
    """
    if not stations:
        return {}

    now_utc = datetime.now(timezone.utc)
    values_by_pair: dict[tuple[str, str], dict[str, Any]] = {}

    for st in stations:
        provider = str(st.get("provider") or "").strip()[:40]
        ext_id = str(st.get("provider_station_id") or "").strip()[:160]
        if not provider or not ext_id:
            continue

        meta_last = st.get("metadata_last_seen_at")
        meta_dt: Optional[datetime] = None
        if isinstance(meta_last, datetime):
            meta_dt = _ensure_utc(meta_last)
        elif isinstance(meta_last, str) and meta_last.strip():
            try:
                meta_dt = _ensure_utc(datetime.fromisoformat(meta_last.replace("Z", "+00:00")))
            except ValueError:
                meta_dt = None

        station_meta = dict(st.get("station_metadata") or {})
        if st.get("sensors") and "sensors" not in station_meta:
            station_meta["sensors"] = st["sensors"]
        if st.get("source_attribution") and "attribution" not in station_meta:
            station_meta["attribution"] = st["source_attribution"]
        if st.get("source_license") and "license" not in station_meta:
            station_meta["license"] = st["source_license"]

        pair = (provider, ext_id)
        values_by_pair[pair] = {
            "location_id": st.get("location_id") if st.get("location_id") is not None else location_id,
            "provider": provider,
            "provider_station_id": ext_id,
            "upstream_provider": (st.get("upstream_provider") or None),
            "station_name": str(st.get("station_name") or ext_id)[:255],
            "latitude": float(st["latitude"]),
            "longitude": float(st["longitude"]),
            "city": st.get("city"),
            "district": st.get("district"),
            "state": st.get("state"),
            "owner": st.get("owner"),
            "monitor_type": _infer_monitor_type(st),
            "is_monitor": st.get("is_monitor"),
            "is_mobile": st.get("is_mobile"),
            "available_pollutants": list(st.get("available_pollutants") or []),
            "station_metadata": station_meta,
            "metadata_last_seen_at": meta_dt,
            "updated_at": now_utc,
        }

    values = list(values_by_pair.values())
    if not values:
        return {}

    for i in range(0, len(values), 100):
        chunk = values[i : i + 100]
        stmt = _build_upsert(
            db,
            MonitoringStationRecord,
            chunk,
            index_elements=["provider", "provider_station_id"],
            update_cols=[
                "location_id",
                "upstream_provider",
                "station_name",
                "latitude",
                "longitude",
                "city",
                "district",
                "state",
                "owner",
                "monitor_type",
                "is_monitor",
                "is_mobile",
                "available_pollutants",
                "station_metadata",
                "metadata_last_seen_at",
                "updated_at",
            ],
        )
        await db.execute(stmt)

    await db.commit()

    providers = list({p for p, _ in values_by_pair})
    ext_ids = list({eid for _, eid in values_by_pair})
    res = await db.execute(
        select(MonitoringStationRecord).where(
            MonitoringStationRecord.provider.in_(providers),
            MonitoringStationRecord.provider_station_id.in_(ext_ids),
        )
    )
    rows = res.scalars().all()
    return {
        (r.provider, r.provider_station_id): r
        for r in rows
        if (r.provider, r.provider_station_id) in values_by_pair
    }


async def upsert_air_quality_observations(
    db: AsyncSession,
    records: list[dict[str, Any]],
    batch_size: int = 200,
) -> int:
    """
    Bulk idempotent upsert into `air_quality_observations` keyed by `observation_key`.
    Supports nullable `station_id` (gridded estimates), multi-sensor `sensor_id`,
    and nullable `value` (`data_quality_status='missing'`).
    """
    if not records:
        return 0

    now_utc = datetime.now(timezone.utc)
    deduped: dict[str, dict[str, Any]] = {}

    for rec in records:
        obs_dt = _ensure_utc(rec["observed_at"])
        location_id = int(rec["location_id"])
        station_id = int(rec["station_id"]) if rec.get("station_id") is not None else None
        sensor_id = str(rec["sensor_id"]).strip()[:100] if rec.get("sensor_id") not in (None, "") else None
        provider = str(rec["provider"]).strip()[:40]
        category = str(rec["observation_category"]).strip()[:32]
        pollutant = str(rec["pollutant"]).strip()[:24]

        obs_key = compute_aq_observation_key(
            provider=provider,
            observation_category=category,
            location_id=location_id,
            station_id=station_id,
            sensor_id=sensor_id,
            pollutant=pollutant,
            observed_at_utc=obs_dt,
        )
        deduped[obs_key] = {
            "observation_key": obs_key,
            "location_id": location_id,
            "station_id": station_id,
            "sensor_id": sensor_id,
            "pollutant": pollutant,
            "value": float(rec["value"]) if rec.get("value") is not None else None,
            "unit": str(rec.get("unit") or "")[:24],
            "observed_at": obs_dt,
            "provider": provider,
            "observation_category": category,
            "measurement_type": str(rec["measurement_type"])[:48],
            "data_quality_status": str(rec.get("data_quality_status") or "valid")[:32],
            "source_attribution": (str(rec["source_attribution"])[:200] if rec.get("source_attribution") else None),
            "source_license": (str(rec["source_license"])[:200] if rec.get("source_license") else None),
            "ingested_at": now_utc,
        }

    values = list(deduped.values())
    for i in range(0, len(values), batch_size):
        chunk = values[i : i + batch_size]
        stmt = _build_upsert(
            db,
            AirQualityObservation,
            chunk,
            index_elements=["observation_key"],
            update_cols=[
                "value",
                "unit",
                "data_quality_status",
                "source_attribution",
                "source_license",
                "ingested_at",
            ],
        )
        await db.execute(stmt)

    await db.commit()
    return len(values)


async def upsert_weather_observations(
    db: AsyncSession,
    records: list[dict[str, Any]],
    batch_size: int = 200,
) -> int:
    """Bulk idempotent upsert into `weather_observations` keyed by `observation_key`."""
    if not records:
        return 0

    now_utc = datetime.now(timezone.utc)
    deduped: dict[str, dict[str, Any]] = {}

    for rec in records:
        obs_dt = _ensure_utc(rec["observed_at"])
        location_id = int(rec["location_id"])
        station_id = int(rec["station_id"]) if rec.get("station_id") is not None else None
        source = str(rec.get("source") or "open_meteo_weather")[:64]

        obs_key = compute_weather_observation_key(
            source=source,
            location_id=location_id,
            station_id=station_id,
            observed_at_utc=obs_dt,
        )
        deduped[obs_key] = {
            "observation_key": obs_key,
            "location_id": location_id,
            "station_id": station_id,
            "observed_at": obs_dt,
            "temperature_2m": rec.get("temperature_2m"),
            "relative_humidity_2m": rec.get("relative_humidity_2m"),
            "wind_speed_10m": rec.get("wind_speed_10m"),
            "wind_direction_10m": rec.get("wind_direction_10m"),
            "surface_pressure": rec.get("surface_pressure"),
            "precipitation": rec.get("precipitation"),
            "wind_speed_unit": str(rec.get("wind_speed_unit") or "km/h")[:16],
            "source": source,
            "source_type": str(rec.get("source_type") or "gridded_reanalysis")[:48],
            "weather_latitude": rec.get("weather_latitude"),
            "weather_longitude": rec.get("weather_longitude"),
            "distance_km": rec.get("distance_km"),
            "ingested_at": now_utc,
        }

    values = list(deduped.values())
    for i in range(0, len(values), batch_size):
        chunk = values[i : i + batch_size]
        stmt = _build_upsert(
            db,
            WeatherObservation,
            chunk,
            index_elements=["observation_key"],
            update_cols=[
                "temperature_2m",
                "relative_humidity_2m",
                "wind_speed_10m",
                "wind_direction_10m",
                "surface_pressure",
                "precipitation",
                "wind_speed_unit",
                "ingested_at",
            ],
        )
        await db.execute(stmt)

    await db.commit()
    return len(values)


async def upsert_forecast_observations(
    db: AsyncSession,
    records: list[dict[str, Any]],
    batch_size: int = 200,
) -> int:
    """Bulk idempotent upsert into `forecast_observations` keyed by `forecast_key`."""
    if not records:
        return 0

    now_utc = datetime.now(timezone.utc)
    deduped: dict[str, dict[str, Any]] = {}

    for rec in records:
        issued_dt = _ensure_utc(rec["issued_at"])
        target_dt = _ensure_utc(rec["forecast_for"])
        location_id = int(rec["location_id"])
        provider = str(rec.get("provider") or "open_meteo_forecast")[:64]
        model_name = rec.get("model_name")

        fkey = compute_forecast_key(
            provider=provider,
            model_name=model_name,
            location_id=location_id,
            issued_at_utc=issued_dt,
            forecast_for_utc=target_dt,
        )
        deduped[fkey] = {
            "forecast_key": fkey,
            "location_id": location_id,
            "issued_at": issued_dt,
            "forecast_for": target_dt,
            "horizon_hours": rec.get("horizon_hours"),
            "pm25": rec.get("pm25"),
            "pm10": rec.get("pm10"),
            "no2": rec.get("no2"),
            "o3": rec.get("o3"),
            "co_mg": rec.get("co_mg"),
            "so2": rec.get("so2"),
            "naqi_predicted": rec.get("naqi_predicted"),
            "provider": provider,
            "model_name": model_name,
            "ingested_at": now_utc,
        }

    values = list(deduped.values())
    for i in range(0, len(values), batch_size):
        chunk = values[i : i + batch_size]
        stmt = _build_upsert(
            db,
            ForecastObservation,
            chunk,
            index_elements=["forecast_key"],
            update_cols=[
                "pm25",
                "pm10",
                "no2",
                "o3",
                "co_mg",
                "so2",
                "naqi_predicted",
                "ingested_at",
            ],
        )
        await db.execute(stmt)

    await db.commit()
    return len(values)


async def create_or_update_ingestion_metadata(
    db: AsyncSession,
    *,
    job_id: str,
    provider: str,
    dataset_kind: str,
    location_id: int,
    station_id: Optional[int],
    requested_start_at: datetime,
    requested_end_at: datetime,
    fetch_status: str,
    downloaded_start_at: Optional[datetime] = None,
    downloaded_end_at: Optional[datetime] = None,
    missing_date_ranges: Optional[list[dict[str, str]]] = None,
    checkpoint_state: Optional[dict[str, Any]] = None,
    records_upserted: int = 0,
    error_message: Optional[str] = None,
    last_successful_ingestion_at: Optional[datetime] = None,
) -> IngestionMetadata:
    res = await db.execute(
        select(IngestionMetadata).where(
            IngestionMetadata.job_id == job_id,
            IngestionMetadata.provider == provider,
            IngestionMetadata.dataset_kind == dataset_kind,
            IngestionMetadata.location_id == location_id,
            IngestionMetadata.station_id == station_id
            if station_id is not None
            else IngestionMetadata.station_id.is_(None),
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = IngestionMetadata(
            job_id=job_id,
            provider=provider,
            dataset_kind=dataset_kind,
            location_id=location_id,
            station_id=station_id,
            requested_start_at=_ensure_utc(requested_start_at),
            requested_end_at=_ensure_utc(requested_end_at),
            downloaded_start_at=(
                _ensure_utc(downloaded_start_at) if downloaded_start_at else None
            ),
            downloaded_end_at=(
                _ensure_utc(downloaded_end_at) if downloaded_end_at else None
            ),
            missing_date_ranges=list(missing_date_ranges or []),
            checkpoint_state=dict(checkpoint_state or {}),
            records_upserted=int(records_upserted),
            fetch_status=fetch_status,
            error_message=error_message,
            last_successful_ingestion_at=(
                _ensure_utc(last_successful_ingestion_at)
                if last_successful_ingestion_at
                else None
            ),
        )
        db.add(row)
    else:
        if downloaded_start_at is not None:
            dt_s = _ensure_utc(downloaded_start_at)
            row.downloaded_start_at = (
                min(_ensure_utc(row.downloaded_start_at), dt_s)
                if row.downloaded_start_at
                else dt_s
            )
        if downloaded_end_at is not None:
            dt_e = _ensure_utc(downloaded_end_at)
            row.downloaded_end_at = (
                max(_ensure_utc(row.downloaded_end_at), dt_e)
                if row.downloaded_end_at
                else dt_e
            )
        if missing_date_ranges is not None:
            row.missing_date_ranges = list(missing_date_ranges)
        if checkpoint_state is not None:
            row.checkpoint_state = dict(checkpoint_state)
        row.records_upserted = int(records_upserted)
        row.fetch_status = fetch_status
        row.error_message = error_message
        if last_successful_ingestion_at is not None:
            row.last_successful_ingestion_at = _ensure_utc(
                last_successful_ingestion_at
            )
        row.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(row)
    return row


async def get_ingestion_job_records(
    db: AsyncSession,
    job_id: str,
) -> list[IngestionMetadata]:
    res = await db.execute(
        select(IngestionMetadata)
        .where(IngestionMetadata.job_id == job_id)
        .order_by(IngestionMetadata.id.asc())
    )
    return list(res.scalars().all())


async def find_nearby_location(
    db: AsyncSession,
    *,
    latitude: float,
    longitude: float,
    max_distance_km: float = 5.0,
) -> Optional[Location]:
    """Return the nearest standardized Location record within `max_distance_km`, if any."""
    from app.processing.validation import haversine_km

    lat_delta = max_distance_km / 111.0
    lon_delta = max_distance_km / 80.0
    res = await db.execute(
        select(Location).where(
            Location.latitude >= latitude - lat_delta,
            Location.latitude <= latitude + lat_delta,
            Location.longitude >= longitude - lon_delta,
            Location.longitude <= longitude + lon_delta,
        )
    )
    candidates = list(res.scalars().all())
    best: Optional[Location] = None
    best_dist = float("inf")
    for cand in candidates:
        dist = haversine_km(latitude, longitude, cand.latitude, cand.longitude)
        if dist <= max_distance_km and dist < best_dist:
            best_dist = dist
            best = cand
    return best


async def query_air_quality_observations(
    db: AsyncSession,
    *,
    location_id: int,
    start_dt_utc: datetime,
    end_dt_utc: datetime,
    observation_category: str,
    pollutants: Optional[list[str]] = None,
    provider: Optional[str] = None,
    valid_only: bool = False,
) -> list[AirQualityObservation]:
    stmt = select(AirQualityObservation).where(
        AirQualityObservation.location_id == location_id,
        AirQualityObservation.observation_category == observation_category,
        AirQualityObservation.observed_at >= _ensure_utc(start_dt_utc),
        AirQualityObservation.observed_at <= _ensure_utc(end_dt_utc),
    )
    if pollutants:
        stmt = stmt.where(AirQualityObservation.pollutant.in_(pollutants))
    if provider:
        stmt = stmt.where(AirQualityObservation.provider == provider)
    if valid_only:
        stmt = stmt.where(
            AirQualityObservation.data_quality_status == "valid",
            AirQualityObservation.value.is_not(None),
        )
    stmt = stmt.order_by(AirQualityObservation.observed_at.asc())
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def query_latest_air_quality_observation(
    db: AsyncSession,
    *,
    location_id: int,
    observation_category: str,
    pollutants: Optional[list[str]] = None,
    provider: Optional[str] = None,
) -> Optional[AirQualityObservation]:
    stmt = select(AirQualityObservation).where(
        AirQualityObservation.location_id == location_id,
        AirQualityObservation.observation_category == observation_category,
        AirQualityObservation.data_quality_status == "valid",
        AirQualityObservation.value.is_not(None),
    )
    if pollutants:
        stmt = stmt.where(AirQualityObservation.pollutant.in_(pollutants))
    if provider:
        stmt = stmt.where(AirQualityObservation.provider == provider)
    stmt = stmt.order_by(AirQualityObservation.observed_at.desc()).limit(1)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


async def query_stations_by_ids(
    db: AsyncSession,
    station_ids: list[int],
) -> dict[int, MonitoringStationRecord]:
    if not station_ids:
        return {}
    res = await db.execute(
        select(MonitoringStationRecord).where(MonitoringStationRecord.id.in_(station_ids))
    )
    return {row.id: row for row in res.scalars().all()}


async def query_forecast_observations(
    db: AsyncSession,
    *,
    location_id: int,
    start_dt_utc: datetime,
    end_dt_utc: datetime,
    provider: Optional[str] = None,
) -> list[ForecastObservation]:
    stmt = select(ForecastObservation).where(
        ForecastObservation.location_id == location_id,
        ForecastObservation.forecast_for >= _ensure_utc(start_dt_utc),
        ForecastObservation.forecast_for <= _ensure_utc(end_dt_utc),
    )
    if provider:
        stmt = stmt.where(ForecastObservation.provider == provider)
    stmt = stmt.order_by(
        ForecastObservation.issued_at.desc(),
        ForecastObservation.forecast_for.asc(),
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def query_ingestion_metadata_for_location(
    db: AsyncSession,
    *,
    location_id: int,
    dataset_kind: Optional[str] = None,
    provider: Optional[str] = None,
    limit: int = 50,
) -> list[IngestionMetadata]:
    stmt = select(IngestionMetadata).where(IngestionMetadata.location_id == location_id)
    if dataset_kind:
        stmt = stmt.where(IngestionMetadata.dataset_kind == dataset_kind)
    if provider:
        stmt = stmt.where(IngestionMetadata.provider == provider)
    stmt = stmt.order_by(IngestionMetadata.updated_at.desc()).limit(max(1, limit))
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def find_active_ingestion_jobs(
    db: AsyncSession,
    *,
    location_id: int,
    start_dt_utc: datetime,
    end_dt_utc: datetime,
    providers: Optional[list[str]] = None,
) -> list[IngestionMetadata]:
    """Find queued or running ingestion jobs overlapping the requested window."""
    stmt = select(IngestionMetadata).where(
        IngestionMetadata.location_id == location_id,
        IngestionMetadata.fetch_status.in_(["queued", "running"]),
        IngestionMetadata.requested_start_at <= _ensure_utc(end_dt_utc),
        IngestionMetadata.requested_end_at >= _ensure_utc(start_dt_utc),
    )
    if providers:
        stmt = stmt.where(IngestionMetadata.provider.in_(providers))
    stmt = stmt.order_by(IngestionMetadata.created_at.desc())
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def query_weather_observations(
    db: AsyncSession,
    *,
    location_id: int,
    start_dt_utc: datetime,
    end_dt_utc: datetime,
    station_id: Optional[int] = None,
) -> list[WeatherObservation]:
    stmt = select(WeatherObservation).where(
        WeatherObservation.location_id == location_id,
        WeatherObservation.observed_at >= _ensure_utc(start_dt_utc),
        WeatherObservation.observed_at <= _ensure_utc(end_dt_utc),
    )
    if station_id is not None:
        stmt = stmt.where(WeatherObservation.station_id == station_id)
    stmt = stmt.order_by(WeatherObservation.observed_at.asc())
    res = await db.execute(stmt)
    return list(res.scalars().all())
