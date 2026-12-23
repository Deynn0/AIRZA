from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator


DataTypeChoice = Literal["ground_station", "gridded_modelled", "forecast"]
CachePolicyChoice = Literal["historical", "current", "forecast"]


class DateRangeSpan(BaseModel):
    start: str
    end: str


class PollutantCoverageItem(BaseModel):
    pollutant: str
    record_count: int = 0
    missing_flagged_count: int = 0
    covered_days: int = 0
    expected_days: int = 0
    coverage_ratio: float = 0.0
    available_date_ranges: list[DateRangeSpan] = Field(default_factory=list)
    missing_date_ranges: list[DateRangeSpan] = Field(default_factory=list)
    earliest_observed_at: Optional[datetime] = None
    latest_observed_at: Optional[datetime] = None
    is_fresh: bool = False


class StationCoverageItem(BaseModel):
    station_id: int
    provider: str
    provider_station_id: str
    station_name: str
    monitor_type: str = "unknown"
    record_count: int = 0
    pollutants: list[str] = Field(default_factory=list)
    earliest_observed_at: Optional[datetime] = None
    latest_observed_at: Optional[datetime] = None


class ProviderCoverageItem(BaseModel):
    provider: str
    observation_category: str
    record_count: int = 0
    pollutants: list[str] = Field(default_factory=list)
    earliest_observed_at: Optional[datetime] = None
    latest_observed_at: Optional[datetime] = None
    last_successful_ingestion_at: Optional[datetime] = None
    latest_job_id: Optional[str] = None
    latest_job_status: Optional[str] = None
    last_error_message: Optional[str] = None


class DataAvailabilityResponse(BaseModel):
    success: bool = True
    location_id: Optional[int] = None
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    data_type: DataTypeChoice
    cache_policy: CachePolicyChoice
    preferred_source: Optional[str] = None
    requested_start_date: str
    requested_end_date: str
    requested_pollutants: list[str] = Field(default_factory=list)
    cache_status: Literal["complete_hit", "partial_hit", "cache_miss", "stale"]
    data_freshness: Literal["fresh", "stale", "missing"]
    freshness_threshold_minutes: int
    latest_observation_age_minutes: Optional[float] = None
    last_successful_ingestion_at: Optional[datetime] = None
    available_date_ranges: list[DateRangeSpan] = Field(default_factory=list)
    missing_date_ranges: list[DateRangeSpan] = Field(default_factory=list)
    available_pollutants: list[str] = Field(default_factory=list)
    missing_pollutants: list[str] = Field(default_factory=list)
    record_counts: dict[str, int] = Field(default_factory=dict)
    per_pollutant: list[PollutantCoverageItem] = Field(default_factory=list)
    station_coverage: list[StationCoverageItem] = Field(default_factory=list)
    provider_coverage: list[ProviderCoverageItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class EnsureDataRequest(BaseModel):
    location_id: Optional[int] = Field(default=None, ge=1)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_name: Optional[str] = Field(default=None, max_length=160)
    city: Optional[str] = Field(default=None, max_length=120)
    state: Optional[str] = Field(default=None, max_length=120)
    start_date: date
    end_date: date
    pollutants: Optional[list[str]] = None
    preferred_source: Optional[str] = None
    data_type: DataTypeChoice = "ground_station"
    cache_policy: CachePolicyChoice = "historical"
    freshness_minutes: Optional[int] = Field(default=None, ge=1, le=10080)
    radius_km: float = Field(default=25.0, gt=0.0, le=100.0)
    max_stations: int = Field(default=5, ge=1, le=20)
    run_in_background: bool = False
    include_observations: bool = True
    max_observations: int = Field(default=1000, ge=1, le=10000)

    @model_validator(mode="after")
    def validate_request(self) -> "EnsureDataRequest":
        if self.location_id is None and (self.latitude is None or self.longitude is None):
            raise ValueError("Provide either location_id or both latitude and longitude.")
        if self.end_date < self.start_date:
            raise ValueError("end_date must be greater than or equal to start_date.")
        if (self.end_date - self.start_date).days > 366:
            raise ValueError("Requested date range cannot exceed 366 days.")
        return self


class CachedObservationItem(BaseModel):
    id: int
    location_id: int
    station_id: Optional[int] = None
    sensor_id: Optional[str] = None
    pollutant: str
    value: Optional[float] = None
    unit: str
    observed_at: datetime
    provider: str
    observation_category: str
    measurement_type: str
    data_quality_status: str


class MissingFetchPlanSlice(BaseModel):
    start_date: str
    end_date: str
    pollutants: list[str]
    sources: list[str]


class EnsureDataResponse(BaseModel):
    success: bool = True
    cache_decision: Literal[
        "cache_hit",
        "partial_refreshed",
        "cache_miss_ingested",
        "current_refreshed",
        "ingestion_queued",
        "deduplicated_inflight_job",
        "stale_fallback",
        "partial_fallback",
    ]
    external_calls_made: bool = False
    is_stale_or_partial: bool = False
    triggered_job_ids: list[str] = Field(default_factory=list)
    fetch_slices: list[MissingFetchPlanSlice] = Field(default_factory=list)
    provider_warnings: list[str] = Field(default_factory=list)
    availability: DataAvailabilityResponse
    observations_count: int = 0
    observations: list[CachedObservationItem] = Field(default_factory=list)
