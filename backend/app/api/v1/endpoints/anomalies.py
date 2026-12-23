from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.db.anomaly_repository import (
    export_verified_to_evaluation_csv,
    list_anomaly_detections,
    record_to_dict,
    verify_anomaly_detection,
)
from app.db.session import get_db
from app.ingestion.weather_client import fetch_live_weather_for_location
from app.ml.inference.anomaly_service import anomaly_detection_service
from app.ml.model_registry import (
    ANOMALY_ARTIFACT_PATH,
    ModelArtifactUnavailableError,
    evaluate_model_applicability,
    load_anomaly_bundle,
)
from app.processing.cleaning import align_weather_to_pollution_records
from app.processing.validation import normalize_timestamp
from app.schemas.air_quality import (
    AnomalyVerificationRequest,
    AnomalyVerificationResponse,
)
from app.services.air_quality_service import get_air_quality
from app.services.location_ml_service import (
    run_location_historical_anomaly_detection,
    run_physical_consistency_checks,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/anomalies",
    tags=["Anomaly Detection (Isolation Forest)"],
)


class AirReadingInput(BaseModel):
    time: Optional[str] = None
    timestamp: Optional[str] = None
    station_id: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    pm25: Optional[float] = Field(None, ge=0)
    pm10: Optional[float] = Field(None, ge=0)
    no2: Optional[float] = Field(None, ge=0)
    o3: Optional[float] = Field(None, ge=0)
    co_mg: Optional[float] = Field(None, ge=0)
    so2: Optional[float] = Field(None, ge=0)
    aqi: Optional[int] = Field(None, ge=0)
    temperature_2m: Optional[float] = Field(None, ge=-30, le=60)
    relative_humidity_2m: Optional[float] = Field(None, ge=0, le=100)
    wind_speed_10m: Optional[float] = Field(None, ge=0, le=250)
    wind_direction_10m: Optional[float] = Field(None, ge=0, le=360)
    surface_pressure: Optional[float] = Field(None, ge=800, le=1100)
    precipitation: Optional[float] = Field(None, ge=0, le=500)


class AnomalyDetectRequest(BaseModel):
    current: Optional[AirReadingInput] = None
    hourly: list[AirReadingInput] = Field(default_factory=list)
    past_hours: list[AirReadingInput] = Field(default_factory=list)
    persist: bool = True
    # Optional location-aware PostgreSQL historical detection parameters
    use_historical_db: bool = False
    location_id: Optional[int] = Field(default=None, ge=1)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    city: Optional[str] = Field(default=None, max_length=120)
    station_id: Optional[int] = Field(default=None, ge=1)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    data_type: str = "ground_station"


