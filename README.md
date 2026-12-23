# AIRZA — Location-Aware Air Quality Intelligence

AIRZA turns raw air-quality feeds into practical daily decisions for any Indian city, district, town, or neighborhood (like *Maninagar, Ahmedabad*, *New Delhi*, or *Mumbai*).

Instead of showing one city-wide guess, AIRZA finds the nearest real ground monitoring stations, stores historical pollution and weather data in PostgreSQL, checks air-quality anomalies with Machine Learning, and gives clear guidance on when to step outside, open windows, or run an air purifier.

---
 
## How AIRZA Works (Architecture)

```mermaid
flowchart TD
    U["City Search / GPS Coordinates"] --> P1

    subgraph Pipeline["Location-Aware Intelligence Flow"]
        P1["PHASE 1 – Location Intelligence<br/>Geocoding · Coordinates · Location Resolution"]
        P2["PHASE 2 – Station Discovery<br/>OpenAQ · CPCB · GPCB · Nearby Stations"]
        P35["PHASE 3–5 – Data Engine<br/>PostgreSQL · Historical Ingestion · Smart Cache"]
        P6["PHASE 6 – API Layer<br/>Current AQI · History · Weather · Forecast"]
        P7["PHASE 7 – ML Engine<br/>Anomaly Detection · Model Evaluation · Applicability"]
        P8["PHASE 8 – React Frontend<br/>Charts · Stations · Dashboard · Predictions"]
        UI["USER DASHBOARD<br/>Location-aware Air Quality Intelligence"]

        P1 --> P2 --> P35 --> P6 --> P7 --> P8 --> UI
    end

    P9["PHASE 9 – Testing &amp; Security Verification<br/>Cross-cutting End-to-End, Data Integrity &amp; Auth Checks"] -. verifies .-> Pipeline
```

### What Each Layer Does (In Plain English)

| Layer | What happens behind the scenes | Why it matters to you |
|---|---|---|
| **City Search / GPS** | Type any locality (`Maninagar, Ahmedabad`) or tap **Use my current location**. | Works across Indian neighborhoods, not just major metros. |
| **Phase 1 — Location Intelligence** | Resolves queries via Nominatim & Open-Meteo geocoding with hierarchy ranking and caching. | Picks *Maninagar, Ahmedabad* cleanly instead of wrong lookalike towns. |
| **Phase 2 — Station Discovery** | Scans OpenAQ v3 & CPCB/data.gov.in monitors nearby and ranks them by Haversine distance. | Shows real ground monitors, live vs. stale status, and sensor coverage. |
| **Phase 3–5 — Data Engine** | Normalizes units/timestamps into PostgreSQL (`locations`, `monitoring_stations`, `air_quality_observations`, `weather_observations`, `forecast_observations`) and checks cache coverage per pollutant. | Avoids redundant downloads—fetches only missing dates or pollutants in the background. |
| **Phase 6 — API Layer** | FastAPI endpoints serve ground-first current AQI/NAQI, hourly/daily history, historical weather, forecasts, and unified dashboard data. | Strictly separates real ground stations, gridded CAMS estimates, and future forecasts. |
| **Phase 7 — ML Engine** | Runs an Ahmedabad-trained Isolation Forest (`anomaly_iforest.joblib`) with physical consistency rules and domain-applicability checks. | Flags unusual spikes transparently while reporting when a city is outside the validated model domain. |
| **Phase 8 — React Frontend** | React + TypeScript + Vite dashboard with station picker, gap-aware historical charts, anomaly panel, exposure math, and indoor room simulator. | Missing history stays visibly disconnected (never guessed), and switching cities cancels old requests. |
| **Phase 9 — Testing & Security** | End-to-end pipeline verification, JWT auth checks, input validation, latency profiling, and env hardening. | Confirms zero duplicate DB rows, SQL-injection safety, and honest provider fallbacks. |

---

## Core Features

