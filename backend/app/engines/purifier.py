from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional
import math

from app.engines.ventilation import (
    DEPOSITION_PM25,
    SQFT_FT_TO_M3,
    _indoor_source_rates,
    _ventilation_params,
    simulate_indoor_air,
)


@dataclass(frozen=True)
class PurifierProfile:
    id: str
    name: str
    tier: str  # budget | mid | premium
    cadr_m3_hr: int
    quiet_cadr_m3_hr: int
    coverage_sqft: int
    filter_stack: str
    has_heavy_carbon: bool
    noise_db_range: str
    max_noise_db: int
    power_watts: int
    price_band_inr: str


PURIFIER_CATALOG: list[PurifierProfile] = [
    PurifierProfile(
        id="compact-hepa",
        name="Compact Bedroom HEPA H13",
        tier="budget",
        cadr_m3_hr=160,
        quiet_cadr_m3_hr=75,
        coverage_sqft=180,
        filter_stack="Pre-filter + True HEPA H13 + Light Carbon",
        has_heavy_carbon=False,
        noise_db_range="24 – 46 dB",
        max_noise_db=46,
        power_watts=24,
        price_band_inr="₹6,500 – ₹9,500",
    ),
    PurifierProfile(
        id="sleep-smart-hepa",
        name="Silent Sleep HEPA H13 + Carbon",
        tier="mid",
        cadr_m3_hr=260,
        quiet_cadr_m3_hr=120,
        coverage_sqft=280,
        filter_stack="Mesh Pre-filter + True HEPA H13 + Granular Carbon",
        has_heavy_carbon=True,
        noise_db_range="21 – 48 dB",
        max_noise_db=48,
        power_watts=32,
        price_band_inr="₹10,000 – ₹15,000",
    ),
    PurifierProfile(
        id="balanced-home-pro",
        name="All-Round Home HEPA + VOC Carbon",
        tier="mid",
        cadr_m3_hr=380,
        quiet_cadr_m3_hr=165,
        coverage_sqft=410,
        filter_stack="Washable Pre-filter + True HEPA H13 + Activated Carbon",
        has_heavy_carbon=True,
        noise_db_range="23 – 52 dB",
        max_noise_db=52,
        power_watts=42,
        price_band_inr="₹14,000 – ₹21,000",
    ),
    PurifierProfile(
        id="living-dual-intake",
        name="High-CADR Living Room Dual-Intake",
        tier="premium",
        cadr_m3_hr=500,
        quiet_cadr_m3_hr=210,
        coverage_sqft=540,
        filter_stack="360° Pre-filter + True HEPA H13 + Heavy Pellet Carbon",
        has_heavy_carbon=True,
        noise_db_range="24 – 55 dB",
        max_noise_db=55,
        power_watts=52,
        price_band_inr="₹22,000 – ₹34,000",
    ),
    PurifierProfile(
        id="smog-shield-max",
        name="Heavy-Duty Smog & Smoke Pro (H14)",
        tier="premium",
        cadr_m3_hr=650,
        quiet_cadr_m3_hr=260,
        coverage_sqft=700,
        filter_stack="Dual Pre-filter + Medical HEPA H14 + 1.2kg Activated Carbon",
        has_heavy_carbon=True,
        noise_db_range="25 – 58 dB",
        max_noise_db=58,
        power_watts=65,
        price_band_inr="₹34,000 – ₹48,000",
    ),
]


