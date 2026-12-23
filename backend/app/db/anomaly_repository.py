from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.ml.data.schemas import EVALUATION_COLUMNS
from app.models.air_quality import AnomalyDetectionRecord
from app.processing.validation import normalize_timestamp

logger = get_logger(__name__)

ALLOWED_VERIFICATION_STATUSES = {"pending", "verified", "rejected"}
ALLOWED_VERIFICATION_LABELS = {
    "verified_pollution_event",
    "verified_sensor_malfunction",
    "normal",
    "unknown",
}


def compute_dedup_key(
    station_id: str,
    timestamp_iso: str,
    anomaly_category: str,
) -> str:
    raw = f"{station_id.strip().lower()}|{timestamp_iso.strip()}|{anomaly_category.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse_dt(ts_value: Any) -> datetime:
    if isinstance(ts_value, datetime):
        return ts_value if ts_value.tzinfo else ts_value.replace(tzinfo=timezone.utc)
    norm = normalize_timestamp(ts_value)
    if norm is not None:
        return datetime.fromisoformat(norm)
    return datetime.now(timezone.utc)


async def save_anomaly_detections(
    db: AsyncSession,
    entries: list[dict[str, Any]],
) -> list[AnomalyDetectionRecord]:
    """
    Persist flagged anomaly records to PostgreSQL (or compatible SQLAlchemy AsyncSession),
    deduplicating by `dedup_key` so repeated scans do not create duplicate rows.
    """
    if not entries:
        return []

    prepared: list[tuple[str, dict[str, Any], datetime]] = []
    seen_keys: set[str] = set()

    for entry in entries:
        station_id = str(entry.get("station_id") or "unspecified").strip()
        dt = _parse_dt(entry.get("timestamp"))
        ts_iso = dt.isoformat()
        category = str(entry.get("anomaly_category") or "unverified_unusual_observation")
        dkey = compute_dedup_key(station_id, ts_iso, category)
        if dkey in seen_keys:
            continue
        seen_keys.add(dkey)
        prepared.append((dkey, entry, dt))

    existing_result = await db.execute(
        select(AnomalyDetectionRecord.dedup_key).where(
            AnomalyDetectionRecord.dedup_key.in_(list(seen_keys))
        )
    )
    existing_keys = set(existing_result.scalars().all())

    to_insert: list[AnomalyDetectionRecord] = []
    for dkey, entry, dt in prepared:
        if dkey in existing_keys:
            continue
        loc = entry.get("location") or {}
        pol = entry.get("observed_pollutants") or {}
        weather = entry.get("weather_conditions") or {}

        record = AnomalyDetectionRecord(
            dedup_key=dkey,
            timestamp=dt,
            location=loc.get("city") or entry.get("location_name"),
            city=loc.get("city"),
            state=loc.get("state"),
            station_id=str(entry.get("station_id") or "unspecified"),
            latitude=loc.get("latitude"),
            longitude=loc.get("longitude"),
            pm25=pol.get("pm25"),
            pm10=pol.get("pm10"),
            no2=pol.get("no2"),
            o3=pol.get("o3"),
            co_mg=pol.get("co_mg"),
            so2=pol.get("so2"),
            temperature_2m=weather.get("temperature_2m"),
            relative_humidity_2m=weather.get("relative_humidity_2m"),
            wind_speed_10m=weather.get("wind_speed_10m"),
            wind_direction_10m=weather.get("wind_direction_10m"),
            surface_pressure=weather.get("surface_pressure"),
            precipitation=weather.get("precipitation"),
            anomaly_score=float(entry["anomaly_score"]),
            score_threshold_used=float(entry.get("score_threshold_used", 0.0)),
            risk_level=str(entry.get("risk_level") or "Anomaly"),
            anomaly_category=str(entry.get("anomaly_category") or "unverified_unusual_observation"),
            detection_status=str(entry.get("detection_status") or "Unverified unusual observation"),
            drivers=list(entry.get("drivers") or []),
            model_version=entry.get("model_version"),
            is_confirmed_incident=False,
            verification_status="pending",
        )
        to_insert.append(record)

    if not to_insert:
        return []

    db.add_all(to_insert)
    try:
        await db.commit()
        for rec in to_insert:
            await db.refresh(rec)
        logger.info("Persisted %d anomaly record(s) to PostgreSQL.", len(to_insert))
        return to_insert
    except IntegrityError:
        await db.rollback()
        logger.warning("Duplicate anomaly dedup_key encountered during concurrent insert.")
        return []