- **Any Indian City or Locality**: Autocomplete search plus browser GPS reverse geocoding.
- **Ground Station Transparency**: View station distance, owner (IITM / GPCB / CPCB / AirGradient), reporting pollutants, and fresh vs. stale badges.
- **Indian CPCB NAQI Compliance**: Calculates official Indian NAQI only when required pollutants are present (`>= 3` parameters including `PM2.5` or `PM10`); otherwise withholds NAQI honestly.
- **Smart Cache & Backfill**: Reuses existing PostgreSQL records and downloads only missing date slices or individual pollutants cleanly.
- **Gap-Aware Historical Charts**: Switch between `PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, and `O3`, toggle hourly vs. daily averages, and see weather context (temperature, humidity, wind, rain).
- **Anomaly Detection & Verification**: Flags unusual pollution surges separately from potential sensor faults (stored as `pending` for human review).
- **Personal Dose & Indoor Tools**: Calculate clean-air outdoor windows, room ventilation impact, and HEPA purifier CADR recommendations.

---

## Quick Start

### 1. Backend (FastAPI + PostgreSQL)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure environment variables:
```powershell
Copy-Item .env.example .env
# Edit backend/.env with your PostgreSQL URL, AIRZA_JWT_SECRET_KEY, OPENAQ_API_KEY, and DATA_GOV_IN_API_KEY
```

Run database migrations and start the API server:
```powershell
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Interactive API docs will be available at `http://localhost:8000/docs`.

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite automatically proxies `/api` requests to the FastAPI backend on port `8000`.

---

## Key API Endpoints

| Area | Endpoint | Purpose |
|---|---|---|
| **Health** | `GET /health` | Service health check |
| **Location** | `GET /api/v1/location/search?q=...` | Ranked Indian city/locality search |
| **Location** | `GET /api/v1/location/reverse` | GPS coordinates → locality metadata |
| **Stations** | `GET /api/v1/location/nearby-stations` | Nearby OpenAQ & CPCB stations sorted by distance |
| **Cache** | `GET /api/v1/data-availability` | Inspect stored dates, pollutants & freshness |
| **Cache** | `POST /api/v1/data-availability/ensure` | Serve cached rows and backfill missing slices |
| **Ingestion** | `POST /api/v1/ingestion/historical` | Queue historical data ingestion job (`202 Accepted`) |
| **Ingestion** | `GET /api/v1/ingestion/{job_id}` | Check job progress and provider status |
| **Air Quality** | `GET /api/v1/air-quality/current` | Best-source current readings + Indian NAQI |
| **Air Quality** | `GET /api/v1/air-quality/history` | Hourly/daily historical pollution time series |
| **Weather** | `GET /api/v1/weather/history` | Hourly/daily meteorological observations |
| **Forecast** | `GET /api/v1/forecast/` | Future hourly air-quality predictions |
| **Dashboard** | `GET /api/v1/dashboard/air-quality` | Unified payload for the frontend dashboard |
| **ML & Anomalies** | `POST /api/v1/anomalies/detect` | Isolation Forest anomaly scan + physical checks |
| **ML & Anomalies** | `GET /api/v1/ml/model-status` | Model metadata, training domain & applicability |
| **Auth** | `POST /api/v1/auth/register` · `/login` · `GET /me` | JWT user authentication |

---

## Verification & Current Notes

Run the automated checks anytime:

```powershell
# Backend tests (71 unit & integration tests)
cd backend
python -m unittest discover -s tests -v

# Frontend type-check & production build
cd ..\frontend
npm run build
```

**Good to know before deploying publicly:**
- **ML Validation Status**: The shipped Isolation Forest (`anomaly_iforest.joblib`) was trained unsupervised on Ahmedabad data (`2026-06` to `2026-12`). Verified real-world precision/recall labels are still pending, and non-Ahmedabad cities are transparently flagged as out-of-domain.
- **Provider Availability**: Official `data.gov.in` CPCB endpoints can occasionally time out; AIRZA isolates provider errors so OpenAQ ground stations and Open-Meteo fallbacks continue working smoothly.
- **Admin Route Hardening**: Before public internet exposure, configure strong secrets in `backend/.env`, place FastAPI behind HTTPS + reverse-proxy rate limiting, and gate ingestion/verification endpoints with role checks.

---

## Tech Stack

