from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(BACKEND_ROOT / ".env", encoding="utf-8-sig")


def _parse_contamination(raw: str, default: float = 0.02) -> float:
    text = (raw or "").strip()
    if not text:
        return default
    val = float(text)
    if not (0.0 < val <= 0.5):
        raise ValueError(
            f"AIRZA_ANOMALY_CONTAMINATION must be in (0.0, 0.5], got {val}."
        )
    return val


def _parse_float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    return float(raw)


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def normalize_database_url(raw_url: str) -> str:
    """
    Ensure special characters (such as '@' in passwords) inside DATABASE_URL
    are URL-encoded so asyncpg / SQLAlchemy / Alembic parse hostnames cleanly.
    """
    url = (raw_url or "").strip()
    if "://" not in url or "@" not in url:
        return url
    scheme, rest = url.split("://", 1)
    creds, hostpart = rest.rsplit("@", 1)
    if ":" not in creds:
        return url
    user, pwd = creds.split(":", 1)
    encoded_pwd = quote(unquote(pwd), safe="")
    return f"{scheme}://{user}:{encoded_pwd}@{hostpart}"


@dataclass(frozen=True)
class Settings:
    backend_root: Path = BACKEND_ROOT
    data_dir: Path = BACKEND_ROOT / "data"
    raw_data_dir: Path = BACKEND_ROOT / "data" / "raw"
    processed_data_dir: Path = BACKEND_ROOT / "data" / "processed"
    evaluation_data_dir: Path = BACKEND_ROOT / "data" / "evaluation"
    detected_anomalies_dir: Path = BACKEND_ROOT / "data" / "anomalies"
    cpcb_drop_dir: Path = BACKEND_ROOT / "data" / "raw" / "cpcb_manual"
    geocoding_cache_path: Path = BACKEND_ROOT / "data" / "cache" / "geocoding_cache.json"

    nominatim_search_url: str = "https://nominatim.openstreetmap.org/search"
    nominatim_reverse_url: str = "https://nominatim.openstreetmap.org/reverse"
    nominatim_user_agent: str = os.getenv(
        "AIRZA_NOMINATIM_USER_AGENT", "AIRZA-AirQualityIntelligence/1.0"
    ).strip()
    nominatim_min_interval_seconds: float = 1.1
    geocoding_cache_ttl_seconds: int = 86400
    openmeteo_geocoding_url: str = "https://geocoding-api.open-meteo.com/v1/search"

    database_url: str = normalize_database_url(
        os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://postgres:postgres@localhost:5432/AIRZA",
        )
    )
    enable_jsonl_backup: bool = _parse_bool_env("AIRZA_ENABLE_JSONL_BACKUP", False)

    openaq_api_key: str = os.getenv("OPENAQ_API_KEY", "").strip()
    data_gov_in_api_key: str = os.getenv("DATA_GOV_IN_API_KEY", "").strip()

    llm_provider: str = os.getenv("AIRZA_LLM_PROVIDER", "").strip().lower()
    llm_model: str = os.getenv("AIRZA_LLM_MODEL", "").strip()
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()

    openaq_base_url: str = "https://api.openaq.org/v3"
    openaq_s3_base_url: str = "https://openaq-data-archive.s3.amazonaws.com"
    cpcb_datagovin_url: str = (
        "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
    )
    openmeteo_air_quality_url: str = (
        "https://air-quality-api.open-meteo.com/v1/air-quality"
    )
    openmeteo_weather_archive_url: str = (
        "https://archive-api.open-meteo.com/v1/archive"
    )
    openmeteo_weather_forecast_url: str = (
        "https://api.open-meteo.com/v1/forecast"
    )

    default_city: str = os.getenv("AIRZA_DEFAULT_CITY", "ahmedabad").strip().lower()
    request_timeout_seconds: float = 30.0

    station_default_radius_km: float = 25.0
    station_max_radius_km: float = 100.0
    station_stale_threshold_hours: float = 24.0
    station_latest_fetch_cap: int = 10
    station_provider_timeout_seconds: float = 5.0

    cache_coordinate_match_km: float = 5.0
    cache_current_freshness_minutes: int = 30
    cache_historical_max_stale_hours: float = 24.0
    cache_forecast_freshness_minutes: int = 180

    max_weather_station_distance_km: float = 25.0
    max_weather_time_lag_minutes: int = 60

    anomaly_contamination: float = _parse_contamination(
        os.getenv("AIRZA_ANOMALY_CONTAMINATION", ""), default=0.02
    )
    anomaly_contamination_candidates: tuple[float, ...] = (
        0.01,
        0.02,
        0.03,
        0.04,
        0.05,
        0.08,
        0.10,
    )
    anomaly_score_threshold: float = _parse_float_env(
        "AIRZA_ANOMALY_SCORE_THRESHOLD", 0.0
    )
    anomaly_watch_threshold: float = _parse_float_env(
        "AIRZA_ANOMALY_WATCH_THRESHOLD", 0.04
    )

    default_anomaly_feature_groups: tuple[str, ...] = (
        "pollutants",
        "temporal_causal",
        "weather_thermo",
        "weather_wind",
        "weather_synoptic",
    )


settings = Settings()
