from __future__ import annotations

import asyncio
import json
import math
import time
from pathlib import Path
from typing import Any, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.engines.location_intelligence import (
    ParsedLocationQuery,
    parse_location_query,
    rank_location_candidates,
)

logger = get_logger(__name__)

# Backward-compatible constant
GEOCODING_URL = settings.openmeteo_geocoding_url


class _GeocodingCache:
    """In-memory + disk-backed TTL cache to honor Nominatim rate limits."""

    def __init__(self, cache_path: Path, ttl_seconds: int) -> None:
        self._path = cache_path
        self._ttl = ttl_seconds
        self._data: dict[str, dict[str, Any]] = {}
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = raw
        except Exception as exc:
            logger.warning("Failed reading geocoding cache: %s", exc)
            self._data = {}

    def get(self, key: str) -> Optional[Any]:
        self._ensure_loaded()
        entry = self._data.get(key)
        if not entry:
            return None
        expires_at = float(entry.get("expires_at", 0.0))
        if time.time() > expires_at:
            self._data.pop(key, None)
            return None
        return entry.get("payload")

    def set(self, key: str, payload: Any) -> None:
        self._ensure_loaded()
        self._data[key] = {
            "expires_at": time.time() + self._ttl,
            "payload": payload,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed writing geocoding cache: %s", exc)


_geo_cache = _GeocodingCache(
    cache_path=settings.geocoding_cache_path,
    ttl_seconds=settings.geocoding_cache_ttl_seconds,
)
_nominatim_lock = asyncio.Lock()
_last_nominatim_call_monotonic: float = 0.0


async def _respect_nominatim_rate_limit() -> None:
    """Enforce >= 1.1s between outbound Nominatim HTTP requests."""
    global _last_nominatim_call_monotonic
    async with _nominatim_lock:
        now = time.monotonic()
        elapsed = now - _last_nominatim_call_monotonic
        wait_for = settings.nominatim_min_interval_seconds - elapsed
        if wait_for > 0:
            await asyncio.sleep(wait_for)
        _last_nominatim_call_monotonic = time.monotonic()


def _map_nominatim_item(item: dict[str, Any]) -> Optional[dict[str, Any]]:
    try:
        lat = float(item["lat"])
        lon = float(item["lon"])
    except (KeyError, TypeError, ValueError):
        return None

    addr = item.get("address") or {}
    name = (
        item.get("name")
        or addr.get("suburb")
        or addr.get("neighbourhood")
        or addr.get("city_district")
        or addr.get("city")
        or addr.get("town")
        or addr.get("village")
        or addr.get("state_district")
        or addr.get("state")
        or "Unknown"
    )
    city = (
        addr.get("city")
        or addr.get("town")
        or addr.get("municipality")
        or addr.get("village")
        or (addr.get("state_district") if item.get("addresstype") == "city" else None)
    )
    district = addr.get("state_district") or addr.get("county")
    state = addr.get("state")
    country = addr.get("country") or "India"
    country_code = str(addr.get("country_code") or "in").upper()
    loc_type = str(item.get("addresstype") or item.get("type") or "locality")

    importance = item.get("importance")
    try:
        imp_val = float(importance) if importance is not None else 0.3
    except (TypeError, ValueError):
        imp_val = 0.3

    return {
        "name": str(name),
        "display_name": item.get("display_name"),
        "city": city,
        "district": district,
        "state": state,
        "country": country,
        "country_code": country_code,
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "location_type": loc_type,
        "provider": "nominatim",
        "_importance": min(1.0, max(0.0, imp_val)),
    }


def _map_openmeteo_item(item: dict[str, Any]) -> Optional[dict[str, Any]]:
    try:
        lat = float(item["latitude"])
        lon = float(item["longitude"])
    except (KeyError, TypeError, ValueError):
        return None

    pop = float(item.get("population") or 0)
    imp = min(1.0, math.log10(max(pop, 10.0)) / 7.5)
    fcode = str(item.get("feature_code") or "").upper()
    loc_type = (
        "city"
        if fcode.startswith("PPLC") or fcode.startswith("PPLA") or pop >= 100000
        else "town"
    )
    parts = [p for p in (item.get("name"), item.get("admin2"), item.get("admin1"), item.get("country")) if p]

    return {
        "name": str(item["name"]),
        "display_name": ", ".join(parts),
        "city": str(item["name"]),
        "district": item.get("admin2"),
        "state": item.get("admin1"),
        "country": item.get("country") or "India",
        "country_code": str(item.get("country_code") or "IN").upper(),
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "location_type": loc_type,
        "provider": "open_meteo",
        "_importance": imp,
    }


async def _query_nominatim(
    client: httpx.AsyncClient,
    query: str,
    country_code: str,
    limit: int = 8,
) -> list[dict[str, Any]]:
    await _respect_nominatim_rate_limit()
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept": "application/json",
    }
    params = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": limit,
        "countrycodes": country_code.lower(),
    }
    resp = await client.get(
        settings.nominatim_search_url,
        params=params,
        headers=headers,
    )
    resp.raise_for_status()
    rows = resp.json() or []
    mapped = [_map_nominatim_item(r) for r in rows]
    return [m for m in mapped if m is not None]