- **Backend**: Python, FastAPI, SQLAlchemy 2 (Async), Alembic, PostgreSQL (`asyncpg` / `psycopg2`), HTTPX, Pydantic
- **ML & Data**: scikit-learn (Isolation Forest, Ridge Regression), NumPy, Joblib
- **Frontend**: React 18, TypeScript, Vite 6, Lucide Icons
- **External Data Sources**: OpenAQ v3, data.gov.in CPCB, OpenStreetMap Nominatim, Open-Meteo (Air Quality / Weather Archive / Forecast)

---

## Code Execution Flow

```text
User Interaction (City Search / GPS / Station Click / Chart Controls)
      |
      v
React Components (App.tsx, CitySearchModal, CityBreakdownSection, HistoricalDataPanel)
      |  AbortController cancels outdated requests on rapid location switches
      v
Frontend API Services (frontend/src/lib/airQualityApi.ts -> /api/v1/* via Vite proxy)
      |
      v
FastAPI Router (backend/app/main.py -> app/api/v1/endpoints/*.py)
      |
      v
Request Validation & Dependencies (Pydantic v2 schemas, get_db / get_current_user)
      |
      v
Service Layer (geocoding, station discovery, data availability, history, dashboard, ML)
      |
      +-------------------------------+-------------------------------+
      |                               |                               |
      v                               v                               v
PostgreSQL + Repositories     External Providers               ML & Rule Engines
(Location, Stations, AQ,      (Nominatim, OpenAQ v3,           (Isolation Forest,
 Weather, Forecast, Cache)     data.gov.in CPCB, Open-Meteo)    NAQI, Ventilation)
      |                               |                               |
      +-------------------------------+-------------------------------+
                                      |
                                      v
                Pydantic Response Serialization & Notices
                                      |
                                      v
        React Dashboard (NAQI Card, Station Selector, Gap-Aware Chart, Anomaly Panel)
```

---

## Project Structure

