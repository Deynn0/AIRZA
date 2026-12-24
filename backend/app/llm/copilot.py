from __future__ import annotations

from typing import Any, Optional

from app.core.logging import get_logger
from app.llm.client import LLMClientError, generate_llm_reply, get_llm_status
from app.llm.guardrails import (
    MAX_HISTORY_TURNS,
    apply_response_guardrails,
    check_user_message,
)
from app.llm.prompts import SYSTEM_PROMPT, build_grounded_user_prompt
from app.llm.tools import gather_airza_context

logger = get_logger(__name__)


async def run_copilot_chat(
    *,
    message: str,
    location_name: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_id: Optional[int] = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    guard = check_user_message(message)
    if not guard.allowed:
        return {
            "reply": guard.reason or "I can only answer air-quality questions.",
            "mode": "guardrail",
            "provider": None,
            "model": None,
            "tools_used": [],
            "location": {"name": location_name} if location_name else None,
            "context_summary": {},
            "notices": [],
            "suggested_followups": [
                "Current AQI?",
                "Best time to go out today?",
                "Should I open windows or run a purifier?",
            ],
        }

    context, tools_used = await gather_airza_context(
        message=guard.sanitized_message,
        location_name=location_name,
        latitude=latitude,
        longitude=longitude,
        location_id=location_id,
    )

    for notice in list(context.get("data_quality_notices") or []):
        logger.info("Copilot internal context notice: %s", notice)

    trimmed_history = (history or [])[-MAX_HISTORY_TURNS:]
    llm_status = get_llm_status()

    mode = "data_grounded"
    provider: Optional[str] = None
    model: Optional[str] = None
    reply_text = ""

    if llm_status.configured:
        try:
            user_prompt = build_grounded_user_prompt(guard.sanitized_message, context)
            reply_text, provider, model = await generate_llm_reply(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                history=trimmed_history,
            )
            mode = "llm"
        except LLMClientError as exc:
            logger.warning("LLM call failed, falling back to data-grounded summary: %s", exc)
            reply_text = _synthesize_data_grounded_reply(context)
    else:
        logger.info("Copilot running in data-grounded mode (no LLM API key configured).")
        reply_text = _synthesize_data_grounded_reply(context)

    reply_text = apply_response_guardrails(
        reply_text,
        medical_notice=guard.medical_notice,
    )

    return {
        "reply": reply_text,
        "mode": mode,
        "provider": provider,
        "model": model,
        "tools_used": tools_used,
        "location": context.get("location"),
        "context_summary": _build_context_summary(context),
        "notices": [],
        "suggested_followups": _suggest_followups(context),
    }


def _format_12h(hour_24: int) -> str:
    period = "AM" if hour_24 < 12 else "PM"
    h = hour_24 % 12
    if h == 0:
        h = 12
    return f"{h} {period}"


def _format_hour_window(hour_24: int) -> str:
    start_period = "AM" if hour_24 < 12 else "PM"
    end_h24 = (hour_24 + 1) % 24
    end_period = "AM" if end_h24 < 12 else "PM"
    start_h = hour_24 % 12 or 12
    end_h = end_h24 % 12 or 12
    if start_period == end_period:
        return f"between {start_h} and {end_h} {end_period}"
    return f"between {start_h} {start_period} and {end_h} {end_period}"


def _synthesize_data_grounded_reply(context: dict[str, Any]) -> str:
    loc = context.get("location") or {}
    loc_label = loc.get("name") or "your location"
    intents = set(context.get("intents") or [])
    cur = context.get("current_air_quality") or {}
    fc = context.get("forecast_24h") or {}
    stations = context.get("nearby_stations") or {}
    indoor = context.get("indoor_simulation")
    exposure = context.get("exposure_estimate")
    trend = context.get("historical_trend") or {}

    raw_aqi = cur.get("naqi") if cur.get("naqi") is not None else cur.get("aqi")
    if isinstance(raw_aqi, dict):
        aqi_val = raw_aqi.get("aqi")
        cat = cur.get("category") or raw_aqi.get("category")
        dominant = cur.get("dominant_pollutant") or raw_aqi.get("dominant_pollutant")
    else:
        aqi_val = raw_aqi
        cat = cur.get("category")
        dominant = cur.get("dominant_pollutant")
    pollutants = cur.get("pollutants") or {}
    pm25 = pollutants.get("pm25") if pollutants.get("pm25") is not None else pollutants.get("PM2.5")

    # 1. Indoor / Windows / Purifier (based on current AQI + forecast)
    if "indoor" in intents:
        if aqi_val is None and pm25 is None:
            return f"Current air quality data for {loc_label} is unavailable right now."
        is_clean_now = (
            (aqi_val is not None and float(aqi_val) <= 100)
            or (aqi_val is None and pm25 is not None and float(pm25) <= 60)
        )
        cleaner = fc.get("cleaner_hour_ahead")
        if is_clean_now:
            aqi_text = f"AQI is {aqi_val} ({cat})" if aqi_val is not None else f"PM2.5 is {pm25} µg/m³"
            return f"You can open your windows now for fresh air. {aqi_text} in {loc_label}."

        if cleaner and cleaner.get("hour") is not None:
            check_time = _format_12h(int(cleaner["hour"]))
            return f"Keep windows closed for now and run your purifier. Check again around {check_time}."
        if indoor and (indoor.get("windows_closed_with_hepa_260_cadr_60m") or {}).get("final_pm25") is not None:
            return "Keep windows closed for now and run your purifier. Outdoor air is expected to stay elevated today."
        return "Keep windows closed for now and run your purifier. Limit indoor smoke or cooking fumes."

    # 2. Personal exposure
    if "exposure" in intents:
        if not exposure:
            return f"Exposure could not be calculated because current PM2.5 data for {loc_label} is unavailable."
        dur = int(round(exposure["duration_minutes"]))
        act = exposure["activity"]
        inhaled = exposure["pm25_inhaled_mg"]
        advice = _aqi_advice(aqi_val, pm25)
        return f"A {dur}-minute {act} exposes you to {inhaled} mg of PM2.5. {advice}".strip()

    # 3. Forecast / Best time to go out today (only hours ahead, 6 AM - 10 PM)
    if "forecast" in intents:
        today_best = fc.get("today_ahead_best") or []
        if today_best:
            top = today_best[0]
            window_str = _format_hour_window(int(top["hour"]))
            fc_aqi = top["aqi"]
            if float(fc_aqi) > 150:
                return f"Go out {window_str}. The forecast AQI is {fc_aqi} then, so wear a mask."
            return f"Go out {window_str}. The forecast AQI is {fc_aqi} then."

        next_day = fc.get("next_day_best")
        if next_day and next_day.get("hour") is not None:
            window_str = _format_hour_window(int(next_day["hour"]))
            return f"No daytime hours remain today between 6 AM and 10 PM. Tomorrow, go out {window_str} when forecast AQI is {next_day['aqi']}."
        return f"Hourly forecast data for {loc_label} is unavailable right now."

    # 4. Monitoring stations
    if "stations" in intents:
        top = stations.get("top_stations") or []
        if not top:
            return f"No nearby monitoring stations were found for {loc_label}."
        nearest = top[0]
        name = nearest.get("name") or "Nearby station"
        dist = nearest.get("distance_km")
        total = stations.get("total_stations", len(top))
        dist_part = f" ({dist} km away)" if dist is not None else ""
        return f"The closest station is {name}{dist_part}, out of {total} nearby stations. Check the Stations tab for live sensor details."

    # 5. Historical trend
    if "history" in intents:
        pts = trend.get("recent_points") or []
        if not pts:
            return f"No historical air quality records are available for {loc_label} right now."
        return f"Historical data is available from {trend.get('start_date')} to {trend.get('end_date')}. Open Historical Analysis to view daily trends."

    # 6. Current AQI (default)
    if aqi_val is not None:
        cat_part = f" ({cat})" if cat else ""
        dom_part = f", mainly from {dominant}" if dominant else ""
        advice = _aqi_advice(aqi_val, pm25)
        return f"AQI is {aqi_val}{cat_part}{dom_part}. {advice}".strip()

    if pm25 is not None:
        advice = _aqi_advice(None, pm25)
        return f"PM2.5 is {pm25} µg/m³ right now. {advice}".strip()

    return f"Current air quality data for {loc_label} is unavailable right now."


def _aqi_advice(aqi: Any, pm25: Any) -> str:
    try:
        aqi_num = float(aqi) if aqi is not None else None
    except (TypeError, ValueError):
        aqi_num = None
    try:
        pm25_num = float(pm25) if pm25 is not None else None
    except (TypeError, ValueError):
        pm25_num = None

    if aqi_num is not None:
        if aqi_num <= 50:
            return "Air quality is good for outdoor activities."
        if aqi_num <= 100:
            return "Air quality is satisfactory for most people."
        if aqi_num <= 200:
            return "If you have asthma, lung or heart disease, limit long outdoor activity."
        if aqi_num <= 300:
            return "Limit outdoor exercise and wear an N95 mask outside."
        return "Avoid outdoor activity and run a purifier indoors."

    if pm25_num is not None:
        if pm25_num <= 30:
            return "Air quality is safe for normal outdoor activity."
        if pm25_num <= 60:
            return "Sensitive groups should avoid heavy outdoor exertion."
        return "Limit outdoor time and wear an N95 mask outside."

    return ""


def _build_context_summary(context: dict[str, Any]) -> dict[str, Any]:
    cur = context.get("current_air_quality") or {}
    fc = context.get("forecast_24h") or {}
    stations = context.get("nearby_stations") or {}
    return {
        "aqi": cur.get("naqi") if cur.get("naqi") is not None else cur.get("aqi"),
        "category": cur.get("category"),
        "pm25": (cur.get("pollutants") or {}).get("pm25"),
        "pm10": (cur.get("pollutants") or {}).get("pm10"),
        "data_quality_status": cur.get("data_quality_status"),
        "min_forecast_aqi": fc.get("min_predicted_aqi"),
        "max_forecast_aqi": fc.get("max_predicted_aqi"),
        "stations_found": stations.get("total_stations", 0),
    }


def _suggest_followups(context: dict[str, Any]) -> list[str]:
    intents = set(context.get("intents") or [])
    suggestions: list[str] = []
    if "indoor" not in intents:
        suggestions.append("Should I open windows or run a purifier?")
    if "exposure" not in intents:
        suggestions.append("Exposure for a 45 min walk?")
    if "forecast" not in intents:
        suggestions.append("Best time to go out today?")
    if "stations" not in intents:
        suggestions.append("Nearest monitoring stations?")
    return suggestions[:3]
