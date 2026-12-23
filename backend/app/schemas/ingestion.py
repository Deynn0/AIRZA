from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional
from pydantic import BaseModel, Field, model_validator


ALLOWED_INGESTION_SOURCES: tuple[str, ...] = (
    "openaq",
    "cpcb",
    "openmeteo_aq",
    "openmeteo_weather",
)


class HistoricalIngestionRequest(BaseModel):
    location_id: Optional[int] = Field(default=None, ge=1)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_name: Optional[str] = Field(default=None, max_length=160)
    city: Optional[str] = Field(default=None, max_length=120)
    state: Optional[str] = Field(default=None, max_length=120)
    start_date: date
    end_date: date
    pollutants: Optional[list[str]] = Field(
        default=None,
        description="Optional pollutant filter e.g. ['PM2.5', 'PM10', 'NO2']",
    )
    sources: list[str] = Field(
        default_factory=lambda: list(ALLOWED_INGESTION_SOURCES),
        description="Providers to ingest: openaq, cpcb, openmeteo_aq, openmeteo_weather",
    )
    radius_km: float = Field(default=25.0, gt=0.0, le=100.0)
    max_stations: int = Field(default=5, ge=1, le=20)
    run_in_background: bool = Field(
        default=True,
        description="Run ingestion asynchronously in background and return job_id immediately",
    )

    @model_validator(mode="after")
    def validate_request(self) -> "HistoricalIngestionRequest":
        if self.location_id is None and (self.latitude is None or self.longitude is None):
            raise ValueError("Provide either location_id or both latitude and longitude.")
        if self.end_date < self.start_date:
            raise ValueError("end_date must be greater than or equal to start_date.")
        if (self.end_date - self.start_date).days > 366:
            raise ValueError("Requested date range cannot exceed 366 days per ingestion job.")
        invalid_sources = [s for s in self.sources if s not in ALLOWED_INGESTION_SOURCES]
        if invalid_sources:
            raise ValueError(
                f"Unsupported sources {invalid_sources}. Allowed: {list(ALLOWED_INGESTION_SOURCES)}"
            )
        if not self.sources:
            raise ValueError("At least one ingestion source must be specified.")
        return self


class ProviderIngestionReport(BaseModel):
    provider: str
    dataset_kind: str
    fetch_status: str
    records_upserted: int = 0
    requested_start_at: datetime
    requested_end_at: datetime
    downloaded_start_at: Optional[datetime] = None
    downloaded_end_at: Optional[datetime] = None
    missing_date_ranges: list[dict[str, str]] = Field(default_factory=list)
    checkpoint_state: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    last_successful_ingestion_at: Optional[datetime] = None


class IngestionJobResponse(BaseModel):
    success: bool = True
    job_id: str
    status: str
    location_id: int
    location_name: str
    latitude: float
    longitude: float
    start_date: str
    end_date: str
    stations_discovered: int = 0
    total_records_upserted: int = 0
    providers: list[ProviderIngestionReport] = Field(default_factory=list)
    message: str