```text
AIRZA/
├── backend/
│   ├── alembic/
│   │   ├── versions/
│   │   │   ├── 0001_create_core_and_anomaly_tables.py
│   │   │   └── 0002_create_location_and_historical_tables.py
│   │   ├── env.py
│   │   └── script.py.mako
│   ├── app/
│   │   ├── api/
│   │   │   ├── v1/
│   │   │   │   └── endpoints/
│   │   │   │       ├── air_quality.py
│   │   │   │       ├── anomalies.py
│   │   │   │       ├── auth.py
│   │   │   │       ├── copilot.py                 # placeholder (0 bytes)
│   │   │   │       ├── dashboard.py
│   │   │   │       ├── data_availability.py
│   │   │   │       ├── exposure.py                # placeholder (0 bytes)
│   │   │   │       ├── forecast.py
│   │   │   │       ├── household.py               # placeholder (0 bytes)
│   │   │   │       ├── impact.py                  # placeholder (0 bytes)
│   │   │   │       ├── ingestion.py
│   │   │   │       ├── location.py
│   │   │   │       ├── ml.py
│   │   │   │       ├── purifier.py
│   │   │   │       ├── recommendations.py         # placeholder (0 bytes)
│   │   │   │       ├── routes.py                  # placeholder (0 bytes)
│   │   │   │       ├── ventilation.py
│   │   │   │       └── weather.py
│   │   │   └── deps.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── exceptions.py                      # placeholder (0 bytes)
│   │   │   ├── logging.py
│   │   │   └── security.py
│   │   ├── db/
│   │   │   ├── anomaly_repository.py
│   │   │   ├── base.py
│   │   │   ├── observation_repository.py
│   │   │   └── session.py
│   │   ├── decision/
│   │   │   ├── recommendation_engine.py
│   │   │   ├── routine_planner.py                 # placeholder (0 bytes)
│   │   │   └── what_if.py                         # placeholder (0 bytes)
│   │   ├── engines/
│   │   │   ├── exposure.py
│   │   │   ├── impact.py
│   │   │   ├── location_intelligence.py
│   │   │   ├── naqi.py
│   │   │   ├── purifier.py
│   │   │   ├── routing.py                         # placeholder (0 bytes)
│   │   │   └── ventilation.py
│   │   ├── ingestion/
│   │   │   ├── cpcb_client.py
│   │   │   ├── openaq_client.py
│   │   │   ├── openmeteo_client.py
│   │   │   └── weather_client.py
│   │   ├── llm/                                   # placeholders (0 bytes)
│   │   │   ├── client.py
│   │   │   ├── copilot.py
│   │   │   ├── guardrails.py
│   │   │   ├── prompts.py
│   │   │   └── tools.py
│   │   ├── ml/
│   │   │   ├── artifacts/
│   │   │   │   └── anomaly_iforest.joblib
│   │   │   ├── data/
│   │   │   │   ├── city_config.py
│   │   │   │   ├── pipeline.py
│   │   │   │   └── schemas.py
│   │   │   ├── inference/
│   │   │   │   ├── anomaly_service.py
│   │   │   │   ├── exposure_service.py            # placeholder (0 bytes)
│   │   │   │   └── forecast_service.py
│   │   │   ├── training/
│   │   │   │   ├── train_anomaly.py
│   │   │   │   └── train_forecast.py
│   │   │   ├── evaluation.py
│   │   │   ├── features.py
│   │   │   └── model_registry.py
│   │   ├── models/
│   │   │   ├── air_quality.py
│   │   │   ├── exposure.py                        # placeholder (0 bytes)
│   │   │   ├── forecast.py
│   │   │   ├── household.py
│   │   │   ├── location.py
│   │   │   ├── user.py
│   │   │   └── weather.py
│   │   ├── processing/
│   │   │   ├── cleaning.py
│   │   │   ├── feature_engineering.py             # placeholder (0 bytes)
│   │   │   ├── normalization.py                   # placeholder (0 bytes)
│   │   │   └── validation.py
│   │   ├── schemas/
│   │   │   ├── air_quality.py
│   │   │   ├── auth.py
│   │   │   ├── data_availability.py
│   │   │   ├── exposure.py                        # placeholder (0 bytes)
│   │   │   ├── forecast.py                        # placeholder (0 bytes)
│   │   │   ├── ingestion.py
│   │   │   ├── location.py
│   │   │   ├── location_apis.py
│   │   │   └── recommendation.py
│   │   ├── services/
│   │   │   ├── air_quality_history_service.py
│   │   │   ├── air_quality_service.py
│   │   │   ├── dashboard_service.py
│   │   │   ├── data_availability_service.py
│   │   │   ├── forecast_service.py
│   │   │   ├── geocoding_service.py
│   │   │   ├── historical_ingestion_service.py
│   │   │   ├── location_ml_service.py
│   │   │   ├── recommendation_service.py          # placeholder (0 bytes)
│   │   │   └── station_discovery_service.py
│   │   └── main.py
│   ├── data/                                      # raw/processed/evaluation/cache CSV & JSON data
│   ├── scripts/
│   │   ├── download_pollution_data.py
│   │   ├── evaluate_anomaly_model.py
│   │   ├── evaluate_contamination.py
│   │   └── prepare_anomaly_dataset.py
│   ├── tests/                                     # 15 unittest suites (71 automated tests)
│   ├── alembic.ini
│   ├── .env.example
│   └── requirements.txt
│
├── docs/
│   ├── api_documentation.md
│   └── architecture.md                            # placeholder (0 bytes)
│
├── frontend/
│   ├── public/
│   │   └── hero-atmosphere.jpg
│   ├── src/
│   │   ├── components/
│   │   │   ├── AirExplainerDemo.tsx
│   │   │   ├── AirWindowCard.tsx
│   │   │   ├── AnomalyDetectionPanel.tsx
│   │   │   ├── AtmosphereCanvas.tsx
│   │   │   ├── CityBreakdownSection.tsx
│   │   │   ├── CitySearchModal.tsx
│   │   │   ├── ErrorBoundary.tsx
│   │   │   ├── ExposureImpactSection.tsx
│   │   │   ├── HistoricalDataPanel.tsx
│   │   │   ├── IndoorRoomSimulator.tsx
│   │   │   ├── LogDrawer.tsx
│   │   │   ├── NaqiGuidanceSection.tsx
│   │   │   ├── Navbar.tsx
│   │   │   ├── ProfileModal.tsx
│   │   │   └── StationDiscoveryPanel.tsx
│   │   ├── hooks/
│   │   │   └── useAnimatedNumber.ts
│   │   ├── lib/
│   │   │   ├── airQualityApi.ts
│   │   │   ├── exposure.ts
│   │   │   └── naqi.ts
│   │   ├── App.css
│   │   ├── App.tsx
│   │   ├── index.css
│   │   └── main.tsx
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
│
└── README.md
```

