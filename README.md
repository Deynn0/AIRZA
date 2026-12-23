# AIRZA — Location-Aware Air Quality Intelligence Platform

AIRZA is a full-stack air-quality monitoring, historical intelligence, indoor exposure simulation, and anomaly detection platform built with FastAPI, PostgreSQL, Scikit-learn, and React/TypeScript.

---

## System Architecture & End-to-End Workflow

AIRZA separates real-time ground monitoring, historical reanalysis/ingestion, future forecasts, and machine learning evaluation across a 9-phase modular architecture so any Indian city, district, town, or locality can be resolved without conflating modelled estimates and physical station measurements.

```mermaid
flowchart TB
    User(["User\nCity / Locality / GPS"])

    subgraph FE["Frontend Layer (Phase 8)"]
        P8_UI["React + TypeScript SPA\nSearch, GPS & Request Cancellation"]
        P8_DASH["Interactive Dashboard\nStations, Gap-Aware Charts & Alerts"]
    end

    subgraph EXT["External Data Providers"]
        P1_GEO["OpenStreetMap Nominatim\n& Open-Meteo Geocoding"]
        P2_OAQ["OpenAQ v3 API\nLocations, Sensors & History"]
        P2_CPCB["data.gov.in CPCB API\nCAAQMS Snapshots"]
        P4_OM["Open-Meteo Air Quality & Weather\nGridded CAMS, Archive & Forecasts"]
    end

    subgraph BE["FastAPI Backend & Cache Layer (Phases 1, 2, 4, 5, 6)"]
        P1["Phase 1: Location Intelligence\nRanking & TTL Geocoding Cache"]
        P2["Phase 2: Station Discovery\nHaversine & Live/Stale Classification"]
        P6_SEL["Data Quality & Source Selection\nGround Station Priority + NAQI Criteria"]
        P4["Phase 4: Historical Ingestion Pipeline\nBackoff, Pagination, Normalization & Resume"]
        P5["Phase 5: Smart Cache & Availability\nPer-Pollutant Gaps & Job Deduplication"]
        P6_API["Phase 6: Location-Aware APIs\nCurrent, History, Weather, Forecast, Dashboard"]
    end

    subgraph DB["PostgreSQL + Alembic 0002 (Phase 3)"]
        PG_LOC[("locations &\nmonitoring_stations")]
        PG_OBS[("air_quality_observations\nweather_observations\nforecast_observations")]
        PG_META[("ingestion_metadata &\nanomaly_detections")]
    end

    subgraph ML["Machine Learning Engine (Phase 7)"]
        P7_IF["Isolation Forest Anomaly Detector\nSeparate Physical Consistency Rules"]
        P7_APP["Model Registry & Applicability\nAhmedabad Domain & Distribution Checks"]
        P7_FC["Forecast Evaluation\nRidge Regression vs Persistence Baseline"]
    end

    subgraph QA["Cross-Cutting Verification Layer (Phase 9)"]
        V_BE["71 Automated Backend Tests\nE2E, Migration Roundtrip & Replay"]
        V_SEC["Security & Validation Checks\nJWT Auth, SQLi & Bounds Enforcement"]
        V_FE["Frontend Production Verification\nTypeScript Check & Vite Build"]
    end

    User -->|"Search query or GPS coords"| P8_UI
    P8_UI -->|"Location / reverse lookup"| P1
    P1 <-->|"Rate-limited lookup & fallback"| P1_GEO
    P1 -->|"Resolved coordinates"| P2

    P2 <-->|"Station metadata & latest"| P2_OAQ
    P2 <-->|"CPCB snapshot lookup"| P2_CPCB
    P2 -->|"Ranked stations & status"| P6_SEL

    P4 <-->|"Sensor hourly history"| P2_OAQ
    P4 <-->|"Filtered snapshot records"| P2_CPCB
    P4 <-->|"Gridded AQ & historical weather"| P4_OM
    P4 -->|"Validated UTC / normalized upserts"| PG_LOC
    P4 -->|"SHA-256 deduplicated rows"| PG_OBS
    P4 <-->|"Checkpoints & missing ranges"| PG_META

    P5 <-->|"Inspect pollutant & date coverage"| PG_OBS
    P5 <-->|"Active job deduplication"| PG_META
    P5 -->|"Trigger backfill for missing slices"| P4

    P6_SEL -->|"Source-tagged current AQ & NAQI"| P6_API
    P5 -->|"Cached or freshly backfilled series"| P6_API
    P6_API <-->|"Live hourly forecast feed"| P4_OM

    PG_OBS -->|"Historical AQ & weather features"| P7_IF
    PG_OBS -->|"Hourly time-series >= 72h"| P7_FC
    P7_IF -->|"Unverified flagged detections"| PG_META
    P7_IF --> P7_APP
    P7_APP -->|"Scores & applicability warnings"| P6_API
    P7_FC -->|"Sufficiency & baseline metrics"| P6_API

    P6_API -->|"Typed JSON responses"| P8_DASH
    P8_DASH -->|"Source, freshness, charts & alerts"| User

    QA -.->|"Validates APIs & contracts"| BE
    QA -.->|"Verifies schema & Alembic 0002"| DB
    QA -.->|"Checks schema & applicability honesty"| ML
    QA -.->|"Verifies TS & bundle output"| FE
```

