from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base import Base


class AnomalyDetectionRecord(Base):
    """
    Persistent storage for Isolation Forest anomaly detections and human verification workflow.
    Model detections always start with verification_status='pending' and is_confirmed_incident=False.
    """

    __tablename__ = "anomaly_detections"
    __table_args__ = (
        Index("ix_anomaly_station_timestamp", "station_id", "timestamp"),
        Index(
            "ix_anomaly_city_verification_ts",
            "city",
            "verification_status",
            "timestamp",
        ),
        Index("ix_anomaly_category_score", "anomaly_category", "anomaly_score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    dedup_key: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )

    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    location: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True, index=True
    )
    city: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, index=True
    )
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    station_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Observed pollutants (standard units: µg/m³ except co_mg in mg/m³)
    pm25: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pm10: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    no2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    o3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    co_mg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    so2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Observed weather conditions (when available)
    temperature_2m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    relative_humidity_2m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_speed_10m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_direction_10m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    surface_pressure: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    precipitation: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Model detection metadata
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    score_threshold_used: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    anomaly_category: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True
    )
    detection_status: Mapped[str] = mapped_column(String(120), nullable=False)
    drivers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    model_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_confirmed_incident: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    # Human verification workflow (separate from model output)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", index=True
    )
    verification_label: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AirQualityObservation(Base):
    """
    Observed historical air-quality measurements (ground-station or gridded
    reanalysis). Never stores future forecast predictions.
    """

    __tablename__ = "air_quality_observations"
    __table_args__ = (
        CheckConstraint(
            "observation_category IN ('ground_station', 'gridded_modelled')",
            name="ck_aq_obs_category",
        ),
        CheckConstraint(
            "data_quality_status IN ('valid', 'missing', 'invalid_rejected', 'raw_unverified')",
            name="ck_aq_obs_quality_status",
        ),
        Index("ix_aq_obs_loc_pol_ts", "location_id", "pollutant", "observed_at"),
        Index("ix_aq_obs_station_pol_ts", "station_id", "pollutant", "observed_at"),
        Index(
            "ix_aq_obs_provider_cat_ts",
            "provider",
            "observation_category",
            "observed_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    observation_key: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    location_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    station_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("monitoring_stations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    sensor_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pollutant: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    provider: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    observation_category: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )
    measurement_type: Mapped[str] = mapped_column(String(48), nullable=False)
    data_quality_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="valid", index=True
    )
    source_attribution: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True
    )
    source_license: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class IngestionMetadata(Base):
    """
    Tracks historical download date ranges, uncovered gaps, checkpoints,
    job status, and error details per location/station/provider.
    """

    __tablename__ = "ingestion_metadata"
    __table_args__ = (
        CheckConstraint(
            "dataset_kind IN ('air_quality', 'weather', 'forecast')",
            name="ck_ingestion_dataset_kind",
        ),
        CheckConstraint(
            "fetch_status IN ('queued', 'running', 'interrupted', 'success', 'partial', 'empty', 'unavailable', 'error')",
            name="ck_ingestion_fetch_status",
        ),
        Index(
            "ix_ingestion_loc_provider_kind",
            "location_id",
            "provider",
            "dataset_kind",
        ),
        Index("ix_ingestion_station_provider", "station_id", "provider"),
        Index("ix_ingestion_last_success", "last_successful_ingestion_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    dataset_kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    location_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    station_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("monitoring_stations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    requested_start_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    requested_end_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    downloaded_start_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    downloaded_end_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    missing_date_ranges: Mapped[list[dict]] = mapped_column(
        JSON, nullable=False, default=list
    )
    checkpoint_state: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict
    )
    records_upserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fetch_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="queued", index=True
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_successful_ingestion_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
