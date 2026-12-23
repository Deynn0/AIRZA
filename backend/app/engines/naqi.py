
# app/engines/naqi.py

from dataclasses import dataclass
from typing import Optional
import math


# Indian National AQI breakpoints
# Format: (concentration_low, concentration_high,
#          aqi_low, aqi_high)

AQI_BREAKPOINTS = {
    "PM2.5": [
        (0, 30, 0, 50),
        (31, 60, 51, 100),
        (61, 90, 101, 200),
        (91, 120, 201, 300),
        (121, 250, 301, 400),
        (251, 500, 401, 500),
    ],

    "PM10": [
        (0, 50, 0, 50),
        (51, 100, 51, 100),
        (101, 250, 101, 200),
        (251, 350, 201, 300),
        (351, 430, 301, 400),
        (431, 600, 401, 500),
    ],

    "NO2": [
        (0, 40, 0, 50),
        (41, 80, 51, 100),
        (81, 180, 101, 200),
        (181, 280, 201, 300),
        (281, 400, 301, 400),
        (401, 1000, 401, 500),
    ],

    "SO2": [
        (0, 40, 0, 50),
        (41, 80, 51, 100),
        (81, 380, 101, 200),
        (381, 800, 201, 300),
        (801, 1600, 301, 400),
        (1601, 2000, 401, 500),
    ],

    "CO": [
        (0, 1.0, 0, 50),
        (1.1, 2.0, 51, 100),
        (2.1, 10, 101, 200),
        (10.1, 17, 201, 300),
        (17.1, 34, 301, 400),
        (34.1, 50, 401, 500),
    ],

    "O3": [
        (0, 50, 0, 50),
        (51, 100, 51, 100),
        (101, 168, 101, 200),
        (169, 208, 201, 300),
        (209, 748, 301, 400),
        (749, 1000, 401, 500),
    ],

    "NH3": [
        (0, 200, 0, 50),
        (201, 400, 51, 100),
        (401, 800, 101, 200),
        (801, 1200, 201, 300),
        (1201, 1800, 301, 400),
        (1801, 2400, 401, 500),
    ],

    "Pb": [
        (0, 0.5, 0, 50),
        (0.51, 1.0, 51, 100),
        (1.01, 2.0, 101, 200),
        (2.01, 3.0, 201, 300),
        (3.01, 3.5, 301, 400),
        (3.51, 5.0, 401, 500),
    ],
}


@dataclass
class PollutantAQI:
    pollutant: str
    concentration: float
    sub_index: int


@dataclass
class NAQIResult:
    aqi: int
    category: str
    dominant_pollutant: str
    health_message: str
    pollutant_indices: dict


def get_aqi_category(aqi: int) -> tuple[str, str]:

    if aqi <= 50:
        return (
            "Good",
            "Minimal impact."
        )

    elif aqi <= 100:
        return (
            "Satisfactory",
            "Minor breathing discomfort to sensitive people."
        )

    elif aqi <= 200:
        return (
            "Moderate",
            "Breathing discomfort to people with lung, "
            "asthma and heart diseases."
        )

    elif aqi <= 300:
        return (
            "Poor",
            "Breathing discomfort to most people on "
            "prolonged exposure."
        )

    elif aqi <= 400:
        return (
            "Very Poor",
            "Respiratory illness on prolonged exposure."
        )

    else:
        return (
            "Severe",
            "Respiratory effects even on healthy people."
        )


def calculate_sub_index(
    pollutant: str,
    concentration: float,
) -> Optional[int]:
    """
    Calculate individual pollutant AQI sub-index.

    Returns None if the concentration is outside
    the supported breakpoint range.
    """

    if pollutant not in AQI_BREAKPOINTS:
        raise ValueError(
            f"Unsupported pollutant: {pollutant}"
        )

    if not math.isfinite(concentration) or concentration < 0:
        raise ValueError(
            "Concentration must be finite and non-negative."
        )

    for (
        bp_low,
        bp_high,
        i_low,
        i_high,
    ) in AQI_BREAKPOINTS[pollutant]:

        if bp_low <= concentration <= bp_high:

            sub_index = (
                (i_high - i_low)
                / (bp_high - bp_low)
            ) * (concentration - bp_low) + i_low

            return round(sub_index)

    return None


def calculate_naqi(
    pollutant_data: dict,
) -> NAQIResult:
    """
    Calculate overall Indian National AQI.

    Example:
    {
        "PM2.5": 45,
        "PM10": 90,
        "NO2": 30,
        "SO2": 20,
        "CO": 0.8,
        "O3": 40,
        "NH3": 100,
        "Pb": 0.2
    }
    """

    if not pollutant_data:
        raise ValueError(
            "At least one pollutant value is required."
        )

    pollutant_indices = {}

    for pollutant, concentration in pollutant_data.items():

        if concentration is None:
            continue

        sub_index = calculate_sub_index(
            pollutant,
            concentration
        )

        if sub_index is not None:
            pollutant_indices[pollutant] = sub_index

    if not pollutant_indices:
        raise ValueError(
            "No valid pollutant readings available."
        )

    # Overall AQI is the maximum valid pollutant sub-index
    dominant_pollutant = max(
        pollutant_indices,
        key=pollutant_indices.get
    )

    overall_aqi = pollutant_indices[dominant_pollutant]

    category, health_message = get_aqi_category(
        overall_aqi
    )

    return NAQIResult(
        aqi=overall_aqi,
        category=category,
        dominant_pollutant=dominant_pollutant,
        health_message=health_message,
        pollutant_indices=pollutant_indices,
    )


def meets_cpcb_naqi_requirements(pollutant_data: dict) -> bool:
    """
    CPCB Indian NAQI standard requires readings for at least 3 pollutants,
    with at least one being PM2.5 or PM10.
    """
    valid = {
        k: v
        for k, v in (pollutant_data or {}).items()
        if v is not None and k in AQI_BREAKPOINTS
    }
    return len(valid) >= 3 and ("PM2.5" in valid or "PM10" in valid)