@router.post("/detect")
async def detect_air_anomalies(
    payload: AnomalyDetectRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Run the AIRZA Isolation Forest anomaly detector on provided readings OR
    stored PostgreSQL location/station historical observations, reporting
    location model applicability alongside ML scores and physical checks.
    """
    try:
        if payload.use_historical_db and payload.current is None and not payload.hourly:
            if not payload.start_date or not payload.end_date:
                raise ValueError(
                    "start_date and end_date (YYYY-MM-DD) are required when use_historical_db=true."
                )
            hist_res = await run_location_historical_anomaly_detection(
                db,
                location_id=payload.location_id,
                latitude=payload.latitude,
                longitude=payload.longitude,
                city=payload.city,
                station_id=payload.station_id,
                start_date=payload.start_date,
                end_date=payload.end_date,
                data_type=payload.data_type,
                persist=payload.persist,
            )
            return {"success": True, "data": hist_res}

        current_dict: Optional[dict[str, Any]] = (
            payload.current.model_dump() if payload.current else None
        )
        hourly_list = [h.model_dump() for h in payload.hourly]
        past_list = [p.model_dump() for p in payload.past_hours]
        result = anomaly_detection_service.detect_anomalies(
            hourly_readings=hourly_list,
            current_reading=current_dict,
            historical_readings=past_list,
            persist_detections=payload.persist,
        )
        pending_to_store = result.pop("pending_storage_records", [])
        if payload.persist and pending_to_store:
            try:
                saved_ids = await anomaly_detection_service.persist_to_db(
                    db, pending_to_store
                )
                result["stored_record_ids"] = saved_ids
            except Exception as db_exc:
                logger.warning("DB persistence skipped in /anomalies/detect: %s", db_exc)

        # Attach applicability & physical consistency separation without failing on inline metadata omissions
        sample_rec = current_dict or (hourly_list[0] if hourly_list else {})
        phys_flags = run_physical_consistency_checks(
            hourly_list if hourly_list else ([current_dict] if current_dict else [])
        )
        result["physical_consistency_checks"] = {
            "flags_count": len(phys_flags),
            "flags": phys_flags[:20],
        }
        try:
            bundle = load_anomaly_bundle(ANOMALY_ARTIFACT_PATH)
            result["model_applicability"] = evaluate_model_applicability(
                bundle,
                city=payload.city or sample_rec.get("city"),
                latitude=payload.latitude or sample_rec.get("latitude"),
                longitude=payload.longitude or sample_rec.get("longitude"),
            )
        except ModelArtifactUnavailableError:
            pass
        return {"success": True, "data": result}
    except ModelArtifactUnavailableError as exc:
        logger.error("Model unavailable in /anomalies/detect: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Anomaly detection model is temporarily unavailable. Please try again later.",
        )
    except ValueError as exc:
        logger.warning("Validation error in /anomalies/detect: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Unexpected error in /anomalies/detect: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to run anomaly detection.",
        )


@router.get("/live")
async def detect_live_anomalies(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    hours: int = Query(24, ge=6, le=48),
    city: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch live current, trailing 48h past history, and hourly forecast air quality
    plus matching weather observations from Open-Meteo, align causally by timestamp
    and geography, score with Isolation Forest, and persist flagged detections.
    """
    try:
        current = await get_air_quality(latitude=latitude, longitude=longitude)
        weather_bundle = await fetch_live_weather_for_location(
            latitude=latitude,
            longitude=longitude,
            past_days=2,
            forecast_days=2,
        )

        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            aq_resp = await client.get(
                settings.openmeteo_air_quality_url,
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "hourly": "pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide",
                    "past_days": 2,
                    "forecast_hours": hours,
                    "timezone": "Asia/Kolkata",
                },
            )
            aq_resp.raise_for_status()
            aq_data = aq_resp.json()

        hourly = aq_data.get("hourly") or {}
        times = hourly.get("time") or []
        pm25_list = hourly.get("pm2_5") or []
        pm10_list = hourly.get("pm10") or []
        no2_list = hourly.get("nitrogen_dioxide") or []
        o3_list = hourly.get("ozone") or []
        co_list = hourly.get("carbon_monoxide") or []
        so2_list = hourly.get("sulphur_dioxide") or []

        def _at(vals: list, idx: int):
            return vals[idx] if idx < len(vals) else None

        now_epoch = datetime.now(timezone.utc).timestamp()
        past_records: list[dict[str, Any]] = []
        forecast_records: list[dict[str, Any]] = []
        station_id = f"live_{latitude:.4f}_{longitude:.4f}"

        for idx, raw_ts in enumerate(times):
            norm_ts = normalize_timestamp(raw_ts, tz_name="Asia/Kolkata")
            if norm_ts is None:
                continue
            co_ug = _at(co_list, idx)
            rec = {
                "timestamp": norm_ts,
                "time": raw_ts,
                "station_id": station_id,
                "city": city,
                "latitude": latitude,
                "longitude": longitude,
                "pm25": _at(pm25_list, idx),
                "pm10": _at(pm10_list, idx),
                "no2": _at(no2_list, idx),
                "o3": _at(o3_list, idx),
                "co_mg": (co_ug / 1000.0) if co_ug is not None else None,
                "so2": _at(so2_list, idx),
            }
            ep = datetime.fromisoformat(norm_ts).astimezone(timezone.utc).timestamp()
            if ep <= now_epoch:
                past_records.append(rec)
            else:
                forecast_records.append(rec)

        forecast_records = forecast_records[:hours]
        weather_sets = [weather_bundle["observation_set"]]

        past_aligned, _ = align_weather_to_pollution_records(
            past_records,
            weather_sets=weather_sets,
            tz_name="Asia/Kolkata",
            max_distance_km=settings.max_weather_station_distance_km,
            max_lag_minutes=settings.max_weather_time_lag_minutes,
        )
        forecast_aligned, _ = align_weather_to_pollution_records(
            forecast_records,
            weather_sets=weather_sets,
            tz_name="Asia/Kolkata",
            max_distance_km=settings.max_weather_station_distance_km,
            max_lag_minutes=settings.max_weather_time_lag_minutes,
        )

        cur_norm_ts = normalize_timestamp(current.get("time"), tz_name="Asia/Kolkata")
        current_record = {
            "timestamp": cur_norm_ts,
            "time": current.get("time"),
            "station_id": station_id,
            "city": city,
            "latitude": latitude,
            "longitude": longitude,
            "pm25": current.get("pm25"),
            "pm10": current.get("pm10"),
            "no2": current.get("nitrogen_dioxide"),
            "o3": current.get("ozone"),
            "co_mg": current.get("carbon_monoxide_mg"),
            "so2": current.get("sulphur_dioxide"),
            "aqi": current["naqi"]["aqi"],
            **{
                k: v
                for k, v in (weather_bundle.get("current") or {}).items()
                if k != "weather_timestamp"
            },
        }

        result = anomaly_detection_service.detect_anomalies(
            hourly_readings=forecast_aligned,
            current_reading=current_record,
            historical_readings=past_aligned,
            persist_detections=True,
        )
        pending_to_store = result.pop("pending_storage_records", [])
        if pending_to_store:
            try:
                await anomaly_detection_service.persist_to_db(db, pending_to_store)
            except Exception as db_exc:
                logger.warning("DB persistence skipped in /anomalies/live: %s", db_exc)
        return {"success": True, "data": result}
    except ModelArtifactUnavailableError as exc:
        logger.error("Model unavailable in /anomalies/live: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Anomaly detection model is temporarily unavailable. Please try again later.",
        )
    except ValueError as exc:
        logger.warning("Validation error in /anomalies/live: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Live anomaly scan failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to run live anomaly scan.",
        )


