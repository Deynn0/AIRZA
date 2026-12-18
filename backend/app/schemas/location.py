from pydantic import BaseModel,Field
from typing import Optional

class LocationRequest(BaseModel):
  city:str=Field(min_length=2,max_length=100)
  county_code=str=Field(default="IN",min_length=2,max_length=2)


class CoordinatesResponse(BaseModel):
  city:str
  state:Optional[str]=None
  county:str
  latitude:float
  longitude:float


class PollutionResponse(BaseModel):
  pm25:Optional[float]=None
  pm10:Optional[float]=None
  nitrogen_dioxide:Optional[float]=None
  ozone:Optional[float]=None
  carbon_monoxide=Optional[float]=None
  sulpher_dioxide=Optional[float]=None
  time:Optional[float]=None

class LocationAnalysisResponse(BaseModel):
  location:CoordinatesResponse
  outdoor_pollution:PollutionResponse
  data_source=str
  data_status=str
  available_pollution:list[str]