async def _query_openmeteo_geocoding(
    client: httpx.AsyncClient,
    query: str,
    country_code: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    params = {
        "name": query,
        "count": limit,
        "language": "en",
        "format": "json",
        "countryCode": country_code.upper(),
    }
    resp = await client.get(settings.openmeteo_geocoding_url, params=params)
    resp.raise_for_status()
    rows = resp.json().get("results") or []
    mapped = [_map_openmeteo_item(r) for r in rows]
    return [m for m in mapped if m is not None]


async def search_locations(
    query: str,
    limit: int = 5,
    country_code: str = "IN",
) -> dict[str, Any]:
    """
    Search Indian cities, districts, towns, and localities using Nominatim
    with Open-Meteo fallback, intelligent hierarchy ranking, and TTL caching.
    """
    parsed: ParsedLocationQuery = parse_location_query(query)
    cache_key = f"search:{country_code.upper()}:{parsed.normalized_key}:{limit}"

    cached_results = _geo_cache.get(cache_key)
    if cached_results is not None:
        return {
            "query": parsed.raw_query,
            "cached": True,
            "results": cached_results[:limit],
        }

    raw_candidates: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=12.0) as client:
        # 1. Try Nominatim across ordered query components (full query -> locality+city -> primary)
        nominatim_queries = (
            parsed.lookup_queries[:2]
            if parsed.parent_terms
            else (parsed.raw_query,)
        )
        for q in nominatim_queries:
            try:
                hits = await _query_nominatim(
                    client, query=q, country_code=country_code, limit=8
                )
                raw_candidates.extend(hits)
                # Stop early if we already found a strong locality+parent match
                if hits and parsed.parent_terms:
                    p_low = parsed.primary_term.casefold()
                    parent_low = parsed.parent_terms[0].casefold()
                    if any(
                        p_low in str(h.get("name", "")).casefold()
                        and parent_low in str(h.get("display_name", "")).casefold()
                        for h in hits
                    ):
                        break
            except Exception as exc:
                logger.warning("Nominatim search failed for '%s': %s", q, exc)

        # 2. Fallback / enrichment with Open-Meteo Geocoding
        need_openmeteo = len(raw_candidates) == 0 or not parsed.parent_terms
        if need_openmeteo:
            om_query = parsed.primary_term if len(raw_candidates) > 0 else (
                parsed.parent_terms[0] if parsed.parent_terms and not raw_candidates else parsed.raw_query
            )
            # For simple queries, query directly; for failed locality queries try primary then parent
            om_attempts = [parsed.raw_query] if not parsed.parent_terms else [parsed.primary_term, parsed.parent_terms[0]]
            for q in om_attempts:
                try:
                    om_hits = await _query_openmeteo_geocoding(
                        client, query=q, country_code=country_code, limit=8
                    )
                    raw_candidates.extend(om_hits)
                    if om_hits and not parsed.parent_terms:
                        break
                except Exception as exc:
                    logger.warning("Open-Meteo geocoding failed for '%s': %s", q, exc)
                if raw_candidates and parsed.parent_terms and q == parsed.primary_term:
                    # Only fall back to parent city if primary term gave zero candidates anywhere
                    continue

    if not raw_candidates:
        raise ValueError(f"Location '{parsed.raw_query}' was not found.")

    ranked = rank_location_candidates(
        raw_candidates,
        parsed=parsed,
        preferred_country_code=country_code,
        limit=limit,
    )
    if not ranked:
        raise ValueError(f"Location '{parsed.raw_query}' was not found.")

    _geo_cache.set(cache_key, ranked)
    return {
        "query": parsed.raw_query,
        "cached": False,
        "results": ranked,
    }


async def reverse_geocode(latitude: float, longitude: float) -> dict[str, Any]:
    """
    Resolve browser GPS coordinates into standardized Indian location metadata
    using Nominatim reverse geocoding with TTL caching and rate limiting.
    """
    if not (-90.0 <= latitude <= 90.0) or not (-180.0 <= longitude <= 180.0):
        raise ValueError("Latitude/longitude coordinates are out of valid bounds.")

    cache_key = f"reverse:{latitude:.3f}:{longitude:.3f}"
    cached = _geo_cache.get(cache_key)
    if cached is not None:
        return {"cached": True, "location": cached}

    async with httpx.AsyncClient(timeout=12.0) as client:
        await _respect_nominatim_rate_limit()
        headers = {
            "User-Agent": settings.nominatim_user_agent,
            "Accept": "application/json",
        }
        resp = await client.get(
            settings.nominatim_reverse_url,
            params={
                "lat": latitude,
                "lon": longitude,
                "format": "jsonv2",
                "addressdetails": 1,
                "zoom": 14,
            },
            headers=headers,
        )
        resp.raise_for_status()
        raw = resp.json()

    if not raw or raw.get("error"):
        raise ValueError("Unable to reverse-geocode the provided coordinates.")

    mapped = _map_nominatim_item(raw)
    if mapped is None:
        raise ValueError("Reverse geocoding returned invalid coordinates.")

    # Preserve exact user coordinates while attaching standardized place names
    mapped["latitude"] = round(float(latitude), 6)
    mapped["longitude"] = round(float(longitude), 6)
    mapped["relevance_score"] = 100.0
    clean = {k: v for k, v in mapped.items() if not k.startswith("_")}

    _geo_cache.set(cache_key, clean)
    return {"cached": False, "location": clean}


async def get_coordinates(city: str, country_code: str = "IN") -> dict:
    """
    Backward-compatible helper used by existing endpoints (e.g. /air-quality/current).
    Uses ranked search_locations rather than blindly picking the first API result.
    """
    search_res = await search_locations(query=city, limit=3, country_code=country_code)
    top = search_res["results"][0]
    return {
        "city": top.get("city") or top["name"],
        "name": top["name"],
        "district": top.get("district"),
        "state": top.get("state"),
        "country": top.get("country"),
        "latitude": top["latitude"],
        "longitude": top["longitude"],
    }
