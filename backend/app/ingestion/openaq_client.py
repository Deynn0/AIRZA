from __future__ import annotations

import asyncio
import csv
import gzip
import io
import math
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.ml.data.city_config import CityConfig
from app.ml.data.schemas import IngestionSourceReport
from app.processing.validation import (
    haversine_km,
    normalize_timestamp,
    validate_pollutant_value,
)

logger = get_logger(__name__)

OPENAQ_PARAM_MAP: dict[str, str] = {
    "pm25": "PM2.5",
    "pm10": "PM10",
    "no2": "NO2",
    "so2": "SO2",
    "co": "CO",
    "o3": "O3",
}


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _month_range(start_date: str, end_date: str) -> list[tuple[int, int]]:
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    months: list[tuple[int, int]] = []
    year, month = start_dt.year, start_dt.month
    while (year, month) <= (end_dt.year, end_dt.month):
        months.append((year, month))
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
    return months


def _extract_license_and_attribution(loc: dict[str, Any]) -> tuple[str, str]:
    provider = (loc.get("provider") or {}).get("name") or ""
    licenses = loc.get("licenses") or []
    license_names = [
        str(lic.get("name")).strip()
        for lic in licenses
        if isinstance(lic, dict) and lic.get("name")
    ]
    license_str = "; ".join(license_names) if license_names else "Provider-specific / OpenAQ public access"
    attribution = provider or str(loc.get("name") or "OpenAQ station")
    return attribution, license_str


async def _get_with_rate_limit(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    params: dict[str, Any],
    max_retries: int = 3,
    backoff_base_seconds: float = 1.0,
) -> Optional[httpx.Response]:
    """
    Execute GET against OpenAQ with exponential backoff on HTTP 429,
    transient 5xx responses, timeouts, and network errors.
    """
    for attempt in range(max_retries):
        try:
            resp = await client.get(url, headers=headers, params=params)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            wait_s = min(backoff_base_seconds * (2 ** attempt), 10.0)
            logger.warning(
                "OpenAQ transient error on attempt %d/%d (%s); backing off %.1fs",
                attempt + 1,
                max_retries,
                exc,
                wait_s,
            )
            if attempt + 1 < max_retries:
                await asyncio.sleep(wait_s)
                continue
            return None

        if resp.status_code == 429:
            retry_after = float(
                resp.headers.get("Retry-After", str(backoff_base_seconds * (2 ** (attempt + 1))))
            )
            logger.warning("OpenAQ rate limit (429); sleeping %.1fs", retry_after)
            if attempt + 1 < max_retries:
                await asyncio.sleep(min(retry_after, 10.0))
                continue
            return resp

        if resp.status_code in {502, 503, 504} and attempt + 1 < max_retries:
            wait_s = min(backoff_base_seconds * (2 ** attempt), 10.0)
            logger.warning(
                "OpenAQ upstream HTTP %d on attempt %d/%d; retrying in %.1fs",
                resp.status_code,
                attempt + 1,
                max_retries,
                wait_s,
            )
            await asyncio.sleep(wait_s)
            continue

        await asyncio.sleep(0.2)
        return resp
    return None