async def list_anomaly_detections(
    db: AsyncSession,
    *,
    verification_status: Optional[str] = None,
    city: Optional[str] = None,
    station_id: Optional[str] = None,
    anomaly_category: Optional[str] = None,
    limit: int = 50,
) -> list[AnomalyDetectionRecord]:
    stmt = select(AnomalyDetectionRecord)
    if verification_status:
        stmt = stmt.where(
            AnomalyDetectionRecord.verification_status == verification_status
        )
    if city:
        stmt = stmt.where(AnomalyDetectionRecord.city.ilike(city.strip()))
    if station_id:
        stmt = stmt.where(AnomalyDetectionRecord.station_id == station_id.strip())
    if anomaly_category:
        stmt = stmt.where(
            AnomalyDetectionRecord.anomaly_category == anomaly_category.strip()
        )
    stmt = stmt.order_by(AnomalyDetectionRecord.timestamp.desc()).limit(max(1, limit))
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_anomaly_detection_by_id(
    db: AsyncSession,
    anomaly_id: int,
) -> Optional[AnomalyDetectionRecord]:
    result = await db.execute(
        select(AnomalyDetectionRecord).where(AnomalyDetectionRecord.id == anomaly_id)
    )
    return result.scalar_one_or_none()


async def verify_anomaly_detection(
    db: AsyncSession,
    anomaly_id: int,
    *,
    verification_status: str,
    verification_label: str,
    verification_evidence: Optional[str] = None,
    verification_notes: Optional[str] = None,
    verified_by: Optional[str] = None,
) -> Optional[AnomalyDetectionRecord]:
    """
    Apply manual human verification to a flagged anomaly record.
    Never called automatically by ML inference.
    """
    status_norm = verification_status.strip().lower()
    label_norm = verification_label.strip().lower()

    if status_norm not in ALLOWED_VERIFICATION_STATUSES:
        raise ValueError(
            f"verification_status must be one of {sorted(ALLOWED_VERIFICATION_STATUSES)}"
        )
    if label_norm not in ALLOWED_VERIFICATION_LABELS:
        raise ValueError(
            f"verification_label must be one of {sorted(ALLOWED_VERIFICATION_LABELS)}"
        )

    evidence_clean = (verification_evidence or "").strip()
    if status_norm in {"verified", "rejected"} and not evidence_clean:
        raise ValueError(
            "verification_evidence is required when setting status to 'verified' or 'rejected'."
        )

    if status_norm == "verified" and label_norm not in {
        "verified_pollution_event",
        "verified_sensor_malfunction",
    }:
        raise ValueError(
            "When status is 'verified', verification_label must be "
            "'verified_pollution_event' or 'verified_sensor_malfunction'."
        )
    if status_norm == "rejected" and label_norm != "normal":
        raise ValueError(
            "When status is 'rejected' (false positive), verification_label must be 'normal'."
        )

    record = await get_anomaly_detection_by_id(db, anomaly_id)
    if record is None:
        return None

    record.verification_status = status_norm
    record.verification_label = label_norm
    record.verification_evidence = evidence_clean or None
    record.verification_notes = (verification_notes or "").strip() or None
    record.verified_by = (verified_by or "").strip() or None

    if status_norm in {"verified", "rejected"}:
        record.verified_at = datetime.now(timezone.utc)
        record.is_confirmed_incident = (
            status_norm == "verified" and label_norm == "verified_pollution_event"
        )
    else:
        record.verified_at = None
        record.is_confirmed_incident = False

    await db.commit()
    await db.refresh(record)
    return record


