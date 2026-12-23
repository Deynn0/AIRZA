from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Optional

from app.processing.validation import haversine_km

LOCALITY_TYPES = {
    "suburb",
    "neighbourhood",
    "neighborhood",
    "quarter",
    "locality",
    "borough",
    "city_district",
    "residential",
    "commercial",
    "industrial",
    "village",
    "ward",
}

CITY_TYPES = {
    "city",
    "town",
    "municipality",
    "administrative",
    "state_district",
    "county",
    "district",
    "state",
}


@dataclass(frozen=True)
class ParsedLocationQuery:
    raw_query: str
    normalized_key: str
    primary_term: str
    parent_terms: tuple[str, ...]
    lookup_queries: tuple[str, ...]


def parse_location_query(query: str) -> ParsedLocationQuery:
    """
    Parse free-text Indian city, district, town, or comma-separated locality queries.

    Example:
      "Maninagar, Ahmedabad" -> primary="Maninagar", parents=("Ahmedabad",)
    """
    cleaned = re.sub(r"\s+", " ", (query or "").strip())
    if len(cleaned) < 2:
        raise ValueError("Location query must be at least 2 characters long.")

    parts = [re.sub(r"\s+", " ", p.strip()) for p in cleaned.split(",") if p.strip()]
    if not parts:
        raise ValueError("Location query cannot be empty.")

    primary = parts[0]
    parents = tuple(parts[1:])

    lookups: list[str] = []
    if parents:
        lookups.append(f"{primary}, {', '.join(parents)}")
        lookups.append(f"{primary} {' '.join(parents)}")
        lookups.append(primary)
        # Keep parent city as last-resort fallback if locality returns nothing
        lookups.append(parents[0])
    else:
        lookups.append(cleaned)

    # Deduplicate preserving order
    dedup_lookups: list[str] = []
    seen_q: set[str] = set()
    for item in lookups:
        k = item.casefold()
        if k not in seen_q:
            seen_q.add(k)
            dedup_lookups.append(item)

    norm_key = "|".join([primary.casefold(), *(p.casefold() for p in parents)])
    return ParsedLocationQuery(
        raw_query=cleaned,
        normalized_key=norm_key,
        primary_term=primary,
        parent_terms=parents,
        lookup_queries=tuple(dedup_lookups),
    )


def _norm_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def score_location_candidate(
    candidate: dict[str, Any],
    parsed: ParsedLocationQuery,
    preferred_country_code: str = "IN",
) -> float:
    """
    Compute relevance score for a geocoding candidate based on:
      - Country match (India prioritized)
      - Exact/prefix match on primary term
      - Parent city/district/state alignment
      - Administrative hierarchy suitability (locality vs city)
      - Provider importance / population signal
    """
    score = 0.0
    country_code = str(candidate.get("country_code") or "").upper()
    if country_code == preferred_country_code.upper():
        score += 40.0
    else:
        score -= 60.0

    name_norm = _norm_text(candidate.get("name"))
    primary_norm = parsed.primary_term.casefold()
    raw_norm = parsed.raw_query.casefold()

    city_norm = _norm_text(candidate.get("city"))
    district_norm = _norm_text(candidate.get("district"))
    state_norm = _norm_text(candidate.get("state"))
    display_norm = _norm_text(candidate.get("display_name"))

    if name_norm == primary_norm:
        score += 45.0
    elif name_norm.startswith(primary_norm):
        score += 24.0
    elif primary_norm in name_norm:
        score += 14.0
    elif primary_norm in display_norm:
        score += 6.0

    if name_norm == raw_norm:
        score += 10.0

    # Parent hierarchy verification (e.g. "Ahmedabad" in "Maninagar, Ahmedabad")
    if parsed.parent_terms:
        matched_parents = 0
        for p in parsed.parent_terms:
            p_norm = p.casefold()
            if (
                p_norm == city_norm
                or p_norm in city_norm
                or p_norm in district_norm
                or p_norm in state_norm
                or p_norm in display_norm
            ):
                matched_parents += 1
        if matched_parents > 0:
            score += 35.0 * (matched_parents / len(parsed.parent_terms))
        else:
            score -= 25.0

    loc_type = _norm_text(candidate.get("location_type"))
    if parsed.parent_terms:
        if loc_type in LOCALITY_TYPES:
            score += 18.0
        elif loc_type in CITY_TYPES:
            score += 6.0
    else:
        if loc_type in CITY_TYPES:
            score += 18.0
        elif loc_type in LOCALITY_TYPES:
            score += 8.0

    importance = candidate.get("_importance")
    if isinstance(importance, (int, float)):
        score += min(12.0, max(0.0, float(importance) * 12.0))

    return round(score, 2)


