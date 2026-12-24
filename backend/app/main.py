import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints.air_quality import router as air_quality_router
from app.api.v1.endpoints.anomalies import router as anomalies_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.copilot import router as copilot_router
from app.api.v1.endpoints.dashboard import router as dashboard_router
from app.api.v1.endpoints.data_availability import router as data_availability_router
from app.api.v1.endpoints.exposure import router as exposure_router
from app.api.v1.endpoints.forecast import router as forecast_router
from app.api.v1.endpoints.household import router as household_router
from app.api.v1.endpoints.impact import router as impact_router
from app.api.v1.endpoints.ingestion import router as ingestion_router
from app.api.v1.endpoints.location import router as location_router
from app.api.v1.endpoints.ml import router as ml_router
from app.api.v1.endpoints.purifier import router as purifier_router
from app.api.v1.endpoints.ventilation import router as indoor_router
from app.api.v1.endpoints.weather import router as weather_router
from app.db.session import engine
from app.ml.inference.anomaly_service import anomaly_detection_service


@asynccontextmanager
async def lifespan(_app: FastAPI):
    anomaly_detection_service.preload()
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(
    title="AIRZA Backend",
    description="Air quality intelligence, Isolation Forest anomaly detection, indoor simulation, and purifier recommendations.",
    version="1.0.0",
    lifespan=lifespan,
)

_raw_cors = os.getenv("AIRZA_CORS_ORIGINS", "").strip()
_cors_origins = (
    [o.strip() for o in _raw_cors.split(",") if o.strip()]
    if _raw_cors
    else [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1/auth", tags=["Auth"])
app.include_router(air_quality_router, prefix="/api/v1")
app.include_router(forecast_router, prefix="/api/v1")
app.include_router(location_router, prefix="/api/v1")
app.include_router(data_availability_router, prefix="/api/v1")
app.include_router(ingestion_router, prefix="/api/v1")
app.include_router(weather_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(anomalies_router, prefix="/api/v1")
app.include_router(ml_router, prefix="/api/v1")
app.include_router(indoor_router, prefix="/api/v1")
app.include_router(purifier_router, prefix="/api/v1")
app.include_router(exposure_router, prefix="/api/v1")
app.include_router(household_router, prefix="/api/v1")
app.include_router(impact_router, prefix="/api/v1")
app.include_router(copilot_router, prefix="/api/v1")


@app.get("/health")
async def health_check():
    return {"status": "ok"}