---

## Detailed File Responsibilities

### Backend – File Responsibilities

#### Application Entry, Core & Auth
| File | Responsibility |
|---|---|
| `backend/app/main.py` | Initializes the FastAPI app, preloads the Isolation Forest artifact at startup (`lifespan`), configures CORS (`AIRZA_CORS_ORIGINS`), and mounts all `/api/v1` routers plus `/health`. |
| `backend/app/core/config.py` | Loads `.env` variables into the immutable `Settings` dataclass (database URL, provider API keys/URLs, timeouts, freshness thresholds, and anomaly thresholds). |
| `backend/app/core/security.py` | Handles Argon2/pwdlib password hashing and PyJWT HS256 access token generation/decoding using `AIRZA_JWT_SECRET_KEY`. |
| `backend/app/core/logging.py` | Provides consistent ISO-timestamped console logging across services and ML modules. |
| `backend/app/core/exceptions.py` | Empty placeholder reserved for custom application exception handlers. |
| `backend/app/api/deps.py` | Defines the OAuth2 bearer token dependency `get_current_user` for authenticated routes. |

#### API Endpoints (`backend/app/api/v1/endpoints/`)
| File | Responsibility |
|---|---|
| `auth.py` | Exposes `/api/v1/auth/register`, `/login`, `/me`, and `/logout` using JWT tokens and PostgreSQL `User` records. |
| `location.py` | Exposes `/api/v1/location/search`, `/reverse`, and `/nearby-stations` for Indian geocoding and Phase 2 ground-station discovery. |
| `data_availability.py` | Exposes `GET /api/v1/data-availability` and `POST /api/v1/data-availability/ensure` to inspect PostgreSQL coverage and trigger minimal missing-slice backfills. |
| `ingestion.py` | Exposes `POST /api/v1/ingestion/historical`, `GET /api/v1/ingestion/{job_id}`, `/jobs/{job_id}`, and `/jobs/{job_id}/resume` for background ingestion control. |
| `air_quality.py` | Serves ground-first `GET /api/v1/air-quality/current`, historical `GET /api/v1/air-quality/history`, and `POST /api/v1/air-quality/anomaly-detection`. |
| `weather.py` | Serves `GET /api/v1/weather/history` with hourly/daily historical meteorology and automatic Open-Meteo backfill. |
| `forecast.py` | Serves `GET /api/v1/forecast/` for hourly future air-quality predictions strictly separate from historical observations. |
| `dashboard.py` | Serves unified `GET /api/v1/dashboard/air-quality` combining location, current NAQI, stations, trend summary, forecast, and data quality notices. |
| `anomalies.py` | Exposes `/api/v1/anomalies/detect` (inline JSON or PostgreSQL DB mode), `/live`, `/history`, `/{anomaly_id}/verify`, and `/export-verified`. |
| `ml.py` | Exposes `GET /api/v1/ml/model-status` returning artifact metadata, training period, unverified label disclaimers, and location applicability checks. |
| `ventilation.py` | Exposes `POST /api/v1/indoor/simulate` for single-zone indoor PM2.5/PM10/NAQI decay modeling. |
| `purifier.py` | Exposes `POST /api/v1/purifier/recommend` for CADR sizing and purifier ranking. |
| `copilot.py`, `exposure.py`, `household.py`, `impact.py`, `recommendations.py`, `routes.py` | Empty placeholder endpoint files reserved for future modules. |

