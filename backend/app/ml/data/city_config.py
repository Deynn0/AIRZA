from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CityConfig:
    slug: str
    city: str
    state: str
    country: str
    country_code: str
    latitude: float
    longitude: float
    timezone: str = "Asia/Kolkata"
    openaq_radius_meters: int = 25000
    # Optional known OpenAQ location IDs for direct S3 archive retrieval without API key
    openaq_location_ids: tuple[int, ...] = field(default_factory=tuple)


SUPPORTED_CITIES: dict[str, CityConfig] = {
    "ahmedabad": CityConfig(
        slug="ahmedabad",
        city="Ahmedabad",
        state="Gujarat",
        country="India",
        country_code="IN",
        latitude=23.0225,
        longitude=72.5714,
        timezone="Asia/Kolkata",
        openaq_radius_meters=25000,
    ),
    "delhi": CityConfig(
        slug="delhi",
        city="Delhi",
        state="Delhi",
        country="India",
        country_code="IN",
        latitude=28.6139,
        longitude=77.2090,
        timezone="Asia/Kolkata",
        openaq_radius_meters=30000,
    ),
    "mumbai": CityConfig(
        slug="mumbai",
        city="Mumbai",
        state="Maharashtra",
        country="India",
        country_code="IN",
        latitude=19.0760,
        longitude=72.8777,
        timezone="Asia/Kolkata",
        openaq_radius_meters=25000,
    ),
    "bengaluru": CityConfig(
        slug="bengaluru",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        country_code="IN",
        latitude=12.9716,
        longitude=77.5946,
        timezone="Asia/Kolkata",
        openaq_radius_meters=25000,
    ),
    "pune": CityConfig(
        slug="pune",
        city="Pune",
        state="Maharashtra",
        country="India",
        country_code="IN",
        latitude=18.5204,
        longitude=73.8567,
        timezone="Asia/Kolkata",
        openaq_radius_meters=25000,
    ),
    "surat": CityConfig(
        slug="surat",
        city="Surat",
        state="Gujarat",
        country="India",
        country_code="IN",
        latitude=21.1702,
        longitude=72.8311,
        timezone="Asia/Kolkata",
        openaq_radius_meters=25000,
    ),
}


def get_city_config(city_slug: str) -> CityConfig:
    key = city_slug.strip().lower()
    if key not in SUPPORTED_CITIES:
        supported = ", ".join(sorted(SUPPORTED_CITIES.keys()))
        raise ValueError(
            f"Unsupported city '{city_slug}'. Configured cities: {supported}"
        )
    return SUPPORTED_CITIES[key]


def list_supported_cities() -> list[CityConfig]:
    return list(SUPPORTED_CITIES.values())
