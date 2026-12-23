from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal, get_db
from app.ml.inference.anomaly_service import anomaly_detection_service
from app.ml.model_registry import ModelArtifactUnavailableError
from app.schemas.air_quality import (
    AnomalyDetectionRequest,
    AnomalyDetectionResponse,
    AnomalyPollutantsOutput,
    AnomalyWeatherOutput,
    CurrentAirQualityResponse,
)
from app.schemas.location_apis import HistoricalAirQualityResponse
from app.services.air_quality_history_service import get_historical_air_quality
from app.services.air_quality_service import get_location_current_air_quality

logger = get_logger(__name__)

router = APIRouter(
    prefix="/air-quality",
    tags=["Air Quality"],
)


def get_session_factory():
    """Overridable session factory for location-aware AQ endpoints."""
    return AsyncSessionLocal


def _to_service_record(
    *,
    timestamp: str,
    location: str,
    state: Optional[str],
    station_id: str,
    latitude: Optional[float],
    longitude: Optional[float],
    pollutants: Any,
    weather: Any,
) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "timestamp": timestamp,
        "city": location,
        "state": state,
        "station_id": station_id,
        "latitude": latitude,
        "longitude": longitude,
        "pm25": pollutants.pm25,
        "pm10": pollutants.pm10,
        "no2": pollutants.no2,
        "o3": pollutants.o3,
        "co_mg": pollutants.co_mg,
        "so2": pollutants.so2,
    }
    if weather is not None:
        rec["temperature_2m"] = weather.temperature
        rec["relative_humidity_2m"] = weather.humidity
        rec["wind_speed_10m"] = weather.wind_speed
        rec["wind_direction_10m"] = weather.wind_direction
        rec["surface_pressure"] = weather.surface_pressure
        rec["precipitation"] = weather.precipitation
    return rec


@router.get("/current", response_model=CurrentAirQualityResponse)
async def get_current_air_quality(
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    city: Optional[str] = Query(None, min_length=2, max_length=100),
    country_code: str = Query("IN", min_length=2, max_length=2),
    location_id: Optional[int] = Query(None, ge=1),
    station_id: Optional[str] = Query(None, max_length=120),
):
    """
    Get current air quality readings and Indian CPCB NAQI (when criteria are
    satisfied) using an explicit source-selection policy: live multi-pollutant
    ground monitoring station first, then Open-Meteo gridded estimate, then
    cached fallback.
    """
    try:
        return await get_location_current_air_quality(
            latitude=latitude,
            longitude=longitude,
            city=city,
            country_code=country_code,
            location_id=location_id,
            station_id=station_id,
            session_factory=get_session_factory(),
        )
    except HTTPException:
        raise
    except ValueError as exc:
        msg = str(exc)
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in msg.lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=msg)
    except Exception as exc:
        logger.exception("Current air quality fetch failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to fetch current air quality data.",
        )


@router.get(
    "/history",
    response_model=HistoricalAirQualityResponse,
    summary="Retrieve normalized historical air-quality time series",
    responses={
        404: {"description": "Referenced location not found"},
        422: {"description": "Invalid date range or query parameters"},
    },
)
async def get_air_quality_history(
    location_id: Optional[int] = Query(None, ge=1),
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    start_date: date = Query(...),
    end_date: date = Query(...),
    pollutants: Optional[str] = Query(
        None, description="Comma-separated pollutants e.g. 'PM2.5,PM10,NO2'"
    ),
    station_id: Optional[int] = Query(None, ge=1),
    preferred_source: Optional[str] = Query(None),
    data_type: Literal["ground_station", "gridded_modelled"] = Query("ground_station"),
    aggregation: Literal["raw", "hourly", "daily"] = Query("hourly"),
    ensure_fresh: bool = Query(True),
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=1000),
):
    """
    Retrieve historical pollution time-series records using Phase 5 cache-first
    availability checking and selective backfill, supporting raw, hourly, and
    daily aggregation without fabricating missing readings.
    """
    pol_list = (
        [p.strip() for p in pollutants.split(",") if p.strip()]
        if pollutants
        else None
    )
    try:
        return await get_historical_air_quality(
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            pollutants=pol_list,
            station_id=station_id,
            preferred_source=preferred_source,
            data_type=data_type,
            aggregation=aggregation,
            ensure_fresh=ensure_fresh,
            page=page,
            page_size=page_size,
            session_factory=get_session_factory(),
        )
    except ValueError as exc:
        msg = str(exc)
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in msg.lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=msg)
    except Exception as exc:
        logger.exception("Historical air quality query failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve historical air quality data.",
        )