def calculate_required_cadr(
    outdoor_pm25: float,
    room_area_sqft: float,
    ceiling_height_ft: float = 9.5,
    windows_open: bool = False,
    windows_count: int = 1,
    ventilation_type: str = "natural",
    occupants: int = 2,
    cooking_inside: bool = False,
    smoking_inside: bool = False,
    safe_pm25_target: float = 60.0,
) -> dict:
    """
    Compute engineering-backed minimum and optimal CADR (m³/h) for the user's room
    using both AHAM air-change rules (4.8 ACH) and steady-state mass-balance math.
    """
    volume_m3 = max(8.0, room_area_sqft * ceiling_height_ft * SQFT_FT_TO_M3)
    ach_vent, penetration = _ventilation_params(
        windows_open=windows_open,
        windows_count=windows_count,
        ventilation_type=ventilation_type,
    )
    gen_pm25, _ = _indoor_source_rates(
        volume_m3=volume_m3,
        occupants=occupants,
        cooking_inside=cooking_inside,
        smoking_inside=smoking_inside,
    )

    infiltration_load = outdoor_pm25 * ach_vent * penetration + gen_pm25
    target = max(5.0, safe_pm25_target)

    # Solve: steady_state <= target => ach_purifier >= (infiltration_load / target) - ach_vent - k_dep
    needed_total_ach = infiltration_load / target
    needed_purifier_ach = max(0.0, needed_total_ach - ach_vent - DEPOSITION_PM25)

    # Baseline engineering minimum: at least 3.5 ACH when outdoor air exceeds target
    if outdoor_pm25 > target or cooking_inside or smoking_inside:
        needed_purifier_ach = max(needed_purifier_ach, 3.5)

    min_cadr = round(needed_purifier_ach * volume_m3)
    optimal_ach = max(needed_purifier_ach * 1.35, 4.8 if outdoor_pm25 > target else 3.0)
    optimal_cadr = round(optimal_ach * volume_m3)

    return {
        "room_volume_m3": round(volume_m3, 2),
        "minimum_cadr_m3_hr": int(max(80, math.ceil(min_cadr / 10.0) * 10)),
        "optimal_cadr_m3_hr": int(max(140, math.ceil(optimal_cadr / 10.0) * 10)),
        "target_ach": round(optimal_ach, 1),
    }