#### Business & Orchestration Services (`backend/app/services/`)
| File | Responsibility |
|---|---|
| `geocoding_service.py` | Runs rate-limited Nominatim search/reverse geocoding with Open-Meteo fallback and persistent JSON TTL caching (`geocoding_cache.json`). |
| `station_discovery_service.py` | Concurrently queries OpenAQ v3 and CPCB/data.gov.in stations, resolves optional state hints, and ranks stations by Haversine distance and freshness. |
| `historical_ingestion_service.py` | Runs location-based historical downloads, normalizes records to UTC/standard units, tracks per-sensor checkpoints, and persists batches in PostgreSQL. |
| `data_availability_service.py` | Inspects per-pollutant date coverage, classifies complete/partial/miss/stale states, plans minimal missing slices, and prevents concurrent duplicate jobs. |
| `air_quality_service.py` | Implements the ground-station-first current AQI source-selection policy with CPCB NAQI criteria validation and Open-Meteo/DB fallbacks. |
| `air_quality_history_service.py` | Aggregates valid historical pollution and weather rows (`raw`, `hourly`, `daily`) cleanly with pagination and zero synthetic filling. |
| `forecast_service.py` | Fetches hourly Open-Meteo air-quality forecasts, calculates hourly NAQI, and attaches external forecast sufficiency checks. |
| `dashboard_service.py` | Concurrently aggregates all dashboard panels via `asyncio.gather` with isolated per-panel fallback notices. |
| `location_ml_service.py` | Pivots stored PostgreSQL pollution + weather rows, separates physical sensor consistency rules from Isolation Forest scoring, and checks location applicability. |
| `recommendation_service.py` | Empty placeholder file (`purifier.py` currently calls `decision/recommendation_engine.py` directly). |

#### Ingestion, Processing & Engines
| File | Responsibility |
|---|---|
| `ingestion/openaq_client.py` | Connects to OpenAQ v3 (`/locations`, `/latest`, `/sensors/{id}/hours`) and public OpenAQ S3 archives with exponential backoff and checkpointing. |
| `ingestion/cpcb_client.py` | Connects to the official `data.gov.in` CPCB resource and manual local CPCB CSV exports while strictly validating coordinates and units. |
| `ingestion/openmeteo_client.py` | Fetches historical CAMS gridded air-quality reanalysis time series (`station_id=None`). |
| `ingestion/weather_client.py` | Fetches historical archive and recent hourly meteorology (`temperature_2m`, humidity, wind, pressure, precipitation) with retry backoff. |
| `processing/validation.py` | Implements `haversine_km`, heterogeneous timestamp parsing, and physical range validation for pollutants and weather fields. |
| `processing/cleaning.py` | Implements causal weather-to-pollution alignment, CSV dataset cleaning, CO/particulate unit normalization, and UTC conversion for DB storage. |
| `processing/feature_engineering.py`, `normalization.py` | Empty placeholders (feature extraction lives in `ml/features.py`, unit normalization in `processing/cleaning.py`). |
| `engines/location_intelligence.py` | Parses Indian comma-separated locality queries, scores geocoding relevance, and classifies monitoring station data availability (`live_reporting`, `stale_measurements`, `metadata_only`). |
| `engines/naqi.py` | Official Indian CPCB National AQI breakpoint calculator and `meets_cpcb_naqi_requirements` validator. |
| `engines/exposure.py`, `impact.py` | Pure mathematical models estimating inhaled pollutant dose and baseline vs. mitigated exposure reductions. |
| `engines/ventilation.py`, `purifier.py` | Mass-balance indoor air-quality simulator (ACH ventilation + CADR decay + cooking/smoking emissions) and HEPA/carbon purifier recommender. |
| `engines/routing.py`, `decision/routine_planner.py`, `decision/what_if.py` | Empty placeholders; `decision/recommendation_engine.py` coordinates purifier ranking with no-purifier room baselines. |

