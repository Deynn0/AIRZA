import httpx

GEOCODING_URL=(
     "https://geocoding-api.open-meteo.com/v1/search"
)


async def get_coordinates(city:str,country_code:str="IN")->dict:
  params={
    "name":city,
    "count":10,
    "language": "en",
    "format": "json",
    "countryCode": country_code.upper(),
  }

  async with httpx.AsyncClient(timeout=15.0) as client:
    response=await client.get(
      GEOCODING_URL,
      params=params
    )

    response.raise_for_status()
    data=response.json()

  results=data.get("results",[])

  if not results:
        raise ValueError(
            f"Location '{city}' was not found."
        )

    # Prefer an exact city-name match.
  exact_matches = [
        item for item in results
        if item["name"].casefold() == city.strip().casefold()
    ]

  selected = exact_matches[0] if exact_matches else results[0]

  return {
        "city": selected["name"],
        "state": selected.get("admin1"),
        "country": selected.get("country"),
        "latitude": selected["latitude"],
        "longitude": selected["longitude"],
    }