def recommend_purifiers(
    outdoor_pm25: float,
    outdoor_pm10: Optional[float] = None,
    outdoor_no2: Optional[float] = None,
    room_area_sqft: float = 180.0,
    ceiling_height_ft: float = 9.5,
    windows_open: bool = False,
    windows_count: int = 1,
    ventilation_type: str = "natural",
    occupants: int = 2,
    cooking_inside: bool = False,
    smoking_inside: bool = False,
    safe_pm25_target: float = 60.0,
    budget_tier: str = "any",
    max_noise_db: Optional[int] = None,
    top_k: int = 4,
) -> dict:
    """
    Recommend and rank air purifiers tailored to room geometry, outdoor AQI,
    indoor sources, and user preferences.
    """
    sizing = calculate_required_cadr(
        outdoor_pm25=outdoor_pm25,
        room_area_sqft=room_area_sqft,
        ceiling_height_ft=ceiling_height_ft,
        windows_open=windows_open,
        windows_count=windows_count,
        ventilation_type=ventilation_type,
        occupants=occupants,
        cooking_inside=cooking_inside,
        smoking_inside=smoking_inside,
        safe_pm25_target=safe_pm25_target,
    )

    needs_carbon = bool(
        cooking_inside
        or smoking_inside
        or (outdoor_no2 is not None and outdoor_no2 >= 50)
    )

    filter_requirements = ["True HEPA H13/H14 (captures ≥99.95% of PM2.5)"]
    if needs_carbon:
        filter_requirements.append(
            "Activated Carbon bed (adsorbs cooking VOCs, smoke odor, and NO2)"
        )
    if outdoor_pm10 is not None and outdoor_pm10 >= 120:
        filter_requirements.append(
            "Washable mesh pre-filter (extends HEPA life against coarse PM10 dust)"
        )

    candidates = []
    min_cadr = sizing["minimum_cadr_m3_hr"]
    opt_cadr = sizing["optimal_cadr_m3_hr"]

    for profile in PURIFIER_CATALOG:
        sim = simulate_indoor_air(
            outdoor_pm25=outdoor_pm25,
            outdoor_pm10=outdoor_pm10,
            room_area_sqft=room_area_sqft,
            ceiling_height_ft=ceiling_height_ft,
            windows_open=windows_open,
            windows_count=windows_count,
            ventilation_type=ventilation_type,
            purifier_cadr=profile.cadr_m3_hr,
            occupants=occupants,
            cooking_inside=cooking_inside,
            smoking_inside=smoking_inside,
            safe_pm25_target=safe_pm25_target,
            duration_minutes=60,
        )

        # Compute multi-criteria match score (0-100)
        score = 45.0
        reasons: list[str] = []

        if sim.meets_target:
            score += 26.0
            reasons.append(
                f"Drops 60-min room PM2.5 to {sim.final_pm25} µg/m³ (target ≤ {safe_pm25_target:.0f})"
            )
        else:
            gap = max(0.0, sim.final_pm25 - safe_pm25_target)
            score -= min(22.0, gap * 0.45)
            reasons.append(
                f"Reaches {sim.final_pm25} µg/m³ in 60 min (below full target at this outdoor load)"
            )

        if profile.cadr_m3_hr >= opt_cadr:
            score += 14.0
            reasons.append(
                f"Exceeds optimal CADR ({profile.cadr_m3_hr} vs {opt_cadr} m³/h needed)"
            )
        elif profile.cadr_m3_hr >= min_cadr:
            score += 9.0
            reasons.append(
                f"Meets minimum CADR ({profile.cadr_m3_hr} ≥ {min_cadr} m³/h)"
            )
        else:
            deficit_ratio = (min_cadr - profile.cadr_m3_hr) / max(min_cadr, 1)
            score -= min(18.0, deficit_ratio * 28.0)
            reasons.append(
                f"Undersized CADR for peak load ({profile.cadr_m3_hr} vs {min_cadr} m³/h min)"
            )

        # Effective ACH bonus
        if sim.ach_purifier >= 4.5:
            score += 6.0
        elif sim.ach_purifier < 2.5:
            score -= 6.0

        # Carbon requirement
        if needs_carbon:
            if profile.has_heavy_carbon:
                score += 8.0
                reasons.append("Includes granular/pellet carbon for smoke, cooking VOCs, or NO2")
            else:
                score -= 10.0
                reasons.append("Light carbon layer may saturate quickly with cooking/smoke")

        # Budget fit
        normalized_budget = (budget_tier or "any").lower()
        if normalized_budget != "any":
            if profile.tier == normalized_budget:
                score += 6.0
            elif (
                (normalized_budget == "budget" and profile.tier == "premium")
                or (normalized_budget == "premium" and profile.tier == "budget")
            ):
                score -= 6.0

        # Oversizing penalty for very small rooms when a compact unit already cleans it fast
        if room_area_sqft <= 160 and profile.cadr_m3_hr > max(opt_cadr * 2.1, 450):
            score -= 5.0

        # Noise filter
        if max_noise_db is not None and profile.max_noise_db > max_noise_db:
            score -= 8.0

        # Operating schedule recommendation
        if sim.time_to_safe_minutes is not None and sim.time_to_safe_minutes <= 35:
            schedule = (
                f"Run High/Turbo for {max(15, round(sim.time_to_safe_minutes))} min, "
                f"then switch to Night Quiet ({profile.quiet_cadr_m3_hr} m³/h)"
            )
        elif sim.meets_target:
            schedule = "Run Auto/Turbo for 45–60 min, then maintain on Medium/Quiet"
        else:
            schedule = "Keep windows sealed and run continuously on High/Turbo"

        final_score = int(round(max(10.0, min(99.0, score))))

        candidates.append(
            {
                **asdict(profile),
                "match_score": final_score,
                "effective_ach": sim.ach_purifier,
                "projected_60min_pm25": sim.final_pm25,
                "projected_60min_aqi": sim.final_aqi,
                "steady_state_pm25": sim.steady_state_pm25,
                "time_to_safe_minutes": sim.time_to_safe_minutes,
                "meets_target": sim.meets_target,
                "recommended_schedule": schedule,
                "reasons": reasons[:3],
            }
        )

    candidates.sort(
        key=lambda item: (
            item["meets_target"],
            item["match_score"],
            -abs(item["cadr_m3_hr"] - opt_cadr),
        ),
        reverse=True,
    )

    best = candidates[0]
    summary_text = (
        f"For a {room_area_sqft:.0f} sq ft room ({sizing['room_volume_m3']} m³) with "
        f"outdoor PM2.5 at {outdoor_pm25:.0f} µg/m³, aim for at least "
        f"{sizing['minimum_cadr_m3_hr']} m³/h CADR (optimal {sizing['optimal_cadr_m3_hr']} m³/h). "
        f"Top match: {best['name']} ({best['cadr_m3_hr']} m³/h)."
    )

    return {
        "sizing": sizing,
        "needs_activated_carbon": needs_carbon,
        "filter_requirements": filter_requirements,
        "summary": summary_text,
        "recommendations": candidates[: max(1, top_k)],
    }