@router.post(
    "/anomaly-detection",
    response_model=AnomalyDetectionResponse,
    summary="Detect unusual air-quality patterns using Isolation Forest",
    responses={
        422: {"description": "Invalid pollution, weather, or timestamp input"},
        503: {"description": "Trained anomaly model artifact is temporarily unavailable"},
    },
)
async def detect_air_quality_anomaly(
    payload: AnomalyDetectionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Evaluate an air-quality and weather observation using AIRZA's preloaded
    Isolation Forest model and causal feature pipeline, storing flagged
    observations in PostgreSQL with verification_status='pending'.
    """
    location_label = (payload.location or payload.city or "Unspecified").strip()
    station_id = (
        payload.station_id or f"station_{location_label.lower().replace(' ', '_')}"
    ).strip()
    obs_timestamp = payload.timestamp or datetime.now(timezone.utc).isoformat()

    try:
        current_record = _to_service_record(
            timestamp=obs_timestamp,
            location=location_label,
            state=payload.state,
            station_id=station_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            pollutants=payload.pollutants,
            weather=payload.weather,
        )

        past_records = [
            _to_service_record(
                timestamp=item.timestamp,
                location=location_label,
                state=payload.state,
                station_id=station_id,
                latitude=payload.latitude,
                longitude=payload.longitude,
                pollutants=item.pollutants,
                weather=item.weather,
            )
            for item in payload.past_observations
        ]

        result = anomaly_detection_service.detect_anomalies(
            hourly_readings=[current_record],
            current_reading=current_record,
            historical_readings=past_records,
            persist_detections=payload.persist,
        )

        pending_to_store = result.pop("pending_storage_records", [])
        if payload.persist and pending_to_store:
            try:
                await anomaly_detection_service.persist_to_db(db, pending_to_store)
            except Exception as db_exc:
                logger.warning(
                    "Database persistence skipped due to DB error: %s", db_exc
                )

        cur = result["current_status"]
        anomaly_detected = bool(cur["is_anomaly"] or cur["risk_level"] == "Watch")

        if cur["anomaly_category"] == "possible_sensor_malfunction":
            message = (
                "Possible sensor malfunction detected. Verify station hardware and "
                "calibration before acting on this reading."
            )
        elif cur["anomaly_category"] == "unusual_pollution_reading":
            message = (
                "Unusual pollution pattern detected. Further verification is recommended."
            )
        elif cur["anomaly_category"] == "unverified_unusual_observation":
            message = (
                "Unverified unusual observation flagged near threshold. "
                "Independent verification is recommended."
            )
        else:
            message = "Observation aligns with expected urban diurnal and weather baseline."

        weather_out = (
            AnomalyWeatherOutput(
                temperature=payload.weather.temperature,
                humidity=payload.weather.humidity,
                wind_speed=payload.weather.wind_speed,
                wind_direction=payload.weather.wind_direction,
                surface_pressure=payload.weather.surface_pressure,
                precipitation=payload.weather.precipitation,
            )
            if payload.weather is not None
            else None
        )

        return AnomalyDetectionResponse(
            location=location_label,
            station_id=station_id,
            timestamp=obs_timestamp,
            anomaly_detected=anomaly_detected,
            anomaly_score=cur["anomaly_score"],
            status=cur["anomaly_category"],
            risk_level=cur["risk_level"],
            verification_status=cur["verification_status"],
            is_confirmed_incident=False,
            pollutants=AnomalyPollutantsOutput(
                pm25=payload.pollutants.pm25,
                pm10=payload.pollutants.pm10,
                no2=payload.pollutants.no2,
                o3=payload.pollutants.o3,
                co_mg=payload.pollutants.co_mg,
                so2=payload.pollutants.so2,
            ),
            weather=weather_out,
            drivers=cur["drivers"],
            message=message,
        )
    except ModelArtifactUnavailableError as exc:
        logger.error("Anomaly detection service unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Anomaly detection model is temporarily unavailable. Please try again later.",
        )
    except ValueError as exc:
        logger.warning("Invalid input to /air-quality/anomaly-detection: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Unexpected error in /air-quality/anomaly-detection: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to evaluate air quality observation.",
        )
