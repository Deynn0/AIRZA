from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.location import (
    LocationSearchResponse,
    NearbyStationsResponse,
    ReverseGeocodeResponse,
)
from app.services.geocoding_service import reverse_geocode, search_locations
from app.services.station_discovery_service import discover_nearby_stations

logger = get_logger(__name__)

router = APIRouter(
    prefix="/location",
    tags=["Location Intelligence"],
)


@router.get(
    "/search",
    response_model=LocationSearchResponse,
    summary="Search Indian cities, districts, towns, and localities",
    responses={
        404: {"description": "No matching location found"},
        422: {"description": "Invalid query parameter"},
        502: {"description": "External geocoding providers unavailable"},
    },
)
async def search_indian_locations(
    q: str = Query(
        ...,
        min_length=2,
        max_length=120,
        description="City, town, district, or 'Locality, City' (e.g. 'Maninagar, Ahmedabad')",
    ),
    limit: int = Query(5, ge=1, le=10),
    country_code: str = Query("IN", min_length=2, max_length=2),
):
    """
    Search and rank Indian locations using Nominatim with Open-Meteo fallback,
    intelligent administrative hierarchy ranking, and TTL caching.
    """
    try:
        res = await search_locations(
            query=q,
            limit=limit,
            country_code=country_code,
        )
        return {
            "success": True,
            "query": res["query"],
            "cached": res["cached"],
            "count": len(res["results"]),
            "results": res["results"],
        }
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=msg,
            )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=msg,
        )
    except httpx.HTTPError as exc:
        logger.warning("Geocoding HTTP failure for query='%s': %s", q, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Location geocoding service is temporarily unavailable.",
        )
    except Exception as exc:
        logger.exception("Unexpected error in /location/search: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to resolve location.",
        )


@router.get(
    "/reverse",
    response_model=ReverseGeocodeResponse,
    summary="Reverse-geocode browser coordinates to an Indian locality/city",
    responses={
        404: {"description": "Unable to resolve coordinates"},
        422: {"description": "Coordinates out of bounds"},
        502: {"description": "Reverse geocoding provider unavailable"},
    },
)
async def reverse_geocode_coordinates(
    latitude: float = Query(..., ge=-90.0, le=90.0),
    longitude: float = Query(..., ge=-180.0, le=180.0),
):
    """
    Validate browser GPS coordinates and resolve standardized city, district,
    state, and locality metadata via rate-limited Nominatim reverse geocoding.
    """
    try:
        res = await reverse_geocode(latitude=latitude, longitude=longitude)
        return {
            "success": True,
            "cached": res["cached"],
            "location": res["location"],
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    except httpx.HTTPError as exc:
        logger.warning("Reverse geocoding HTTP failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Reverse geocoding service is temporarily unavailable.",
        )
    except Exception as exc:
        logger.exception("Unexpected error in /location/reverse: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to resolve coordinates.",
        )


@router.get(
    "/nearby-stations",
    response_model=NearbyStationsResponse,
    summary="Discover nearby ground monitoring stations from OpenAQ and CPCB",
    responses={
        422: {"description": "Invalid coordinates, radius_km, or limit"},
        500: {"description": "Unexpected station discovery error"},
    },
)
async def get_nearby_stations(
    latitude: float = Query(..., ge=-90.0, le=90.0),
    longitude: float = Query(..., ge=-180.0, le=180.0),
    radius_km: float = Query(
        settings.station_default_radius_km,
        gt=0.0,
        le=settings.station_max_radius_km,
        description="Search radius in kilometres",
    ),
    limit: int = Query(15, ge=1, le=50),
    include_latest: bool = Query(
        True,
        description="Fetch latest verified measurements for nearest OpenAQ stations",
    ),
):
    """
    Discover nearby OpenAQ and data.gov.in CPCB ground monitoring stations sorted
    by Haversine distance, keeping metadata, available sensors, and measurement
    freshness explicitly separated. Never mixes Open-Meteo gridded estimates.
    """
    try:
        return await discover_nearby_stations(
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            limit=limit,
            include_latest=include_latest,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Unexpected error in /location/nearby-stations: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to discover nearby monitoring stations.",
        )