async def export_verified_to_evaluation_csv(
    db: AsyncSession,
    city_slug: str,
    city_name: Optional[str] = None,
    output_path: Optional[Path] = None,
) -> dict[str, Any]:
    """
    Export ONLY human-verified ('verified' or 'rejected') records from PostgreSQL
    into data/evaluation/<city_slug>/verified_anomalies.csv.
    Never exports 'pending' records or generates synthetic labels.
    """
    stmt = (
        select(AnomalyDetectionRecord)
        .where(AnomalyDetectionRecord.verification_status.in_(["verified", "rejected"]))
        .order_by(AnomalyDetectionRecord.timestamp.asc())
    )
    if city_name:
        stmt = stmt.where(AnomalyDetectionRecord.city.ilike(city_name.strip()))

    result = await db.execute(stmt)
    rows = list(result.scalars().all())

    target = output_path or (
        settings.evaluation_data_dir / city_slug / "verified_anomalies.csv"
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    with target.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EVALUATION_COLUMNS)
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {
                    "timestamp": r.timestamp.isoformat(),
                    "timezone": "Asia/Kolkata",
                    "station_id": r.station_id,
                    "station_name": r.station_id,
                    "city": r.city or "",
                    "state": r.state or "",
                    "latitude": "" if r.latitude is None else r.latitude,
                    "longitude": "" if r.longitude is None else r.longitude,
                    "PM2.5": "" if r.pm25 is None else r.pm25,
                    "PM2.5_unit": "µg/m³",
                    "PM10": "" if r.pm10 is None else r.pm10,
                    "PM10_unit": "µg/m³",
                    "NO2": "" if r.no2 is None else r.no2,
                    "NO2_unit": "µg/m³",
                    "SO2": "" if r.so2 is None else r.so2,
                    "SO2_unit": "µg/m³",
                    "CO": "" if r.co_mg is None else r.co_mg,
                    "CO_unit": "mg/m³",
                    "O3": "" if r.o3 is None else r.o3,
                    "O3_unit": "µg/m³",
                    "temperature_2m": "" if r.temperature_2m is None else r.temperature_2m,
                    "temperature_2m_unit": "°C",
                    "relative_humidity_2m": "" if r.relative_humidity_2m is None else r.relative_humidity_2m,
                    "relative_humidity_2m_unit": "%",
                    "wind_speed_10m": "" if r.wind_speed_10m is None else r.wind_speed_10m,
                    "wind_speed_10m_unit": "km/h",
                    "wind_direction_10m": "" if r.wind_direction_10m is None else r.wind_direction_10m,
                    "wind_direction_10m_unit": "°",
                    "surface_pressure": "" if r.surface_pressure is None else r.surface_pressure,
                    "surface_pressure_unit": "hPa",
                    "precipitation": "" if r.precipitation is None else r.precipitation,
                    "precipitation_unit": "mm",
                    "source": "airza_postgres_verified",
                    "source_type": "human_verified_log",
                    "collected_at": r.detected_at.isoformat() if r.detected_at else "",
                    "label": r.verification_label or "unknown",
                    "verification_evidence": r.verification_evidence or "",
                    "verified_by": r.verified_by or "",
                    "verified_at": r.verified_at.isoformat() if r.verified_at else "",
                }
            )

    return {
        "exported_count": len(rows),
        "output_path": str(target),
    }


def record_to_dict(row: AnomalyDetectionRecord) -> dict[str, Any]:
    weather_vals = {
        "temperature_2m": row.temperature_2m,
        "relative_humidity_2m": row.relative_humidity_2m,
        "wind_speed_10m": row.wind_speed_10m,
        "wind_direction_10m": row.wind_direction_10m,
        "surface_pressure": row.surface_pressure,
        "precipitation": row.precipitation,
    }
    return {
        "id": row.id,
        "timestamp": row.timestamp.isoformat() if row.timestamp else None,
        "location": {
            "location": row.location,
            "city": row.city,
            "state": row.state,
            "latitude": row.latitude,
            "longitude": row.longitude,
        },
        "station_id": row.station_id,
        "observed_pollutants": {
            "pm25": row.pm25,
            "pm10": row.pm10,
            "no2": row.no2,
            "o3": row.o3,
            "co_mg": row.co_mg,
            "so2": row.so2,
        },
        "weather_conditions": None if all(v is None for v in weather_vals.values()) else weather_vals,
        "anomaly_score": row.anomaly_score,
        "score_threshold_used": row.score_threshold_used,
        "risk_level": row.risk_level,
        "anomaly_category": row.anomaly_category,
        "detection_status": row.detection_status,
        "drivers": row.drivers,
        "is_confirmed_incident": row.is_confirmed_incident,
        "verification_status": row.verification_status,
        "verification_label": row.verification_label,
        "verification_notes": row.verification_notes,
        "verification_evidence": row.verification_evidence,
        "verified_by": row.verified_by,
        "verified_at": row.verified_at.isoformat() if row.verified_at else None,
        "detected_at": row.detected_at.isoformat() if row.detected_at else None,
    }