#### Database Models, Repositories, Migrations & Schemas
| File | Responsibility |
|---|---|
| `db/base.py`, `db/session.py` | SQLAlchemy 2 `DeclarativeBase`, async engine (`asyncpg`), `get_db` session dependency, and sync URL helper for Alembic. |
| `db/anomaly_repository.py` | Deduplicated PostgreSQL persistence, human verification transitions, and verified CSV export for flagged anomalies. |
| `db/observation_repository.py` | Dialect-aware (`PostgreSQL` / `SQLite`) idempotent batch upserts and availability/time-series queries across locations, stations, observations, weather, forecasts, and ingestion metadata. |
| `models/user.py`, `models/household.py` | Core `users` and `households` tables preserving existing auth and room metadata. |
| `models/location.py` | `Location` (`locations`) and `MonitoringStationRecord` (`monitoring_stations`, unique per provider + external station ID). |
| `models/air_quality.py` | Defines `AnomalyDetectionRecord` (`anomaly_detections`), `AirQualityObservation` (`air_quality_observations`), and `IngestionMetadata` (`ingestion_metadata`). |
| `models/weather.py`, `models/forecast.py` | `WeatherObservation` (`weather_observations`) and `ForecastObservation` (`forecast_observations`, isolating future predictions). |
| `models/exposure.py` | Empty placeholder model. |
| `alembic/env.py` & `alembic/versions/` | Migration runner and revisions `0001_create_core_and_anomaly_tables.py` (users, households, anomalies) and `0002_create_location_and_historical_tables.py` (locations, stations, historical observations, weather, forecasts, ingestion metadata). |
| `schemas/*.py` | Pydantic v2 request/response contracts (`auth.py`, `location.py`, `data_availability.py`, `ingestion.py`, `location_apis.py`, `air_quality.py`, `recommendation.py`; `exposure.py` and `forecast.py` are empty placeholders). |

#### Machine Learning, Scripts, LLM Placeholders & Tests
| File | Responsibility |
|---|---|
| `ml/features.py` | Configurable causal feature extractor (`FeatureConfig` + `AnomalyFeatureTransformer`) shared identically by training and inference (no future leakage). |
| `ml/model_registry.py` | Loads/saves versioned `joblib` bundles, serves model metadata, and computes geographic, pollutant-coverage, and distribution-shift applicability checks. |
| `ml/evaluation.py` | Implements verified-label evaluation (`Precision`, `Recall`, `F1`, confusion matrix, FPR/FNR), `unknown` exclusion, and contamination studies. |
| `ml/inference/anomaly_service.py` | Thread-safe preloaded `IsolationForest` scorer separating physical sensor fault flags from ML anomaly scores (`pending` human review). |
| `ml/inference/forecast_service.py`, `ml/training/train_forecast.py` | Evaluates external Open-Meteo forecast sufficiency and compares chronological Ridge lag-weather forecasts against a persistence baseline (minimum 72 hours required). |
| `ml/inference/exposure_service.py` | Empty placeholder file. |
| `ml/training/train_anomaly.py` | Chronological `60/20/20` unsupervised Isolation Forest trainer, feature selector, and artifact serializer (`artifacts/anomaly_iforest.joblib`). |
| `ml/data/` (`city_config.py`, `pipeline.py`, `schemas.py`) | Multi-city config (`CityConfig`), raw data downloader/CSV cleaner for training datasets, and canonical schema definitions. |
| `app/llm/*` (`client.py`, `copilot.py`, `guardrails.py`, `prompts.py`, `tools.py`) | Empty placeholder files reserved for future LLM copilot features. |
| `scripts/` | CLI utilities: `download_pollution_data.py`, `prepare_anomaly_dataset.py`, `evaluate_contamination.py`, and `evaluate_anomaly_model.py`. |
| `tests/` | 15 `unittest` files (`test_airza_engines.py`, `test_data_pipeline.py`, `test_evaluation_methodology.py`, `test_contamination_selection.py`, `test_anomaly_detection_service.py`, `test_air_quality_anomaly_endpoint.py`, `test_postgres_and_verification.py`, `test_location_intelligence.py`, `test_nearby_stations.py`, `test_historical_db_architecture.py`, `test_historical_ingestion_pipeline.py`, `test_data_availability_and_cache.py`, `test_phase6_location_apis.py`, `test_phase7_location_ml.py`, `test_phase9_e2e_and_security.py`). |

---

### Frontend – File Responsibilities

