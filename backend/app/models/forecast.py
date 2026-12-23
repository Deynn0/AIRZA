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


class ForecastObservation(Base):
    """
    Future air-quality predictions kept strictly separate from historical
    ground-station and gridded reanalysis observations.
    """

    __tablename__ = "forecast_observations"
    __table_args__ = (
        Index("ix_forecast_loc_target", "location_id", "forecast_for"),
        Index(
            "ix_forecast_loc_issued_target",
            "location_id",
            "issued_at",
            "forecast_for",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    forecast_key: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    location_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    forecast_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    horizon_hours: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    pm25: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pm10: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    no2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    o3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    co_mg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    so2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    naqi_predicted: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
