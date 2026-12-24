from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Optional
from zoneinfo import ZoneInfo

from app.core.logging import get_logger
from app.engines.exposure import calculate_personal_exposure
from app.engines.ventilation import simulate_indoor_air
from app.services.dashboard_service import get_unified_air_quality_dashboard

logger = get_logger(__name__)

_DURATION_PATTERN = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes)\b",
    re.IGNORECASE,
)


def _extract_duration_minutes(message: str, default: float = 60.0) -> float:
    match = _DURATION_PATTERN.search(message or "")
    if not match:
        return default
    value = float(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith("h"):
        return max(1.0, min(value * 60.0, 1440.0))
    return max(1.0, min(value, 1440.0))


def _detect_activity(message: str) -> tuple[str, float]:
    lower = (message or "").lower()
    if any(w in lower for w in ("run", "running", "jog", "cycling", "sprint", "sports", "vigorous")):
        return "vigorous", 2.7
    if any(w in lower for w in ("exercise", "workout", "gym")):
        return "exercising", 2.1
    if any(w in lower for w in ("walk", "walking", "stroll", "commute")):
        return "walking", 1.2
    if any(w in lower for w in ("rest", "sleep", "sitting", "desk", "indoor")):
        return "resting", 0.45
    return "light", 0.75


def classify_intents(message: str) -> set[str]:
    lower = (message or "").lower()
    intents: set[str] = set()

    if any(w in lower for w in ("window", "ventilat", "purifier", "hepa", "indoor", "room", "cadr", "ac ")):
        intents.add("indoor")
    if any(w in lower for w in ("forecast", "tomorrow", "later", "tonight", "best time", "go out", "when should", "hour")):
        intents.add("forecast")
    if any(w in lower for w in ("station", "monitor", "sensor", "nearest", "openaq", "cpcb", "gpcb")):
        intents.add("stations")
    if any(w in lower for w in ("exposure", "dose", "inhal", "walk", "run", "jog", "exercise", "mask", "n95", "outside")):
        intents.add("exposure")
    if any(w in lower for w in ("history", "historical", "trend", "past", "week", "yesterday", "average")):
        intents.add("history")
    if any(w in lower for w in ("current", "now", "today", "aqi", "naqi", "pm2.5", "pm25", "pm10", "air quality", "safe", "no2", "so2", "o3", "co")):
        intents.add("current")

    if not intents:
        intents.update({"current", "forecast"})
    return intents


async def gather_airza_context(
    *,
    message: str,
    location_name: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_id: Optional[int] = None,
) -> tuple[dict[str, Any], list[str]]:
    """
    Gather verified, real-time data from AIRZA's backend services and engines
    relevant to the user's question. Returns (context_dict, tools_used).
    """
    intents = classify_intents(message)
    tools_used: list[str] = []
    context: dict[str, Any] = {
        "requested_location": location_name,
        "intents": sorted(intents),
    }

    dashboard: dict[str, Any] = {}
    try:
        dashboard = await get_unified_air_quality_dashboard(
            location_id=location_id,
            latitude=latitude,
            longitude=longitude,
            q=None if (latitude is not None and longitude is not None) else (location_name or None),
            trend_days=7,
            station_limit=5,
            forecast_hours=24,
        )
        tools_used.append("dashboard.air_quality")
    except Exception as exc:
        logger.warning("Copilot dashboard fetch failed: %s", exc)
        context["dashboard_error"] = str(exc)

    selected = dashboard.get("selected_location") or {}
    context["location"] = {
        "name": selected.get("name") or location_name or "Selected location",
        "city": selected.get("city"),
        "state": selected.get("state"),
        "country": selected.get("country", "India"),
        "latitude": selected.get("latitude", latitude),
        "longitude": selected.get("longitude", longitude),
    }

    current = dashboard.get("current_air_quality") or {}
    pollutants = current.get("pollutants") or {}
    pm25 = _to_float(pollutants.get("pm25") or pollutants.get("PM2.5"))
    pm10 = _to_float(pollutants.get("pm10") or pollutants.get("PM10"))

    raw_naqi = current.get("naqi")
    naqi_dict = raw_naqi if isinstance(raw_naqi, dict) else {}
    raw_aqi = current.get("aqi")
    aqi_dict = raw_aqi if isinstance(raw_aqi, dict) else {}

    resolved_aqi = (
        naqi_dict.get("aqi")
        if naqi_dict.get("aqi") is not None
        else (raw_naqi if isinstance(raw_naqi, (int, float)) else (
            aqi_dict.get("aqi") if aqi_dict.get("aqi") is not None else (raw_aqi if isinstance(raw_aqi, (int, float)) else None)
        ))
    )
    resolved_category = (
        naqi_dict.get("category")
        or aqi_dict.get("category")
        or current.get("category")
        or current.get("aqi_category")
    )
    resolved_dominant = (
        naqi_dict.get("dominant_pollutant")
        or aqi_dict.get("dominant_pollutant")
        or current.get("dominant_pollutant")
    )

    context["current_air_quality"] = {
        "aqi": resolved_aqi,
        "naqi": resolved_aqi,
        "category": resolved_category,
        "dominant_pollutant": resolved_dominant,
        "pollutants": pollutants,
        "source": current.get("source"),
        "station_name": current.get("station_name"),
        "data_freshness": current.get("data_freshness"),
        "data_quality_status": current.get("data_quality_status"),
        "observed_at": current.get("observed_at") or current.get("timestamp"),
    }

    stations_summary = dashboard.get("nearby_stations_summary") or {}
    stations = stations_summary.get("stations") or []
    context["nearby_stations"] = {
        "total_stations": stations_summary.get("total_stations", len(stations)),
        "usable_stations_count": stations_summary.get("usable_stations_count", 0),
        "top_stations": [
            {
                "name": s.get("name") or s.get("station_name"),
                "provider": s.get("provider"),
                "distance_km": s.get("distance_km"),
                "status": s.get("data_status") or s.get("status"),
                "pollutants": s.get("pollutants") or s.get("parameters"),
            }
            for s in stations[:5]
        ],
    }
    if stations:
        tools_used.append("stations.nearby")

    forecast_summary = dashboard.get("forecast_summary") or {}
    hourly = forecast_summary.get("hourly") or []
    now_ist = _now_ist()
    today_ahead_best, next_day_best, cleaner_hour_ahead = _analyze_forecast_windows(
        hourly, now_ist=now_ist
    )
    context["forecast_24h"] = {
        "current_local_time": now_ist.strftime("%Y-%m-%d %H:%M"),
        "source": forecast_summary.get("source"),
        "min_predicted_aqi": forecast_summary.get("min_predicted_aqi"),
        "max_predicted_aqi": forecast_summary.get("max_predicted_aqi"),
        "today_ahead_best": today_ahead_best,
        "next_day_best": next_day_best,
        "cleaner_hour_ahead": cleaner_hour_ahead,
    }
    if hourly:
        tools_used.append("forecast.hourly")

    trend = dashboard.get("historical_trend_summary") or {}
    points = trend.get("points") or []
    context["historical_trend"] = {
        "start_date": trend.get("start_date"),
        "end_date": trend.get("end_date"),
        "points_count": len(points),
        "recent_points": points[-5:],
    }
    if "history" in intents and points:
        tools_used.append("history.daily")

    notices = dashboard.get("data_quality_notices") or []
    if notices:
        context["data_quality_notices"] = notices

    if "indoor" in intents and pm25 is not None:
        try:
            sim_open = simulate_indoor_air(
                outdoor_pm25=pm25,
                outdoor_pm10=pm10,
                windows_open=True,
                purifier_cadr=0.0,
                duration_minutes=60,
            )
            sim_closed_purifier = simulate_indoor_air(
                outdoor_pm25=pm25,
                outdoor_pm10=pm10,
                windows_open=False,
                purifier_cadr=260.0,
                duration_minutes=60,
            )
            context["indoor_simulation"] = {
                "windows_open_60m": {
                    "final_pm25": sim_open.final_pm25,
                    "final_aqi": sim_open.final_aqi,
                    "verdict": sim_open.ventilation_verdict,
                    "guidance": sim_open.guidance,
                },
                "windows_closed_with_hepa_260_cadr_60m": {
                    "final_pm25": sim_closed_purifier.final_pm25,
                    "final_aqi": sim_closed_purifier.final_aqi,
                    "time_to_safe_minutes": sim_closed_purifier.time_to_safe_minutes,
                },
            }
            tools_used.append("engine.indoor_ventilation")
        except Exception as exc:
            logger.warning("Copilot indoor simulation failed: %s", exc)

    if "exposure" in intents and pm25 is not None:
        try:
            duration_min = _extract_duration_minutes(message, default=60.0)
            activity_name, rate = _detect_activity(message)
            exp_res = calculate_personal_exposure(
                pm25=pm25,
                pm10=pm10 if pm10 is not None else round(pm25 * 1.75, 1),
                duration_minutes=duration_min,
                inhalation_rate_m3_per_hour=rate,
            )
            pm25_exp = exp_res["PM2.5"]
            context["exposure_estimate"] = {
                "activity": activity_name,
                "duration_minutes": duration_min,
                "inhalation_rate_m3_per_hour": rate,
                "pm25_ug_m3": pm25,
                "pm25_dose_ug_h_m3": pm25_exp.concentration_time_exposure,
                "pm25_inhaled_mg": pm25_exp.inhaled_mass_mg,
                "who_24h_pm25_ratio": round(pm25_exp.concentration_time_exposure / 360.0, 3),
            }
            tools_used.append("engine.personal_exposure")
        except Exception as exc:
            logger.warning("Copilot exposure calculation failed: %s", exc)

    return context, tools_used


def _now_ist() -> datetime:
    try:
        return datetime.now(ZoneInfo("Asia/Kolkata"))
    except Exception:
        return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def _parse_forecast_dt(raw: Any, tz: Any) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=tz)
        return dt.astimezone(tz)
    except ValueError:
        return None


