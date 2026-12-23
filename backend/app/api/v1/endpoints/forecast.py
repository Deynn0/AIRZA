from fastapi import APIRouter,HTTPException,Query,status
from typing import Optional

from app.services.forecast_service import get_forecast

router=APIRouter(
  prefix="/forecast",
  tags=["Air Quality Forecast"]
)

@router.get("/")
async def get_air_quality_forecast(
  latitude:float=Query(...,ge=-90,le=90),
  longitude:float=Query(...,ge=-180,le=180),
  hours: int=Query(24,ge=1,le=72),
  city:Optional[str]=Query(None)
):
  """
    Get future air-quality predictions for a geographical location.

    Parameters:
        latitude: User's latitude
        longitude: User's longitude
        hours: Number of forecast hours (1-72)
        city: Optional city name

    Returns:
        Hourly pollutant predictions and AQI forecast.
    """

  try:
    forecast=await get_forecast(
      latitude=latitude,
      longitude=longitude,
      hours=hours,
      city=city
    )
     
    if not forecast:
      raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="no forecast data available for this location"
      )
    return{
       "success": True,
        "message": "Air quality forecast generated successfully.",
        "location": {
           "latitude": latitude,
            "longitude": longitude,
            "city": city
           },
        "forecast_hours": hours,
         "data": forecast   
    }
  except HTTPException:
    raise

  except ValueError as e:
    raise HTTPException(
      status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
      detail=str(e)
    )
  except Exception as e:
    raise HTTPException(
      status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
      detail="Unable to generate air quality forecast"
    )