async def _fetch_openaq_s3_location(
    client: httpx.AsyncClient,
    city_cfg: CityConfig,
    location_id: int,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    collected_at = datetime.now(timezone.utc).isoformat()
    grouped: dict[str, dict[str, Any]] = {}

    for year, month in _month_range(start_date, end_date):
        prefix = f"records/csv.gz/locationid={location_id}/year={year}/month={month:02d}/"
        list_resp = await client.get(
            f"{settings.openaq_s3_base_url}/",
            params={"list-type": 2, "prefix": prefix},
        )
        if list_resp.status_code != 200:
            continue

        root = ET.fromstring(list_resp.text)
        ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
        keys = [
            el.text
            for el in root.findall(".//s3:Contents/s3:Key", ns)
            if el.text and el.text.endswith(".csv.gz")
        ]

        for key in keys:
            file_resp = await client.get(f"{settings.openaq_s3_base_url}/{key}")
            if file_resp.status_code != 200:
                continue

            raw_bytes = gzip.decompress(file_resp.content)
            reader = csv.DictReader(io.StringIO(raw_bytes.decode("utf-8", errors="replace")))
            for row in reader:
                param_raw = str(row.get("parameter") or "").strip().lower()
                if param_raw not in OPENAQ_PARAM_MAP:
                    continue
                ts = row.get("datetime") or row.get("date.utc") or row.get("date.local")
                if not ts:
                    continue
                date_part = str(ts)[:10]
                if date_part < start_date or date_part > end_date:
                    continue

                col = OPENAQ_PARAM_MAP[param_raw]
                val = _safe_float(row.get("value"))
                unit = row.get("units") or row.get("unit") or ""
                loc_name = row.get("location") or f"OpenAQ Location {location_id}"

                if ts not in grouped:
                    grouped[ts] = {
                        "timestamp": ts,
                        "station_id": f"openaq_{location_id}",
                        "station_name": loc_name,
                        "city": city_cfg.city,
                        "state": city_cfg.state,
                        "latitude": _safe_float(row.get("lat")) or city_cfg.latitude,
                        "longitude": _safe_float(row.get("lon")) or city_cfg.longitude,
                        "PM2.5": None,
                        "PM2.5_unit": "",
                        "PM10": None,
                        "PM10_unit": "",
                        "NO2": None,
                        "NO2_unit": "",
                        "SO2": None,
                        "SO2_unit": "",
                        "CO": None,
                        "CO_unit": "",
                        "O3": None,
                        "O3_unit": "",
                        "source": "openaq_s3_archive",
                        "source_type": "monitoring_station",
                        "source_attribution": loc_name,
                        "source_license": "OpenAQ public archive",
                        "collected_at": collected_at,
                    }

                grouped[ts][col] = val
                grouped[ts][f"{col}_unit"] = unit

    return list(grouped.values())


async def fetch_openaq_city_data(
    city_cfg: CityConfig,
    start_date: str,
    end_date: str,
    location_ids: Optional[list[int]] = None,
    max_stations: int = 5,
) -> tuple[list[dict[str, Any]], IngestionSourceReport]:
    """
    Fetch real physical monitoring-station measurements from OpenAQ v3
    (prioritizing active city-matched ground stations) or OpenAQ S3 archive.
    Preserves original units, station coordinates, attribution, and licensing.
    """
    explicit_ids = list(location_ids or city_cfg.openaq_location_ids)
    api_key = settings.openaq_api_key

    if not api_key and not explicit_ids:
        return [], IngestionSourceReport(
            source="openaq",
            status="unavailable",
            message=(
                "OpenAQ v3 API requires OPENAQ_API_KEY, and no OpenAQ location IDs "
                "were provided for the public S3 archive."
            ),
        )

    all_records: list[dict[str, Any]] = []
    collected_at = datetime.now(timezone.utc).isoformat()
    station_summaries: list[str] = []

    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        if api_key:
            headers = {"X-API-Key": api_key}
            loc_resp = await _get_with_rate_limit(
                client,
                f"{settings.openaq_base_url}/locations",
                headers=headers,
                params={
                    "coordinates": f"{city_cfg.latitude},{city_cfg.longitude}",
                    "radius": city_cfg.openaq_radius_meters,
                    "limit": 30,
                },
            )
            if loc_resp is None or loc_resp.status_code != 200:
                code = loc_resp.status_code if loc_resp else "timeout/rate-limit"
                return [], IngestionSourceReport(
                    source="openaq_v3",
                    status="error",
                    message=f"OpenAQ v3 locations request returned {code}.",
                )

            raw_locations = loc_resp.json().get("results") or []

            # Prioritize stations matching the target city name and active in end_date year
            city_lower = city_cfg.city.lower()
            def _station_rank(loc: dict[str, Any]) -> tuple[int, int, str]:
                name = str(loc.get("name") or "").lower()
                is_city_match = 1 if city_lower in name else 0
                last_utc = str((loc.get("datetimeLast") or {}).get("utc") or "")
                is_recent = 1 if last_utc[:4] >= end_date[:4] else 0
                n_sensors = len(
                    [
                        s
                        for s in (loc.get("sensors") or [])
                        if (s.get("parameter") or {}).get("name", "").lower() in OPENAQ_PARAM_MAP
                    ]
                )
                return (is_city_match, is_recent * 100 + n_sensors, last_utc)

            ranked = sorted(raw_locations, key=_station_rank, reverse=True)
            if explicit_ids:
                ranked = [l for l in ranked if l.get("id") in set(explicit_ids)]
            selected_locations = ranked[:max(1, max_stations)]

            for loc in selected_locations:
                loc_id = loc.get("id")
                loc_name = str(loc.get("name") or f"OpenAQ {loc_id}")
                coords = loc.get("coordinates") or {}
                lat = _safe_float(coords.get("latitude")) or city_cfg.latitude
                lon = _safe_float(coords.get("longitude")) or city_cfg.longitude
                attribution, license_str = _extract_license_and_attribution(loc)

                grouped: dict[str, dict[str, Any]] = {}
                sensors = loc.get("sensors") or []
                for sensor in sensors:
                    param = (sensor.get("parameter") or {}).get("name", "").lower()
                    if param not in OPENAQ_PARAM_MAP:
                        continue
                    sensor_id = sensor.get("id")
                    unit = (sensor.get("parameter") or {}).get("units") or ""
                    col = OPENAQ_PARAM_MAP[param]

                    page = 1
                    while page <= 5:
                        m_resp = await _get_with_rate_limit(
                            client,
                            f"{settings.openaq_base_url}/sensors/{sensor_id}/hours",
                            headers=headers,
                            params={
                                "datetime_from": f"{start_date}T00:00:00Z",
                                "datetime_to": f"{end_date}T23:59:59Z",
                                "limit": 1000,
                                "page": page,
                            },
                        )
                        if m_resp is None or m_resp.status_code != 200:
                            break
                        results = m_resp.json().get("results") or []
                        if not results:
                            break

                        for item in results:
                            period = item.get("period") or {}
                            ts = (period.get("datetimeTo") or {}).get("utc") or (
                                period.get("datetimeFrom") or {}
                            ).get("utc")
                            if not ts:
                                continue
                            if ts not in grouped:
                                grouped[ts] = {
                                    "timestamp": ts,
                                    "station_id": f"openaq_{loc_id}",
                                    "station_name": loc_name,
                                    "city": city_cfg.city,
                                    "state": city_cfg.state,
                                    "latitude": lat,
                                    "longitude": lon,
                                    "PM2.5": None,
                                    "PM2.5_unit": "",
                                    "PM10": None,
                                    "PM10_unit": "",
                                    "NO2": None,
                                    "NO2_unit": "",
                                    "SO2": None,
                                    "SO2_unit": "",
                                    "CO": None,
                                    "CO_unit": "",
                                    "O3": None,
                                    "O3_unit": "",
                                    "source": "openaq_v3",
                                    "source_type": "government_monitoring_station"
                                    if any(tag in loc_name.upper() for tag in ("GPCB", "CPCB", "IITM", "ISRO"))
                                    else "monitoring_station",
                                    "source_attribution": attribution,
                                    "source_license": license_str,
                                    "collected_at": collected_at,
                                }
                            grouped[ts][col] = _safe_float(item.get("value"))
                            grouped[ts][f"{col}_unit"] = unit

                        if len(results) < 1000:
                            break
                        page += 1

                if grouped:
                    station_summaries.append(f"{loc_name} (id={loc_id}, rows={len(grouped)})")
                    all_records.extend(grouped.values())

        elif explicit_ids:
            for loc_id in explicit_ids:
                s3_rows = await _fetch_openaq_s3_location(
                    client=client,
                    city_cfg=city_cfg,
                    location_id=loc_id,
                    start_date=start_date,
                    end_date=end_date,
                )
                all_records.extend(s3_rows)

    stations = {r["station_id"] for r in all_records}
    src_name = "openaq_v3" if api_key else "openaq_s3_archive"
    if not all_records:
        return [], IngestionSourceReport(
            source=src_name,
            status="unavailable",
            message=f"No OpenAQ records found for {city_cfg.city} between {start_date} and {end_date}.",
        )

    return all_records, IngestionSourceReport(
        source=src_name,
        status="ok",
        records_collected=len(all_records),
        stations_count=len(stations),
        message=(
            f"Collected {len(all_records)} hourly station records across {len(stations)} "
            f"station(s): {'; '.join(station_summaries)}"
        ),
    )


OPENAQ_STATION_POLLUTANT_LABELS: dict[str, str] = {
    **OPENAQ_PARAM_MAP,
    "no": "NO",
    "nox": "NOx",
    "nh3": "NH3",
    "pm1": "PM1",
    "pm4": "PM4",
    "bc": "BC",
}


def _valid_coordinates(lat: Optional[float], lon: Optional[float]) -> bool:
    if lat is None or lon is None:
        return False
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and (-90.0 <= lat <= 90.0)
        and (-180.0 <= lon <= 180.0)
    )


