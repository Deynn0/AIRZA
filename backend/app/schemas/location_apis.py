from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total_records: int
    total_pages: int


class HistoricalPollutantPoint(BaseModel):
    timestamp: str
    pollutant: str
    value: float
    unit: str
    min_value: float
    max_value: float
    sample_count: int
    provider: str
    observation_category: str
    station_id: Optional[int] = None
    station_name: Optional[str] = None


class HistoricalAirQualityResponse(BaseModel):
    success: bool = True
    location_id: Optional[int] = None
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    start_date: str
    end_date: str
    data_type: Literal["ground_station", "gridded_modelled"]
    aggregation: Literal["raw", "hourly", "daily"]
    cache_decision: str
    is_stale_or_partial: bool = False
    warnings: list[str] = Field(default_factory=list)
    pagination: PaginationMeta
    availability: dict[str, Any] = Field(default_factory=dict)
    data: list[HistoricalPollutantPoint] = Field(default_factory=list)


class HistoricalWeatherPoint(BaseModel):
    timestamp: str
    temperature_2m: Optional[float] = None
    relative_humidity_2m: Optional[float] = None
    wind_speed_10m: Optional[float] = None
    wind_direction_10m: Optional[float] = None
    surface_pressure: Optional[float] = None
    precipitation: Optional[float] = None
    wind_speed_unit: str = "km/h"
    source: str


class HistoricalWeatherResponse(BaseModel):
    success: bool = True
    location_id: Optional[int] = None
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    start_date: str
    end_date: str
    aggregation: Literal["hourly", "daily"]
    data_source: str
    is_stale_or_partial: bool = False
    warnings: list[str] = Field(default_factory=list)
    pagination: PaginationMeta
    data: list[HistoricalWeatherPoint] = Field(default_factory=list)


class DashboardAirQualityResponse(BaseModel):
    success: bool = True
    selected_location: dict[str, Any]
    current_air_quality: Optional[dict[str, Any]] = None
    nearby_stations_summary: dict[str, Any] = Field(default_factory=dict)
    historical_trend_summary: dict[str, Any] = Field(default_factory=dict)
    forecast_summary: Optional[dict[str, Any]] = None
    data_availability: dict[str, Any] = Field(default_factory=dict)
    data_quality_notices: list[str] = Field(default_factory=list)