---

## Phase-by-Phase Architecture Breakdown

| Phase | Module | Main Responsibility | Technologies |
|---|---|---|---|
| Phase 1 | Location Intelligence | Geocoding and location resolution | Nominatim, Open-Meteo |
| Phase 2 | Station Discovery | Nearby ground monitoring stations | OpenAQ v3, CPCB |
| Phase 3 | Database | Persistent storage | PostgreSQL, SQLAlchemy, Alembic |
| Phase 4 | Historical Ingestion | Historical data collection | FastAPI, BackgroundTasks |
| Phase 5 | Smart Cache | Missing data and freshness management | PostgreSQL, caching |
| Phase 6 | API Layer | Location-aware air-quality APIs | FastAPI, Pydantic |
| Phase 7 | ML Engine | Anomaly detection and forecast evaluation | Scikit-learn, Isolation Forest, Ridge |
| Phase 8 | Frontend | Interactive dashboard | React, TypeScript, Vite |
| Phase 9 | Verification | Testing and security validation | unittest, JWT, SQL validation |

---

## End-to-End Data Flow

1. **User provides a location**: The user enters any Indian city or locality (for example, `Maninagar, Ahmedabad`) or shares browser GPS coordinates from the React interface.
2. **Coordinate resolution (Phase 1)**: AIRZA parses comma-separated locality/city components, queries OpenStreetMap Nominatim (respecting its rate limit with a 24-hour TTL cache) with Open-Meteo geocoding fallback, and ranks candidates by Indian administrative hierarchy instead of blindly picking the first hit.
3. **Monitoring station discovery (Phase 2)**: Using Haversine distance, AIRZA concurrently queries OpenAQ v3 and the official `data.gov.in` CPCB resource within the configured radius, skipping invalid coordinates and classifying each station as `live_reporting`, `stale_measurements`, `metadata_only`, or `missing_measurements`.
4. **External retrieval & source selection (Phases 2 & 6)**: For live current AQI, AIRZA selects the closest live ground station that satisfies Indian CPCB NAQI pollutant criteria before falling back to Open-Meteo gridded estimates or cached PostgreSQL records.
5. **Validation, normalization & storage (Phases 3 & 4)**: Historical ingestion jobs (`BackgroundTasks`) retrieve paginated sensor records and gridded reanalysis with exponential backoff, convert timestamps to UTC, harmonize units (`µg/m³` for particulates/gases, `mg/m³` for CO), drop invalid measurements while preserving missing (`null`) flags, and upsert deduplicated rows via SHA-256 keys into PostgreSQL (`0002_location_historical_tables`).
6. **Smart cache & missing-slice detection (Phase 5)**: Before running external downloads for historical queries, AIRZA inspects `air_quality_observations` per individual pollutant and calendar date, reuses complete cache hits, fetches only minimal uncovered `(date_range, pollutant)` slices, and deduplicates concurrent or active DB ingestion jobs.
7. **Location-aware APIs (Phase 6)**: FastAPI routes expose current AQI (`/api/v1/air-quality/current`), hourly/daily aggregated pollution history (`/api/v1/air-quality/history`), weather history (`/api/v1/weather/history`), forecasts (`/api/v1/forecast/`), and the unified dashboard payload (`/api/v1/dashboard/air-quality`).
8. **ML analysis & applicability checks (Phase 7)**: The Isolation Forest anomaly pipeline reads historical PostgreSQL pollutant and weather observations, evaluates physical sensor-consistency rules separately from ML scores, checks Ahmedabad domain applicability and distribution shift (`/api/v1/ml/model-status`), and compares local Ridge forecasting against persistence baselines without training speculative per-locality models.
9. **Interactive frontend presentation (Phase 8)**: React components render NAQI scores, nearby monitoring station cards, gap-aware SVG historical charts, historical weather strips, model applicability notes, and explicit data freshness/source indicators with request cancellation (`AbortController`) and error boundaries.

