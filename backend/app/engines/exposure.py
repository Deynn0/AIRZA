from dataclasses import dataclass
from typing import Optional
import math

@dataclass
class ExposureResult:
  pollutant:str
  concentration:float
  duration_minutes:float
  concentration_time_exposure:float
  inhaled_mass_mg:Optional[float]


def calculate_exposure(
  pollutant:str,
  concentration:float,
  duration_minutes: float,
  inhalation_rate_m3_per_hour: Optional[float] = None,
)->ExposureResult:

   """ 
   Calculate estimated personal pollution exposure.

    concentration: Pollutant concentration in µg/m³
    duration_minutes: Time spent in the environment
    inhalation_rate_m3_per_hour: Estimated breathing volume per hour

    Returns:
        Concentration-time exposure (µg·h/m³)
        Optional estimated inhaled pollutant mass (mg)"""
     
   values = [concentration, duration_minutes]

   if inhalation_rate_m3_per_hour is not None:
    values.append(inhalation_rate_m3_per_hour)
  
   if not all(math.isfinite(v) for v in values):
    raise ValueError("all numerical inputs  must be finites")
   
   if concentration<0:
    raise ValueError("concentraintion can't be negative")

   if duration_minutes<0:
        raise ValueError("duration time can't be negative")

   if inhalation_rate_m3_per_hour is not None:
        if inhalation_rate_m3_per_hour < 0:
            raise ValueError("Inhalation rate cannot be negative.")

   duration_hours = duration_minutes / 60
   exposure = concentration * duration_hours

   inhaled_mass = None

   if inhalation_rate_m3_per_hour is not None:
        inhaled_mass = (
            concentration
            * inhalation_rate_m3_per_hour
            * duration_hours
        ) / 1000

   return ExposureResult(
        pollutant=pollutant,
        concentration=concentration,
        duration_minutes=duration_minutes,
        concentration_time_exposure=round(exposure, 4),
        inhaled_mass_mg=(
            round(inhaled_mass, 6)
            if inhaled_mass is not None
            else None
        ),
    )


def calculate_personal_exposure(
    pm25: float,
    pm10: float,
    duration_minutes: float,
    inhalation_rate_m3_per_hour: Optional[float] = None,
) -> dict:

    """
    Calculate exposure for PM2.5 and PM10.
    """

    pm25_result = calculate_exposure(
        pollutant="PM2.5",
        concentration=pm25,
        duration_minutes=duration_minutes,
        inhalation_rate_m3_per_hour=inhalation_rate_m3_per_hour,
    )

    pm10_result = calculate_exposure(
        pollutant="PM10",
        concentration=pm10,
        duration_minutes=duration_minutes,
        inhalation_rate_m3_per_hour=inhalation_rate_m3_per_hour,
    )

    return {
        "PM2.5": pm25_result,
        "PM10": pm10_result,
    }

  





 