def _bounding_box_param(latitude: float, longitude: float, radius_km: float) -> str:
    lat_delta = radius_km / 111.0
    cos_lat = max(0.1, math.cos(math.radians(latitude)))
    lon_delta = radius_km / (111.0 * cos_lat)
    min_lat = max(-90.0, latitude - lat_delta)
    max_lat = min(90.0, latitude + lat_delta)
    min_lon = max(-180.0, longitude - lon_delta)
    max_lon = min(180.0, longitude + lon_delta)
    return f"{min_lon:.6f},{min_lat:.6f},{max_lon:.6f},{max_lat:.6f}"


async def discover_openaq_nearby_stations(
    latitude: float,
    longitude: float,
    radius_km: float = 25.0,
    limit: int = 15,
    include_latest: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Discover nearby monitoring stations via OpenAQ v3 `/locations` and optionally
    enrich top-N nearest stations with `/locations/{id}/latest` measurements.
    Strictly separates station metadata from verified latest readings and handles
    missing coordinates, missing sensors, auth failures, timeouts, and rate limits.
    """
    api_key = settings.openaq_api_key
    if not api_key:
        return [], {
            "provider": "openaq",
            "status": "unavailable",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": "OPENAQ_API_KEY is not configured.",
        }

    headers = {"X-API-Key": api_key}
    query_limit = 100
    if radius_km <= 25.0:
        loc_params: dict[str, Any] = {
            "coordinates": f"{latitude:.6f},{longitude:.6f}",
            "radius": int(max(100, round(radius_km * 1000))),
            "limit": query_limit,
        }
    else:
        loc_params = {
            "bbox": _bounding_box_param(latitude, longitude, radius_km),
            "limit": query_limit,
        }

    try:
        async with httpx.AsyncClient(timeout=settings.station_provider_timeout_seconds) as client:
            loc_resp = await _get_with_rate_limit(
                client,
                f"{settings.openaq_base_url}/locations",
                headers=headers,
                params=loc_params,
                max_retries=2,
            )
            if loc_resp is None:
                return [], {
                    "provider": "openaq",
                    "status": "error",
                    "stations_found": 0,
                    "stations_within_radius": 0,
                    "skipped_missing_coordinates": 0,
                    "message": "OpenAQ v3 rate limit exceeded (429) or no response received.",
                }
            if loc_resp.status_code in {401, 403}:
                return [], {
                    "provider": "openaq",
                    "status": "error",
                    "stations_found": 0,
                    "stations_within_radius": 0,
                    "skipped_missing_coordinates": 0,
                    "message": f"OpenAQ v3 authentication failed ({loc_resp.status_code}).",
                }
            if loc_resp.status_code != 200:
                return [], {
                    "provider": "openaq",
                    "status": "error",
                    "stations_found": 0,
                    "stations_within_radius": 0,
                    "skipped_missing_coordinates": 0,
                    "message": f"OpenAQ v3 /locations returned HTTP {loc_resp.status_code}.",
                }

            raw_locations = loc_resp.json().get("results") or []
            if not raw_locations:
                return [], {
                    "provider": "openaq",
                    "status": "empty",
                    "stations_found": 0,
                    "stations_within_radius": 0,
                    "skipped_missing_coordinates": 0,
                    "message": f"No OpenAQ stations found within {radius_km:.1f} km.",
                }

            stations: list[dict[str, Any]] = []
            sensor_maps: dict[str, dict[str, tuple[str, str]]] = {}
            skipped_missing_coords = 0

            for loc in raw_locations:
                coords = loc.get("coordinates") or {}
                s_lat = _safe_float(coords.get("latitude"))
                s_lon = _safe_float(coords.get("longitude"))
                if not _valid_coordinates(s_lat, s_lon):
                    skipped_missing_coords += 1
                    continue

                dist_km = round(haversine_km(latitude, longitude, float(s_lat), float(s_lon)), 2)
                if dist_km > radius_km:
                    continue

                loc_id = loc.get("id")
                station_id = f"openaq_{loc_id}"
                station_name = str(loc.get("name") or f"OpenAQ Station {loc_id}").strip()
                owner_name = ((loc.get("owner") or {}).get("name") or "").strip() or None
                upstream = ((loc.get("provider") or {}).get("name") or "").strip() or None
                is_monitor = loc.get("isMonitor")
                is_mobile = loc.get("isMobile")
                locality = (loc.get("locality") or "").strip() or None

                sensor_lookup: dict[str, tuple[str, str]] = {}
                avail_pollutants: list[str] = []
                for sensor in loc.get("sensors") or []:
                    if not isinstance(sensor, dict):
                        continue
                    param_obj = sensor.get("parameter") or {}
                    raw_param = str(param_obj.get("name") or "").strip().lower()
                    label = OPENAQ_STATION_POLLUTANT_LABELS.get(raw_param)
                    if not label:
                        continue
                    unit = str(param_obj.get("units") or "").strip()
                    sid = sensor.get("id")
                    if sid is not None:
                        sensor_lookup[str(sid)] = (label, unit)
                    if label not in avail_pollutants:
                        avail_pollutants.append(label)

                dt_last_raw = (loc.get("datetimeLast") or {}).get("utc")
                metadata_last_seen = normalize_timestamp(dt_last_raw) if dt_last_raw else None

                source_type = (
                    "government_monitoring_station"
                    if upstream and any(tag in upstream.upper() for tag in ("CPCB", "GPCB", "DPCC", "MPCB", "IITM", "SPCB", "CAAQM"))
                    else "monitoring_station"
                )

                attribution, license_str = _extract_license_and_attribution(loc)
                sensor_descriptors = [
                    {"id": sid_str, "pollutant": p_lbl, "unit": p_unit}
                    for sid_str, (p_lbl, p_unit) in sensor_lookup.items()
                ]
                sensor_maps[station_id] = sensor_lookup
                stations.append(
                    {
                        "station_id": station_id,
                        "provider_station_id": str(loc_id),
                        "station_name": station_name,
                        "provider": "openaq",
                        "upstream_provider": upstream,
                        "owner": owner_name,
                        "source_type": source_type,
                        "latitude": round(float(s_lat), 6),
                        "longitude": round(float(s_lon), 6),
                        "distance_km": dist_km,
                        "city": None,
                        "state": None,
                        "locality": locality,
                        "is_monitor": bool(is_monitor) if is_monitor is not None else None,
                        "is_mobile": bool(is_mobile) if is_mobile is not None else None,
                        "available_pollutants": avail_pollutants,
                        "sensors_count": len(sensor_lookup),
                        "station_metadata": {
                            "sensors": sensor_descriptors,
                            "attribution": attribution,
                            "license": license_str,
                        },
                        "reporting_pollutants": [],
                        "latest_measurements": {},
                        "latest_measurement_at": None,
                        "metadata_last_seen_at": metadata_last_seen,
                        "measurements_fetched": False,
                    }
                )

            stations.sort(key=lambda s: float(s["distance_km"]))

            if include_latest and stations:
                fetch_n = min(len(stations), max(1, limit), settings.station_latest_fetch_cap)
                sem = asyncio.Semaphore(4)

                async def _enrich_latest(st: dict[str, Any]) -> None:
                    loc_id = st["provider_station_id"]
                    s_map = sensor_maps.get(st["station_id"], {})
                    if not s_map:
                        st["measurements_fetched"] = True
                        return
                    async with sem:
                        try:
                            m_resp = await _get_with_rate_limit(
                                client,
                                f"{settings.openaq_base_url}/locations/{loc_id}/latest",
                                headers=headers,
                                params={"limit": 100},
                                max_retries=2,
                            )
                        except httpx.HTTPError as exc:
                            logger.warning("OpenAQ /latest failed for location %s: %s", loc_id, exc)
                            st["measurements_fetched"] = False
                            return

                    if m_resp is None or m_resp.status_code != 200:
                        st["measurements_fetched"] = False
                        return

                    st["measurements_fetched"] = True
                    latest_rows = m_resp.json().get("results") or []
                    readings: dict[str, dict[str, Any]] = {}
                    newest_ts: Optional[str] = None

                    for item in latest_rows:
                        sid = str(item.get("sensorsId") or "")
                        if sid not in s_map:
                            continue
                        pollutant_label, unit = s_map[sid]
                        raw_val = item.get("value")
                        if pollutant_label in {"PM2.5", "PM10", "NO2", "SO2", "CO", "O3"}:
                            clean_val, is_invalid = validate_pollutant_value(
                                pollutant_label, raw_val, unit=unit
                            )
                        else:
                            num = _safe_float(raw_val)
                            is_invalid = num is None or not math.isfinite(num) or num < 0.0
                            clean_val = round(num, 4) if (num is not None and not is_invalid) else None

                        if is_invalid or clean_val is None:
                            continue

                        dt_utc = (item.get("datetime") or {}).get("utc") or (
                            item.get("datetime") or {}
                        ).get("local")
                        obs_ts = normalize_timestamp(dt_utc)
                        if obs_ts is None:
                            continue

                        prev = readings.get(pollutant_label)
                        if prev is None or (prev.get("observed_at") or "") < obs_ts:
                            readings[pollutant_label] = {
                                "pollutant": pollutant_label,
                                "value": clean_val,
                                "unit": unit,
                                "observed_at": obs_ts,
                                "sensor_id": sid,
                            }
                        if newest_ts is None or obs_ts > newest_ts:
                            newest_ts = obs_ts

                    st["latest_measurements"] = readings
                    st["reporting_pollutants"] = sorted(readings.keys())
                    st["latest_measurement_at"] = newest_ts

                await asyncio.gather(*[_enrich_latest(st) for st in stations[:fetch_n]])

            return stations, {
                "provider": "openaq",
                "status": "ok" if stations else "empty",
                "stations_found": len(raw_locations),
                "stations_within_radius": len(stations),
                "skipped_missing_coordinates": skipped_missing_coords,
                "message": (
                    f"Discovered {len(stations)} OpenAQ station(s) within {radius_km:.1f} km."
                    if stations
                    else f"No OpenAQ stations within {radius_km:.1f} km had valid coordinates."
                ),
            }

    except httpx.TimeoutException:
        return [], {
            "provider": "openaq",
            "status": "error",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": "OpenAQ v3 request timed out.",
        }
    except httpx.HTTPError as exc:
        return [], {
            "provider": "openaq",
            "status": "error",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": f"OpenAQ v3 HTTP error: {exc}",
        }
    except Exception as exc:
        logger.exception("Unexpected OpenAQ station discovery failure: %s", exc)
        return [], {
            "provider": "openaq",
            "status": "error",
            "stations_found": 0,
            "stations_within_radius": 0,
            "skipped_missing_coordinates": 0,
            "message": f"OpenAQ discovery error: {exc}",
        }


async def fetch_openaq_historical_measurements(
    stations: list[dict[str, Any]],
    start_date: str,
    end_date: str,
    pollutants: Optional[list[str]] = None,
    max_stations: int = 5,
    max_pages_per_sensor: int = 10,
    resume_state: Optional[dict[str, Any]] = None,
    on_checkpoint: Optional[Any] = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], IngestionSourceReport]:
    """
    Download historical hourly ground-station observations from OpenAQ v3 across
    discovered stations with sensor filtering, pagination, rate-limit backoff,
    and per-sensor checkpointing for interrupt/resume safety.
    """
    api_key = settings.openaq_api_key
    state = dict(resume_state or {})
    completed_sensors: set[str] = set(state.get("completed_sensors") or [])

    if not api_key:
        return [], dict(state), IngestionSourceReport(
            source="openaq_v3",
            status="unavailable",
            message="OPENAQ_API_KEY is not configured.",
        )

    if not stations:
        return [], dict(state), IngestionSourceReport(
            source="openaq_v3",
            status="unavailable",
            message="No OpenAQ stations supplied for historical download.",
        )

    wanted_pollutants = (
        {p.strip().upper() for p in pollutants if p and p.strip()}
        if pollutants
        else set(OPENAQ_PARAM_MAP.values())
    )
    headers = {"X-API-Key": api_key}
    selected = stations[: max(1, max_stations)]
    raw_rows: list[dict[str, Any]] = []
    sensors_fetched = 0
    stations_succeeded: set[str] = set()
    sensor_errors: list[str] = []

    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        for st in selected:
            loc_id = str(st.get("provider_station_id") or "").strip()
            if not loc_id:
                continue

            station_meta = dict(st.get("station_metadata") or {})
            sensors_map = station_meta.get("sensors")
            if not isinstance(sensors_map, list) or not sensors_map:
                # Query OpenAQ location sensors if caller didn't pre-attach them
                loc_resp = await _get_with_rate_limit(
                    client,
                    f"{settings.openaq_base_url}/locations/{loc_id}/sensors",
                    headers=headers,
                    params={"limit": 100},
                )
                if loc_resp is not None and loc_resp.status_code == 200:
                    sensors_map = []
                    for s in loc_resp.json().get("results") or []:
                        p_obj = s.get("parameter") or {}
                        raw_p = str(p_obj.get("name") or "").strip().lower()
                        label = OPENAQ_STATION_POLLUTANT_LABELS.get(raw_p)
                        if label and s.get("id") is not None:
                            sensors_map.append(
                                {
                                    "id": str(s["id"]),
                                    "pollutant": label,
                                    "unit": str(p_obj.get("units") or ""),
                                }
                            )
                else:
                    code = loc_resp.status_code if loc_resp else "timeout/network"
                    sensor_errors.append(f"station {loc_id} sensors HTTP {code}")
                    continue

            upstream = str(st.get("upstream_provider") or st.get("provider") or "OpenAQ").strip()
            source_type = str(st.get("source_type") or "monitoring_station")
            attribution = str(st.get("owner") or upstream or st.get("station_name") or loc_id)
            license_str = str(station_meta.get("license") or "OpenAQ / Upstream Station Provider")

            for s_info in sensors_map:
                sid = str(s_info.get("id") or "").strip()
                pollutant_label = str(s_info.get("pollutant") or "").strip().upper()
                if not sid or not pollutant_label or pollutant_label not in wanted_pollutants:
                    continue

                checkpoint_token = f"{loc_id}:{sid}"
                if checkpoint_token in completed_sensors:
                    stations_succeeded.add(loc_id)
                    continue

                unit = str(s_info.get("unit") or "").strip()
                page = 1
                sensor_failed = False

                while page <= max(1, max_pages_per_sensor):
                    m_resp = await _get_with_rate_limit(
                        client,
                        f"{settings.openaq_base_url}/sensors/{sid}/hours",
                        headers=headers,
                        params={
                            "datetime_from": f"{start_date}T00:00:00Z",
                            "datetime_to": f"{end_date}T23:59:59Z",
                            "limit": 1000,
                            "page": page,
                        },
                    )
                    if m_resp is None or m_resp.status_code != 200:
                        code = m_resp.status_code if m_resp else "timeout/network"
                        sensor_errors.append(f"station {loc_id} sensor {sid} page {page}: {code}")
                        sensor_failed = True
                        break

                    items = m_resp.json().get("results") or []
                    if not items:
                        break

                    for item in items:
                        period = item.get("period") or {}
                        ts = (period.get("datetimeTo") or {}).get("utc") or (
                            period.get("datetimeFrom") or {}
                        ).get("utc")
                        if not ts:
                            continue
                        raw_rows.append(
                            {
                                "timestamp": ts,
                                "timezone": "UTC",
                                "provider": "openaq_v3",
                                "provider_station_id": loc_id,
                                "sensor_id": sid,
                                "pollutant": pollutant_label,
                                "value": item.get("value"),
                                "unit": unit,
                                "observation_category": "ground_station",
                                "measurement_type": source_type,
                                "source_attribution": attribution,
                                "source_license": license_str,
                            }
                        )

                    if len(items) < 1000:
                        break
                    page += 1

                if not sensor_failed:
                    sensors_fetched += 1
                    stations_succeeded.add(loc_id)
                    completed_sensors.add(checkpoint_token)
                    state["completed_sensors"] = sorted(completed_sensors)
                    if on_checkpoint is not None:
                        await on_checkpoint(dict(state))

    status = "ok"
    if not raw_rows and sensor_errors:
        status = "error"
    elif not raw_rows:
        status = "unavailable" if len(completed_sensors) == 0 else "ok"
    elif sensor_errors:
        status = "partial"

    msg_parts = [
        f"Collected {len(raw_rows)} OpenAQ historical observation rows across {len(stations_succeeded)} station(s) ({sensors_fetched} sensor(s))."
    ]
    if sensor_errors:
        msg_parts.append(f"Errors: {'; '.join(sensor_errors[:3])}")

    return raw_rows, state, IngestionSourceReport(
        source="openaq_v3",
        status=status,
        records_collected=len(raw_rows),
        stations_count=len(stations_succeeded),
        message=" ".join(msg_parts),
    )
