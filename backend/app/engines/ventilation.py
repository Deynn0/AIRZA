from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Optional

from app.engines.naqi import calculate_naqi

SQFT_FT_TO_M3 = 0.0283168
DEPOSITION_PM25 = 0.25  # h^-1
DEPOSITION_PM10 = 0.65  # h^-1


@dataclass
class IndoorSimulationPoint:
    minute: int
    pm25: float
    pm10: float
    aqi: int


@dataclass
class IndoorSimulationResult:
    room_volume_m3: float
    ach_ventilation: float
    ach_purifier: float
    total_ach_pm25: float
    penetration_factor: float
    indoor_emission_pm25_ug_m3_hr: float
    initial_pm25: float
    final_pm25: float
    final_pm10: float
    final_aqi: int
    steady_state_pm25: float
    meets_target: bool
    time_to_safe_minutes: Optional[float]
    ventilation_verdict: str
    guidance: str
    timeline: list[IndoorSimulationPoint]

    def to_dict(self) -> dict:
        data = asdict(self)
        return data


def _ventilation_params(
    windows_open: bool,
    windows_count: int,
    ventilation_type: str,
) -> tuple[float, float]:
    vtype = (ventilation_type or "natural").strip().lower()
    win_factor = max(1, min(windows_count, 6))

    if windows_open:
        if vtype == "mechanical":
            return 1.6, 0.55
        if vtype == "mixed":
            return round(2.2 + (win_factor - 1) * 0.35, 3), 0.90
        return round(2.4 + (win_factor - 1) * 0.35, 3), 0.92

    if vtype == "mechanical":
        return 0.75, 0.30
    if vtype == "mixed":
        return 0.45, 0.50
    return 0.35, 0.55


def _indoor_source_rates(
    volume_m3: float,
    occupants: int,
    cooking_inside: bool,
    smoking_inside: bool,
) -> tuple[float, float]:
    """Return indoor PM2.5 and PM10 generation rates in µg/(m³·h)."""
    safe_vol = max(volume_m3, 12.0)
    pm25_ug_hr = max(0, occupants) * 140.0
    pm10_ug_hr = max(0, occupants) * 380.0

    if cooking_inside:
        pm25_ug_hr += 2400.0
        pm10_ug_hr += 3600.0

    if smoking_inside:
        pm25_ug_hr += 5400.0
        pm10_ug_hr += 6200.0

    return pm25_ug_hr / safe_vol, pm10_ug_hr / safe_vol


def _solve_time_to_target(
    initial: float,
    steady_state: float,
    total_loss: float,
    target: float,
) -> Optional[float]:
    if initial <= target and steady_state <= target:
        return 0.0
    if steady_state >= target:
        return None
    if initial <= target:
        return 0.0
    ratio = (target - steady_state) / max(initial - steady_state, 1e-6)
    if ratio <= 0:
        return None
    t_hours = -math.log(ratio) / max(total_loss, 1e-6)
    return round(t_hours * 60.0, 1)


