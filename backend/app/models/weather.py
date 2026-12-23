from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base import Base


class WeatherObservation(Base):
    """
    Historical meteorological observations aligned to standardized locations
    and optional co-located monitoring stations.
    """

    __tablename__ = "weather_observations"
    __table_args__ = (
        Index("ix_weather_loc_ts", "location_id", "observed_at"),
        Index("ix_weather_station_ts", "station_id", "observed_at"),
        Index("ix_weather_source_ts", "source", "observed_at"),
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
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    temperature_2m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    relative_humidity_2m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_speed_10m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_direction_10m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    surface_pressure: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    precipitation: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_speed_unit: Mapped[str] = mapped_column(
        String(16), nullable=False, default="km/h"
    )

    source: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(
        String(48), nullable=False, default="gridded_reanalysis"
    )
    weather_latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    weather_longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
