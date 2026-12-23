from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class LocationRequest(BaseModel):
    city: str = Field(min_length=2, max_length=100)
    country_code: str = Field(default="IN", min_length=2, max_length=2)


class CoordinatesResponse(BaseModel):
    city: str
    state: Optional[str] = None
    country: Optional[str] = None
    latitude: float
    longitude: float


class PollutionResponse(BaseModel):
    pm25: Optional[float] = None
    pm10: Optional[float] = None
    nitrogen_dioxide: Optional[float] = None
    ozone: Optional[float] = None
    carbon_monoxide: Optional[float] = None
    sulphur_dioxide: Optional[float] = None
    time: Optional[str] = None


class LocationAnalysisResponse(BaseModel):
    location: CoordinatesResponse
    outdoor_pollution: PollutionResponse
    data_source: str
    data_status: str
    available_pollution: list[str] = Field(default_factory=list)


class LocationCandidate(BaseModel):
    name: str
    display_name: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    country: str = "India"
    country_code: str = "IN"
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    location_type: str = "locality"
    provider: str = "nominatim"
    relevance_score: float = 0.0


class LocationSearchResponse(BaseModel):
    success: bool = True
    query: str
    cached: bool = False
    count: int
    results: list[LocationCandidate] = Field(default_factory=list)


class ReverseGeocodeResponse(BaseModel):
    success: bool = True
    cached: bool = False
    location: LocationCandidate


class StationLatestReading(BaseModel):
    pollutant: str
    value: Optional[float] = None
    unit: str = ""
    observed_at: Optional[str] = None
    sensor_id: Optional[str] = None


class MonitoringStation(BaseModel):
    station_id: str
    provider_station_id: str
    station_name: str
    provider: str
    upstream_provider: Optional[str] = None
    owner: Optional[str] = None
    source_type: str = "monitoring_station"
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    distance_km: float = Field(..., ge=0.0)
    city: Optional[str] = None
    state: Optional[str] = None
    locality: Optional[str] = None
    is_monitor: Optional[bool] = None
    is_mobile: Optional[bool] = None
    available_pollutants: list[str] = Field(default_factory=list)
    sensors_count: int = 0
    reporting_pollutants: list[str] = Field(default_factory=list)
    latest_measurements: dict[str, StationLatestReading] = Field(default_factory=dict)
    latest_measurement_at: Optional[str] = None
    metadata_last_seen_at: Optional[str] = None
    measurement_age_hours: Optional[float] = None
    data_availability_status: str
    is_reporting_usable_data: bool = False
    coverage_ratio: float = 0.0
    aqi_methodology_note: str


class ProviderDiscoveryStatus(BaseModel):
    provider: str
    status: str
    stations_found: int = 0
    stations_within_radius: int = 0
    skipped_missing_coordinates: int = 0
    message: str


class NearbyStationsResponse(BaseModel):
    success: bool = True
    search_coordinates: dict[str, float]
    radius_km: float
    limit: int
    total_stations: int
    usable_stations_count: int
    providers: list[ProviderDiscoveryStatus] = Field(default_factory=list)
    stations: list[MonitoringStation] = Field(default_factory=list)
    data_quality_notice: str