def simulate_indoor_air(
    outdoor_pm25: float,
    outdoor_pm10: Optional[float] = None,
    room_area_sqft: float = 180.0,
    ceiling_height_ft: float = 9.5,
    windows_open: bool = False,
    windows_count: int = 1,
    ventilation_type: str = "natural",
    purifier_cadr: float = 0.0,
    occupants: int = 2,
    cooking_inside: bool = False,
    smoking_inside: bool = False,
    safe_pm25_target: float = 60.0,
    duration_minutes: int = 60,
    step_minutes: int = 5,
    initial_indoor_pm25: Optional[float] = None,
) -> IndoorSimulationResult:
    """
    Single-zone indoor mass-balance calculation engine for PM2.5 and PM10.

    dC_in/dt = P * ACH_vent * C_out - (ACH_vent + ACH_purifier + k_dep) * C_in + G_in / V
    """
    if outdoor_pm25 < 0 or not math.isfinite(outdoor_pm25):
        raise ValueError("outdoor_pm25 must be finite and non-negative.")
    if room_area_sqft <= 0 or ceiling_height_ft <= 0:
        raise ValueError("Room area and ceiling height must be positive.")

    resolved_pm10 = (
        outdoor_pm10
        if outdoor_pm10 is not None and outdoor_pm10 >= 0
        else round(outdoor_pm25 * 1.75, 1)
    )

    room_volume_m3 = round(room_area_sqft * ceiling_height_ft * SQFT_FT_TO_M3, 2)
    ach_vent, penetration = _ventilation_params(
        windows_open=windows_open,
        windows_count=windows_count,
        ventilation_type=ventilation_type,
    )
    ach_purifier = round(max(0.0, purifier_cadr) / max(room_volume_m3, 8.0), 3)

    total_loss_pm25 = ach_vent + ach_purifier + DEPOSITION_PM25
    total_loss_pm10 = ach_vent + ach_purifier + DEPOSITION_PM10

    gen_pm25, gen_pm10 = _indoor_source_rates(
        volume_m3=room_volume_m3,
        occupants=occupants,
        cooking_inside=cooking_inside,
        smoking_inside=smoking_inside,
    )

    steady_pm25 = (outdoor_pm25 * ach_vent * penetration + gen_pm25) / max(
        total_loss_pm25, 0.2
    )
    steady_pm10 = (resolved_pm10 * ach_vent * penetration + gen_pm10) / max(
        total_loss_pm10, 0.2
    )

    start_pm25 = (
        initial_indoor_pm25
        if initial_indoor_pm25 is not None and initial_indoor_pm25 >= 0
        else max(8.0, outdoor_pm25 * 0.78 + (18.0 if cooking_inside else 0.0))
    )
    start_pm10 = max(12.0, resolved_pm10 * 0.72)

    timeline: list[IndoorSimulationPoint] = []
    steps = max(1, duration_minutes // step_minutes)
    for i in range(steps + 1):
        minute = i * step_minutes
        t_hours = minute / 60.0
        pm25_t = steady_pm25 + (start_pm25 - steady_pm25) * math.exp(
            -total_loss_pm25 * t_hours
        )
        pm10_t = steady_pm10 + (start_pm10 - steady_pm10) * math.exp(
            -total_loss_pm10 * t_hours
        )
        naqi_res = calculate_naqi(
            {
                "PM2.5": min(500, round(max(0.0, pm25_t))),
                "PM10": min(600, round(max(0.0, pm10_t))),
            }
        )
        timeline.append(
            IndoorSimulationPoint(
                minute=minute,
                pm25=round(pm25_t, 1),
                pm10=round(pm10_t, 1),
                aqi=naqi_res.aqi,
            )
        )

    final_pt = timeline[-1]
    meets_target = final_pt.pm25 <= safe_pm25_target
    time_to_safe = _solve_time_to_target(
        initial=start_pm25,
        steady_state=steady_pm25,
        total_loss=total_loss_pm25,
        target=safe_pm25_target,
    )

    if outdoor_pm25 <= safe_pm25_target and not cooking_inside and not smoking_inside:
        verdict = "Open Windows"
        guidance = (
            f"Outside PM2.5 ({outdoor_pm25:.0f} µg/m³) is within your safe target "
            f"({safe_pm25_target:.0f} µg/m³). Natural ventilation keeps room air fresh."
        )
    elif meets_target:
        verdict = "Safe Room Air"
        guidance = (
            f"Current setup reaches {final_pt.pm25:.1f} µg/m³ in {duration_minutes} min "
            f"({ach_purifier:.1f} purifier ACH), meeting your ≤{safe_pm25_target:.0f} µg/m³ target."
        )
    elif windows_open and outdoor_pm25 > safe_pm25_target:
        verdict = "Close Windows & Filter"
        guidance = (
            f"Open windows let in outdoor PM2.5 ({outdoor_pm25:.0f} µg/m³). "
            f"Close windows and run HEPA filtration to drop indoor levels below {safe_pm25_target:.0f} µg/m³."
        )
    else:
        verdict = "Needs Higher CADR"
        guidance = (
            f"Indoor sources and infiltration stabilize near {steady_pm25:.1f} µg/m³ "
            f"above your {safe_pm25_target:.0f} µg/m³ limit. Increase purifier CADR or reduce indoor emissions."
        )

    return IndoorSimulationResult(
        room_volume_m3=room_volume_m3,
        ach_ventilation=round(ach_vent, 2),
        ach_purifier=round(ach_purifier, 2),
        total_ach_pm25=round(total_loss_pm25, 2),
        penetration_factor=penetration,
        indoor_emission_pm25_ug_m3_hr=round(gen_pm25, 1),
        initial_pm25=round(start_pm25, 1),
        final_pm25=final_pt.pm25,
        final_pm10=final_pt.pm10,
        final_aqi=final_pt.aqi,
        steady_state_pm25=round(steady_pm25, 1),
        meets_target=meets_target,
        time_to_safe_minutes=time_to_safe,
        ventilation_verdict=verdict,
        guidance=guidance,
        timeline=timeline,
    )