@router.get("/history")
async def get_detected_anomaly_history(
    verification_status: Optional[str] = Query(
        None, pattern="^(pending|verified|rejected)$"
    ),
    city: Optional[str] = Query(None),
    station_id: Optional[str] = Query(None),
    anomaly_category: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Query detected anomaly records stored in PostgreSQL with verification status filters."""
    try:
        rows = await list_anomaly_detections(
            db,
            verification_status=verification_status,
            city=city,
            station_id=station_id,
            anomaly_category=anomaly_category,
            limit=limit,
        )
        records = [record_to_dict(r) for r in rows]
        return {
            "success": True,
            "source": "postgresql",
            "count": len(records),
            "data": records,
        }
    except Exception as exc:
        logger.exception("Failed querying anomaly history: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Anomaly database is temporarily unavailable.",
        )


@router.patch(
    "/{anomaly_id}/verify",
    response_model=AnomalyVerificationResponse,
    summary="Manually verify or reject a flagged anomaly",
)
async def verify_flagged_anomaly(
    anomaly_id: int,
    payload: AnomalyVerificationRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Human verification workflow for flagged anomalies:
      - `verified`: requires `verified_pollution_event` or `verified_sensor_malfunction` + evidence
      - `rejected`: requires `normal` + evidence (false positive)
      - `pending`: resets verification state
    """
    try:
        updated = await verify_anomaly_detection(
            db,
            anomaly_id,
            verification_status=payload.verification_status,
            verification_label=payload.verification_label,
            verification_evidence=payload.verification_evidence,
            verification_notes=payload.verification_notes,
            verified_by=payload.verified_by,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Anomaly record {anomaly_id} not found.",
            )
        return AnomalyVerificationResponse(
            success=True,
            anomaly=record_to_dict(updated),
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Verification update failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update anomaly verification status.",
        )


@router.post("/export-verified")
async def export_verified_anomalies(
    city_slug: str = Query("ahmedabad"),
    city_name: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Export ONLY human-verified ('verified' or 'rejected') records from PostgreSQL
    to the city's evaluation dataset CSV. Never exports 'pending' records.
    """
    try:
        summary = await export_verified_to_evaluation_csv(
            db,
            city_slug=city_slug,
            city_name=city_name,
        )
        return {
            "success": True,
            "exported_count": summary["exported_count"],
        }
    except Exception as exc:
        logger.exception("Failed exporting verified anomalies: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to export verified anomalies.",
        )
