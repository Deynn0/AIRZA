# AIRZA Backend API Documentation

Interactive OpenAPI/Swagger docs are served by FastAPI at `/docs` and `/redoc`.

## Anomaly Detection

### `POST /api/v1/air-quality/anomaly-detection`
Evaluates an air-quality and weather observation using AIRZA's preloaded unsupervised Isolation Forest model and causal feature pipeline.

#### Request Body
```json
{
  "location": "Ahmedabad",
  "station_id": "ahm_maninagar",
  "timestamp": "2026-12-23T11:00:00+05:30",
  "latitude": 23.0026,
  "longitude": 72.5919,
  "pollutants": {
    "pm25": 180.0,
    "pm10": 220.0,
    "no2": 85.0,
    "co_mg": 2.1
  },
  "weather": {
    "temperature": 30.0,
    "humidity": 65.0,
    "wind_speed": 5.0,
    "wind_direction": 280.0
  },
  "persist": true
}
```

#### Response (`200 OK`)
```json
{
  "location": "Ahmedabad",
  "station_id": "ahm_maninagar",
  "timestamp": "2026-12-23T11:00:00+05:30",
  "anomaly_detected": true,
  "anomaly_score": -0.0412,
  "status": "unusual_pollution_reading",
  "risk_level": "Anomaly",
  "verification_status": "unverified",
  "is_confirmed_incident": false,
  "pollutants": {
    "pm25": 180.0,
    "pm10": 220.0,
    "no2": 85.0,
    "o3": null,
    "co_mg": 2.1,
    "so2": null
  },
  "weather": {
    "temperature": 30.0,
    "humidity": 65.0,
    "wind_speed": 5.0,
    "wind_direction": 280.0,
    "surface_pressure": null,
    "precipitation": null
  },
  "drivers": [
    "Elevated fine particulate load (PM2.5 180 µg/m³)"
  ],
  "message": "Unusual pollution pattern detected. Further verification is recommended."
}
```

#### Error Responses
* `422 Unprocessable Content`: Invalid pollutant/weather bounds, empty pollutants, or unparseable timestamp.
* `503 Service Unavailable`: Trained anomaly model artifact is unavailable (internal file paths are never exposed).

---

## Additional Core Endpoints
* `GET /health` — Health check.
* `GET /api/v1/air-quality/current` — Live Open-Meteo current pollutants + Indian NAQI.
* `GET /api/v1/forecast/` — 24–72h Open-Meteo forecast + hourly Indian NAQI.
* `POST /api/v1/anomalies/detect`, `GET /api/v1/anomalies/live`, `GET /api/v1/anomalies/history` — Batch/live anomaly scanning and unverified anomaly history.
* `POST /api/v1/indoor/simulate` — Single-zone indoor air mass-balance simulation.
* `POST /api/v1/purifier/recommend` — Room-sized CADR calculation and purifier recommendations.
* `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout` — JWT authentication.
