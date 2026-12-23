from __future__ import annotations

import math
from typing import Any, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.processing.validation import normalize_timestamp


class PollutantsSnapshot(BaseModel):
    pm25: Optional[float] = Field(None, description="PM2.5 in µg/m³")
    pm10: Optional[float] = Field(None, description="PM10 in µg/m³")
    nitrogen_dioxide: Optional[float] = Field(None, description="NO2 in µg/m³")
    ozone: Optional[float] = Field(None, description="O3 in µg/m³")
    carbon_monoxide: Optional[float] = Field(None, description="CO in µg/m³")
    carbon_monoxide_mg: Optional[float] = Field(None, description="CO in mg/m³")
    sulphur_dioxide: Optional[float] = Field(None, description="SO2 in µg/m³")


class NAQIBreakdown(BaseModel):
    aqi: int
    category: str
    dominant_pollutant: str
    health_message: str
    pollutant_indices: dict[str, int]


class CurrentAirQualityResponse(BaseModel):
    success: bool = True
    source: str = "open-meteo"
    selected_source: str = "open_meteo_gridded"
    location: dict
    time: Optional[str] = None
    pollutants: PollutantsSnapshot
    additional_pollutants: dict[str, dict[str, Any]] = Field(default_factory=dict)
    naqi: Optional[NAQIBreakdown] = None
    naqi_requirements_met: bool = True
    station_distance_km: Optional[float] = None
    station_info: Optional[dict[str, Any]] = None
    data_freshness: str = "fresh"
    data_quality_status: str = "valid"


def _ensure_finite(value: Optional[float]) -> Optional[float]:
    if value is not None and not math.isfinite(value):
        raise ValueError("Value must be finite.")
    return value


class AnomalyPollutantsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pm25: Optional[float] = Field(None, ge=0.0, le=2000.0, description="PM2.5 in µg/m³")
    pm10: Optional[float] = Field(None, ge=0.0, le=3500.0, description="PM10 in µg/m³")
    no2: Optional[float] = Field(None, ge=0.0, le=2000.0, description="NO2 in µg/m³")
    o3: Optional[float] = Field(None, ge=0.0, le=1500.0, description="O3 in µg/m³")
    co_mg: Optional[float] = Field(None, ge=0.0, le=150.0, description="CO in mg/m³")
    so2: Optional[float] = Field(None, ge=0.0, le=3000.0, description="SO2 in µg/m³")

    @field_validator("pm25", "pm10", "no2", "o3", "co_mg", "so2")
    @classmethod
    def check_finite(cls, v: Optional[float]) -> Optional[float]:
        return _ensure_finite(v)

    @model_validator(mode="after")
    def require_at_least_one_pollutant(self) -> "AnomalyPollutantsInput":
        if all(
            getattr(self, field) is None
            for field in ("pm25", "pm10", "no2", "o3", "co_mg", "so2")
        ):
            raise ValueError("At least one pollutant measurement is required.")
        return self


class AnomalyWeatherInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    temperature: Optional[float] = Field(
        None,
        ge=-30.0,
        le=60.0,
        validation_alias=AliasChoices("temperature", "temperature_2m"),
        description="Ambient temperature in °C",
    )
    humidity: Optional[float] = Field(
        None,
        ge=0.0,
        le=100.0,
        validation_alias=AliasChoices("humidity", "relative_humidity_2m"),
        description="Relative humidity in %",
    )
    wind_speed: Optional[float] = Field(
        None,
        ge=0.0,
        le=250.0,
        validation_alias=AliasChoices("wind_speed", "wind_speed_10m"),
        description="Wind speed in km/h",
    )
    wind_direction: Optional[float] = Field(
        None,
        ge=0.0,
        le=360.0,
        validation_alias=AliasChoices("wind_direction", "wind_direction_10m"),
        description="Wind direction in degrees [0, 360]",
    )
    surface_pressure: Optional[float] = Field(
        None,
        ge=800.0,
        le=1100.0,
        description="Atmospheric pressure in hPa",
    )
    precipitation: Optional[float] = Field(
        None,
        ge=0.0,
        le=500.0,
        description="Precipitation in mm",
    )

    @field_validator(
        "temperature",
        "humidity",
        "wind_speed",
        "wind_direction",
        "surface_pressure",
        "precipitation",
    )
    @classmethod
    def check_finite(cls, v: Optional[float]) -> Optional[float]:
        return _ensure_finite(v)


class AnomalyPastObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: str = Field(..., description="ISO-8601 observation timestamp")
    pollutants: AnomalyPollutantsInput
    weather: Optional[AnomalyWeatherInput] = None

    @field_validator("timestamp")
    @classmethod
    def validate_ts(cls, value: str) -> str:
        norm = normalize_timestamp(value)
        if norm is None:
            raise ValueError(f"Invalid timestamp format: {value!r}")
        return norm


class AnomalyDetectionRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "location": "Ahmedabad",
                "station_id": "ahm_maninagar",
                "timestamp": "2026-12-23T11:00:00+05:30",
                "latitude": 23.0026,
                "longitude": 72.5919,
                "pollutants": {
                    "pm25": 180.0,
                    "pm10": 220.0,
                    "no2": 85.0,
                    "co_mg": 2.1,
                },
                "weather": {
                    "temperature": 30.0,
                    "humidity": 65.0,
                    "wind_speed": 5.0,
                    "wind_direction": 280.0,
                },
            }
        },
    )

    location: Optional[str] = Field(None, min_length=1, max_length=120)
    city: Optional[str] = Field(None, min_length=1, max_length=120)
    state: Optional[str] = Field(None, min_length=1, max_length=120)
    station_id: Optional[str] = Field(None, min_length=1, max_length=120)
    timestamp: Optional[str] = Field(None, description="Observation timestamp (ISO-8601)")
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    pollutants: AnomalyPollutantsInput
    weather: Optional[AnomalyWeatherInput] = None
    past_observations: list[AnomalyPastObservationInput] = Field(
        default_factory=list,
        max_length=72,
        description="Optional causal trailing observations for rolling context",
    )
    persist: bool = Field(
        True,
        description="Whether to store flagged unverified observations in the anomaly log",
    )

    @field_validator("timestamp")
    @classmethod
    def validate_optional_timestamp(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        norm = normalize_timestamp(value)
        if norm is None:
            raise ValueError(f"Invalid timestamp format: {value!r}")
        return norm


class AnomalyPollutantsOutput(BaseModel):
    pm25: Optional[float] = None
    pm10: Optional[float] = None
    no2: Optional[float] = None
    o3: Optional[float] = None
    co_mg: Optional[float] = None
    so2: Optional[float] = None


class AnomalyWeatherOutput(BaseModel):
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    wind_speed: Optional[float] = None
    wind_direction: Optional[float] = None
    surface_pressure: Optional[float] = None
    precipitation: Optional[float] = None


class AnomalyDetectionResponse(BaseModel):
    location: str
    station_id: str
    timestamp: Optional[str] = None
    anomaly_detected: bool
    anomaly_score: float
    status: str = Field(
        ...,
        description="Categorized status: normal | unusual_pollution_reading | possible_sensor_malfunction | unverified_unusual_observation",
    )
    risk_level: str = Field(..., description="Normal | Watch | Anomaly")
    verification_status: str = Field(
        ...,
        description="not_applicable for normal readings, otherwise unverified",
    )
    is_confirmed_incident: bool = False
    pollutants: AnomalyPollutantsOutput
    weather: Optional[AnomalyWeatherOutput] = None
    drivers: list[str] = Field(default_factory=list)
    message: str


class AnomalyVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_status: str = Field(
        ...,
        pattern="^(verified|rejected|pending)$",
        description="Human verification outcome: verified | rejected | pending",
    )
    verification_label: str = Field(
        ...,
        pattern="^(verified_pollution_event|verified_sensor_malfunction|normal|unknown)$",
        description="Independent verification label",
    )
    verification_evidence: Optional[str] = Field(
        None,
        max_length=1000,
        description="Required reference/evidence for verified or rejected decisions",
    )
    verification_notes: Optional[str] = Field(None, max_length=2000)
    verified_by: Optional[str] = Field(None, max_length=120)


class AnomalyVerificationResponse(BaseModel):
    success: bool = True
    anomaly: dict