#### Entry, Config, Hooks & Client Libraries
| File | Responsibility |
|---|---|
| `frontend/index.html`, `src/main.tsx` | HTML shell loading typography (Cormorant Garamond, DM Sans, JetBrains Mono) and mounting React root (`StrictMode`). |
| `frontend/package.json`, `tsconfig.json`, `vite.config.ts` | Manages React 18/TypeScript/Vite build config and proxies `/api` traffic during local dev to FastAPI (`127.0.0.1:8000`). |
| `frontend/src/App.tsx` | Root state coordinator: manages active city/locality/station selection, `AbortController` request cancellation on switches, sensitivity profile, exposure session log, modals, and `ErrorBoundary`. |
| `frontend/src/App.css`, `src/index.css` | Complete AIRZA dark-glass design system, animations, responsive grids, station cards, SVG chart styles, and modal styles. |
| `frontend/public/hero-atmosphere.jpg` | Atmospheric backdrop artwork rendered behind the frosted-glass interface. |
| `frontend/src/lib/airQualityApi.ts` | Centralized typed API client covering geocoding/GPS reverse lookup, current AQI + forecast, nearby stations, data availability, ingestion job polling, historical AQ/weather, ML status, anomaly detection, indoor simulation, and purifier recommendations. |
| `frontend/src/lib/naqi.ts`, `src/lib/exposure.ts` | Client-side TypeScript mirrors of Indian NAQI breakpoints and inhaled pollution dose / reduction math. |
| `frontend/src/hooks/useAnimatedNumber.ts` | Smooth ease-out cubic animation hook for transitioning live AQI and PM2.5 numbers. |

#### React UI Components (`frontend/src/components/`)
| File | Responsibility |
|---|---|
| `Navbar.tsx` | Fixed translucent top bar with section anchor links, active city indicator, sensitivity profile trigger, exposure log badge, and search modal trigger. |
| `AtmosphereCanvas.tsx` | Subtle animated particulate/wind canvas synced dynamically to live AQI/PM2.5 severity. |
| `AirWindowCard.tsx` | Hero 24-hour clean-air window sparkline card with interactive hour scrubbing, quick preset switcher, and honest `Station` / `Live` / `Stale` / `Baseline` status badge. |
| `CitySearchModal.tsx` | Command-style switcher (`/`) with debounced Phase 1 Indian locality autocomplete (`>= 3` chars), GPS reverse-geocoding button (`Use my current location`), and quick Indian city directory. |
| `CityBreakdownSection.tsx` | Core multi-tab workbench (`1. What's in the air`, `2. Best time to go out`, `3. Should I open windows?`, `4. Stations & History`), showing selected coordinates, provenance/freshness bar, and loading nearby stations + ML applicability status. |
| `StationDiscoveryPanel.tsx` | Renders discovered OpenAQ/CPCB stations sorted by distance with monitor type, reporting pollutants, latest timestamp, live/stale/metadata-only badges, partial provider warnings, and click-to-select station inspection. |
| `HistoricalDataPanel.tsx` | Interactive gap-aware SVG chart (`PM2.5`–`O3`, hourly/daily, ground vs. gridded CAMS, date picker) that leaves missing intervals visibly disconnected, plus weather chips and Phase 5 backfill job progress controls. |
| `AnomalyDetectionPanel.tsx` | Displays Isolation Forest anomaly scores, 24h anomalous hour counts, peak risk hour, explanation drivers, simulated spike testing, and ML applicability warnings. |
| `IndoorRoomSimulator.tsx` | Interactive room ventilation & HEPA purifier simulator backed by `/api/v1/indoor/simulate` and `/api/v1/purifier/recommend`. |
| `AirExplainerDemo.tsx` | Visual micro-explainers translating PM2.5/PM10 size and clean-air window selection into intuitive guidance. |
| `ExposureImpactSection.tsx` | Calculates personal inhaled dose and exposure savings across resting/walking/running activity presets and saves sessions to the log. |
| `NaqiGuidanceSection.tsx` | Reference breakdown of Indian CPCB NAQI health bands (`Good` through `Severe`) with active band highlighting. |
| `ProfileModal.tsx`, `LogDrawer.tsx` | Modals/drawers for switching respiratory sensitivity profiles (Standard, Sensitive Asthma/Child/Senior, Outdoor Athlete) and reviewing saved exposure logs. |
| `ErrorBoundary.tsx` | React error boundary isolating UI exceptions cleanly with a one-click retry action. |

#### Documentation (`docs/`)
| File | Responsibility |
|---|---|
| `docs/api_documentation.md` | API endpoint usage notes and payload documentation. |
| `docs/architecture.md` | Empty placeholder file (architecture is documented directly in `README.md`). |