def rank_location_candidates(
    candidates: list[dict[str, Any]],
    parsed: ParsedLocationQuery,
    preferred_country_code: str = "IN",
    limit: int = 5,
    dedup_radius_km: float = 1.5,
) -> list[dict[str, Any]]:
    """Score, deduplicate nearby coordinates, and sort candidates descending."""
    if not candidates:
        return []

    scored: list[dict[str, Any]] = []
    for cand in candidates:
        item = dict(cand)
        item["relevance_score"] = score_location_candidate(
            item,
            parsed=parsed,
            preferred_country_code=preferred_country_code,
        )
        scored.append(item)

    scored.sort(
        key=lambda c: (
            c["relevance_score"],
            1 if c.get("city") else 0,
            1 if c.get("state") else 0,
        ),
        reverse=True,
    )

    deduped: list[dict[str, Any]] = []
    for cand in scored:
        lat = float(cand["latitude"])
        lon = float(cand["longitude"])
        is_dup = False
        for existing in deduped:
            if (
                haversine_km(lat, lon, float(existing["latitude"]), float(existing["longitude"]))
                <= dedup_radius_km
                and _norm_text(cand.get("name")) == _norm_text(existing.get("name"))
            ):
                is_dup = True
                break
        if not is_dup:
            cand_clean = {k: v for k, v in cand.items() if not k.startswith("_")}
            deduped.append(cand_clean)
        if len(deduped) >= max(1, limit):
            break

    return deduped


CORE_NAQI_POLLUTANTS: tuple[str, ...] = ("PM2.5", "PM10", "NO2", "SO2", "CO", "O3")


def evaluate_station_data_quality(
    station: dict[str, Any],
    stale_threshold_hours: float = 24.0,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """
    Separate station metadata from actual observed measurements and evaluate
    freshness and core NAQI pollutant coverage without inflating metadata into live status.
    """
    ref_now = now_utc or datetime.now(timezone.utc)
    available = list(station.get("available_pollutants") or [])
    reporting = list(station.get("reporting_pollutants") or [])
    latest_measurements = dict(station.get("latest_measurements") or {})
    latest_ts_raw = station.get("latest_measurement_at")
    measurements_fetched = bool(station.get("measurements_fetched", True))

    age_hours: Optional[float] = None
    if latest_ts_raw:
        try:
            dt = datetime.fromisoformat(str(latest_ts_raw).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            delta_hrs = (ref_now - dt.astimezone(timezone.utc)).total_seconds() / 3600.0
            age_hours = round(max(0.0, delta_hrs), 2)
        except ValueError:
            age_hours = None

    has_valid_measurements = bool(latest_measurements and reporting and age_hours is not None)
    if not measurements_fetched:
        status = "measurements_not_fetched"
        is_usable = False
    elif has_valid_measurements:
        if age_hours is not None and age_hours <= stale_threshold_hours:
            status = "live_reporting"
            is_usable = True
        else:
            status = "stale_measurements"
            is_usable = False
    elif available:
        status = "metadata_only" if not latest_ts_raw else "missing_measurements"
        is_usable = False
    else:
        status = "missing_measurements"
        is_usable = False

    core_basis = reporting if reporting else []
    core_hits = len([p for p in CORE_NAQI_POLLUTANTS if p in core_basis])
    coverage_ratio = round(core_hits / len(CORE_NAQI_POLLUTANTS), 2)

    enriched = dict(station)
    enriched["measurement_age_hours"] = age_hours
    enriched["data_availability_status"] = status
    enriched["is_reporting_usable_data"] = is_usable
    enriched["coverage_ratio"] = coverage_ratio
    enriched.setdefault(
        "aqi_methodology_note",
        (
            "Station AQI is not derived from raw or incomplete feeds; CPCB NAQI requires "
            "validated 24h/8h averaging and >= 3 pollutants including PM2.5 or PM10."
        ),
    )
    enriched.pop("measurements_fetched", None)
    return enriched


def rank_nearby_stations(
    stations: list[dict[str, Any]],
    limit: int = 15,
    stale_threshold_hours: float = 24.0,
    now_utc: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """
    Evaluate quality/freshness for each discovered station and sort strictly by
    distance ascending, breaking identical distances by reporting pollutant count
    and metadata sensor count.
    """
    evaluated = [
        evaluate_station_data_quality(
            s,
            stale_threshold_hours=stale_threshold_hours,
            now_utc=now_utc,
        )
        for s in stations
    ]
    evaluated.sort(
        key=lambda s: (
            float(s["distance_km"]),
            -len(s.get("reporting_pollutants") or []),
            -len(s.get("available_pollutants") or []),
            str(s.get("station_name") or "").casefold(),
        )
    )
    return evaluated[: max(1, limit)]