def _analyze_forecast_windows(
    hourly: list[dict[str, Any]],
    *,
    now_ist: datetime,
) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """
    Return:
      - today_ahead_best: top daytime (6 AM - 10 PM) hours still ahead today
      - next_day_best: best daytime hour tomorrow if no hours remain today
      - cleaner_hour_ahead: earliest upcoming hour (6 AM - 10 PM) with AQI <= 100, or best ahead
    """
    today = now_ist.date()
    today_candidates: list[tuple[datetime, dict[str, Any]]] = []
    tomorrow_candidates: list[tuple[datetime, dict[str, Any]]] = []

    for h in hourly:
        if h.get("aqi") is None:
            continue
        dt = _parse_forecast_dt(h.get("timestamp") or h.get("time"), now_ist.tzinfo)
        if dt is None or dt <= now_ist:
            continue
        if not (6 <= dt.hour < 22):
            continue
        entry = {
            "time": dt.isoformat(),
            "hour": dt.hour,
            "aqi": h.get("aqi"),
            "pm25": h.get("pm25"),
        }
        if dt.date() == today:
            today_candidates.append((dt, entry))
        elif dt.date() > today:
            tomorrow_candidates.append((dt, entry))

    today_sorted = [
        item[1] for item in sorted(today_candidates, key=lambda x: (float(x[1]["aqi"]), x[0]))
    ]
    tomorrow_sorted = [
        item[1] for item in sorted(tomorrow_candidates, key=lambda x: (float(x[1]["aqi"]), x[0]))
    ]

    cleaner = None
    for _, entry in today_candidates:
        if float(entry["aqi"]) <= 100:
            cleaner = entry
            break
    if cleaner is None and today_sorted:
        cleaner = today_sorted[0]

    return today_sorted[:3], (tomorrow_sorted[0] if tomorrow_sorted else None), cleaner


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(val)
        return num if num >= 0 else None
    except (TypeError, ValueError):
        return None