---

## Important Architecture & Data Integrity Notes

- **Ground-station vs. gridded separation**: Ground monitoring readings (`ground_station`) and Open-Meteo CAMS reanalysis (`gridded_modelled`) are constrained and tagged separately in PostgreSQL and API schemas; modelled gridded outputs are never labelled as direct ground-station observations.
- **No fabricated missing readings**: Missing sensor intervals and null readings are flagged (`data_quality_status = 'missing'`) or dropped when physically invalid, and historical charts leave missing intervals disconnected rather than interpolating across gaps.
- **ML applicability & unverified labels**: The Isolation Forest artifact (`anomaly_iforest.joblib`) was trained unsupervised on Ahmedabad observations (`evaluation_status: pending_verified_labels`). AIRZA explicitly flags out-of-domain cities (such as Delhi or Mumbai) and withholding of verified precision/recall claims until independent ground-truth labels exist.
- **External forecasts vs. local ML forecasting**: Future predictions live in `forecast_observations` and `/api/v1/forecast/` cleanly separated from historical tables; Open-Meteo serves primary hourly forecasts while Ridge regression acts solely as an evaluated baseline comparison when sufficient (`>= 72h`) history exists.
- **Schema vs. populated history**: Having Phase 3 PostgreSQL tables and Phase 4 ingestion jobs implemented does not populate historical records automatically across India; ingestion is triggered on demand per selected location and date window.

---

## Project Readiness & Verification Status

AIRZA has completed core development across Phases 1–9, **but is not yet approved for unauthenticated public production deployment** until the pending operational and security items below are completed:

| Area | Status | Details |
|---|---|---|
| Phases 1–9 Core Architecture | Completed | Location intelligence, station discovery, PostgreSQL schema, ingestion, smart cache, unified APIs, ML applicability, and React integration implemented |
| Backend Automated Tests | Passed | 71 unit and integration tests passed (`python -m unittest discover -s tests -v`) using mocked provider/DB fixtures |
| Frontend Production Build | Passed | `tsc && vite build` succeeded cleanly (`1597 modules transformed`) |
| Database Schema & Migrations | Applied | PostgreSQL upgraded to Alembic revision `0002_location_historical_tables (head)` |
| Historical Database Population | Pending | 0 bulk rows preloaded in local PostgreSQL (`locations`, `monitoring_stations`, `air_quality_observations`, `weather_observations`, `forecast_observations`, `ingestion_metadata`) |
| Interactive Browser Verification | Pending | Full live click-through testing of GPS geolocation, station switching, and gap charts in a running browser session pending |
| Auth / Endpoint Hardening | Pending | `/api/v1/auth/*` enforces JWT, while ingestion, `/data-availability/ensure`, and verification routes still need admin/user auth gating before public exposure |
| Application Rate Limiting | Pending | No ASGI/reverse-proxy IP throttling middleware enforced yet |
| Real-World ML Validation | Pending | Anomaly detection currently reports `pending_verified_labels`; precision, recall, and F1 await verified ground-truth labels |

---

## Local Setup & Verification

### Backend
```bash
cd backend
cp .env.example .env
# Set DATABASE_URL, AIRZA_JWT_SECRET_KEY, OPENAQ_API_KEY, DATA_GOV_IN_API_KEY
pip install -r requirements.txt
python -m alembic upgrade head
python -m unittest discover -s tests -v
uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm run build
npm run dev
```

For detailed anomaly and core API examples, see [docs/api_documentation.md](docs/api_documentation.md).
