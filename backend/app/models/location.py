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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base


class Location(Base):
    """
    Standardized Indian location registry supporting cities, districts,
    towns, and localities across India.
    """

    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint("latitude >= -90.0 AND latitude <= 90.0", name="ck_locations_lat"),
        CheckConstraint("longitude >= -180.0 AND longitude <= 180.0", name="ck_locations_lon"),
        Index("ix_locations_city_state", "city", "state"),
        Index("ix_locations_name_country", "name", "country_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    canonical_key: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(350), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    district: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    state: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    country: Mapped[str] = mapped_column(String(80), nullable=False, default="India")
    country_code: Mapped[str] = mapped_column(
        String(4), nullable=False, default="IN", index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="locality"
    )
    geocoding_provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    stations: Mapped[list["MonitoringStationRecord"]] = relationship(
        back_populates="location"
    )


class MonitoringStationRecord(Base):
    """
    Physical/provider air-quality monitoring station registry.
    Preserves provider-specific IDs (`UNIQUE(provider, provider_station_id)`)
    so distinct feeds for the same physical site never collide.
    """

    __tablename__ = "monitoring_stations"
    __table_args__ = (
        CheckConstraint("latitude >= -90.0 AND latitude <= 90.0", name="ck_stations_lat"),
        CheckConstraint("longitude >= -180.0 AND longitude <= 180.0", name="ck_stations_lon"),
        CheckConstraint(
            "monitor_type IN ('government', 'community', 'private', 'unknown')",
            name="ck_stations_monitor_type",
        ),
        UniqueConstraint(
            "provider",
            "provider_station_id",
            name="uq_monitoring_station_provider_ext_id",
        ),
        Index("ix_stations_location_provider", "location_id", "provider"),
        Index("ix_stations_city_state", "city", "state"),
        Index("ix_stations_coords", "latitude", "longitude"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    location_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("locations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    provider_station_id: Mapped[str] = mapped_column(String(160), nullable=False)
    upstream_provider: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    station_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    district: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    owner: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    monitor_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unknown", index=True
    )
    is_monitor: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    is_mobile: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    available_pollutants: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    station_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    metadata_last_seen_at: Mapped[Optional[datetime]] = mapped_column(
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

    location: Mapped[Optional["Location"]] = relationship(back_populates="stations")
