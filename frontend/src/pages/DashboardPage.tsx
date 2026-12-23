import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Clock,
  MapPin,
  Radio,
  RefreshCw,
  Wind,
} from 'lucide-react';
import { anomalyApi } from '../api/anomalyApi';
import { dashboardApi } from '../api/dashboardApi';
import { KpiCard } from '../components/common/KpiCard';
import { DataCategoryTag, EmptyState, ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { TimeSeriesChart } from '../components/charts/TimeSeriesChart';
import { useLocationContext } from '../context/LocationContext';
import type { AppRoute } from '../App';
import type { DashboardAirQualityResponse, MlModelStatusResponse } from '../types/api';
import { formatShortTime, formatTimestamp, getSeverityFromCategory, sourceLabel } from '../utils/severity';

export const DashboardPage: React.FC<{ onNavigate: (route: AppRoute) => void }> = ({ onNavigate }) => {
  const { location } = useLocationContext();
  const [data, setData] = useState<DashboardAirQualityResponse | null>(null);
  const [mlStatus, setMlStatus] = useState<MlModelStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [dashRes, mlRes] = await Promise.all([
          dashboardApi.getUnifiedDashboard(
            {
              latitude: location.latitude,
              longitude: location.longitude,
              trend_days: 7,
              station_limit: 5,
              forecast_hours: 24,
            },
            signal
          ),
          anomalyApi
            .getModelStatus(
              {
                city: location.city ?? location.name,
                latitude: location.latitude,
                longitude: location.longitude,
              },
              signal
            )
            .catch(() => null),
        ]);
        if (!signal?.aborted) {
          setData(dashRes);
          setMlStatus(mlRes);
        }
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load dashboard.');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [location.latitude, location.longitude, location.city, location.name]
  );

  useEffect(() => {
    const ctrl = new AbortController();
    void loadDashboard(ctrl.signal);
    return () => ctrl.abort();
  }, [loadDashboard]);

  const current = data?.current_air_quality;
  const naqi = current?.naqi;
  const severity = getSeverityFromCategory(naqi?.category, naqi?.aqi);
  const nearestStation = data?.nearby_stations_summary?.stations?.[0];

  const forecastSeries = useMemo(() => {
    const hourly = data?.forecast_summary?.hourly ?? [];
    return [
      {
        id: 'fc-pm25',
        name: 'Forecast PM2.5',
        color: '#059669',
        unit: 'µg/m³',
        points: hourly.slice(0, 24).map((h) => ({
          timestamp: h.time,
          label: formatShortTime(h.time),
          value: h.pollutants?.pm25 ?? null,
          secondary: h.aqi != null ? `NAQI ${h.aqi}` : undefined,
        })),
      },
      {
        id: 'fc-pm10',
        name: 'Forecast PM10',
        color: '#0ea5e9',
        unit: 'µg/m³',
        points: hourly.slice(0, 24).map((h) => ({
          timestamp: h.time,
          label: formatShortTime(h.time),
          value: h.pollutants?.pm10 ?? null,
        })),
      },
    ];
  }, [data]);

  const historicalSeries = useMemo(() => {
    const pts = (data?.historical_trend_summary?.points ?? []).filter(
      (p) => p.pollutant === 'PM2.5'
    );
    return [
      {
        id: 'hist-pm25',
        name: 'Observed PM2.5 (Daily)',
        color: '#064e3b',
        unit: 'µg/m³',
        points: pts.map((p) => ({
          timestamp: p.timestamp,
          label: p.timestamp.slice(0, 10),
          value: p.value,
          secondary: `${p.provider} (n=${p.sample_count})`,
        })),
      },
    ];
  }, [data]);

  if (loading && !data) {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Environmental Intelligence Dashboard</h1>
            <p>Loading live station, cache, and forecast streams for {location.name}...</p>
          </div>
        </div>
        <LoadingSkeleton rows={4} height={96} />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="page-stack">
        <ErrorState message={error} onRetry={() => void loadDashboard()} />
      </div>
    );
  }

  const isGround = current?.selected_source === 'ground_station';

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Unified Overview · /api/v1/dashboard/air-quality</span>
          <h1>{location.name}</h1>
          <p>
            <MapPin size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
            {location.latitude.toFixed(4)}°N, {location.longitude.toFixed(4)}°E ·{' '}
            {location.state ? `${location.state}, ` : ''}
            {location.country}
          </p>
        </div>

        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadDashboard()}
          disabled={loading}
        >
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* Data Quality & Source Separation Notices */}
      {data?.data_quality_notices && data.data_quality_notices.length > 0 && (
        <div className="notice-banner" role="status">
          <AlertTriangle size={15} />
          <div>
            <strong>Data Quality &amp; Provenance Notices</strong>
            <ul>
              {data.data_quality_notices.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {/* Primary KPI Strip */}
      <div className="kpi-grid">
        <KpiCard
          label="Indian CPCB NAQI"
          value={
            current?.naqi_requirements_met === false
              ? 'Withheld'
              : naqi?.aqi ?? '—'
          }
          subtitle={
            current?.naqi_requirements_met === false
              ? 'Requires ≥ 3 CPCB pollutants including PM2.5 or PM10'
              : `${severity.label} · Dominant: ${naqi?.dominant_pollutant ?? '—'}`
          }
          accentColor={severity.color}
          badge={<DataCategoryTag kind={isGround ? 'ground' : 'gridded'} />}
          icon={<Wind size={16} />}
        />

        <KpiCard
          label="PM2.5"
          value={
            current?.pollutants?.pm25 !== null && current?.pollutants?.pm25 !== undefined
              ? Math.round(current.pollutants.pm25)
              : '—'
          }
          unit="µg/m³"
          subtitle={`PM10: ${current?.pollutants?.pm10 != null ? `${Math.round(current.pollutants.pm10)} µg/m³` : '—'}`}
          icon={<Activity size={16} />}
        />

        <KpiCard
          label="Nearest Monitoring Station"
          value={nearestStation ? `${nearestStation.distance_km.toFixed(2)} km` : 'None'}
          subtitle={
            nearestStation
              ? `${nearestStation.station_name} (${nearestStation.provider})`
              : 'No station within default radius'
          }
          icon={<Radio size={16} />}
        />

        <KpiCard
          label="Freshness & Cache"
          value={current?.data_freshness ?? 'unknown'}
          subtitle={`Updated: ${formatTimestamp(current?.time)}`}
          badge={
            <DataCategoryTag
              kind={current?.data_freshness === 'stale' ? 'stale' : 'historical'}
              label={`DB Cache: ${data?.data_availability?.cache_status ?? 'unknown'}`}
            />
          }
          icon={<Clock size={16} />}
        />
      </div>

      {/* Pollutant Breakdown + Provenance Card */}
      <div className="two-col-grid">
        <div className="surface-card">
          <div className="card-header-row">
            <div>
              <h3>Current Pollutants</h3>
              <p className="card-sub">
                Source: {sourceLabel(current?.selected_source, current?.source)}
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigate('/air-quality')}
            >
              <span>Full Breakdown</span>
              <ArrowRight size={13} />
            </button>
          </div>

          <div className="mini-pollutants-grid">
            {[
              { label: 'PM2.5', val: current?.pollutants?.pm25, unit: 'µg/m³' },
              { label: 'PM10', val: current?.pollutants?.pm10, unit: 'µg/m³' },
              { label: 'NO2', val: current?.pollutants?.nitrogen_dioxide, unit: 'µg/m³' },
              { label: 'O3', val: current?.pollutants?.ozone, unit: 'µg/m³' },
              { label: 'SO2', val: current?.pollutants?.sulphur_dioxide, unit: 'µg/m³' },
              { label: 'CO', val: current?.pollutants?.carbon_monoxide_mg, unit: 'mg/m³' },
            ].map((item) => (
              <div key={item.label} className="mini-pol-cell">
                <span>{item.label}</span>
                <strong>
                  {item.val !== null && item.val !== undefined ? item.val.toFixed(1) : '—'}{' '}
                  <small>{item.unit}</small>
                </strong>
              </div>
            ))}
          </div>

          {naqi?.health_message && (
            <p className="advisory-note">{naqi.health_message}</p>
          )}
        </div>

        <div className="surface-card">
          <div className="card-header-row">
            <div>
              <h3>Nearby Stations &amp; ML Status</h3>
              <p className="card-sub">
                {data?.nearby_stations_summary?.usable_stations_count ?? 0} live of{' '}
                {data?.nearby_stations_summary?.total_stations ?? 0} discovered
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigate('/stations')}
            >
              <span>Explore Stations</span>
              <ArrowRight size={13} />
            </button>
          </div>

          <div className="compact-list">
            {(data?.nearby_stations_summary?.stations ?? []).slice(0, 3).map((st) => (
              <div key={st.station_id} className="compact-list-row">
                <div>
                  <strong>{st.station_name}</strong>
                  <span>
                    {st.provider} · {st.reporting_pollutants.join(', ') || 'Metadata only'}
                  </span>
                </div>
                <span className="mono-badge">{st.distance_km.toFixed(2)} km</span>
              </div>
            ))}
          </div>

          {mlStatus?.applicability_assessment && (
            <div className="ml-inline-box">
              <div>
                <strong>ML Anomaly Domain:</strong>{' '}
                {mlStatus.applicability_assessment.applicability_status.replace(/_/g, ' ')}
              </div>
              {mlStatus.applicability_assessment.warnings[0] && (
                <p>{mlStatus.applicability_assessment.warnings[0]}</p>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Strictly Separated Forecast vs Historical Charts */}
      <div className="two-col-grid">
        <div>
          <div className="chart-section-label">
            <DataCategoryTag kind="forecast" label="Forecast Prediction (Open-Meteo)" />
            <button
              type="button"
              className="link-btn"
              onClick={() => onNavigate('/forecast')}
            >
              Open Forecast Page →
            </button>
          </div>
          {forecastSeries[0].points.length > 0 ? (
            <TimeSeriesChart
              title="24-Hour Air Quality Forecast"
              subtitle={`Range: ${data?.forecast_summary?.min_predicted_aqi ?? '—'}–${data?.forecast_summary?.max_predicted_aqi ?? '—'} NAQI`}
              yAxisLabel="µg/m³"
              series={forecastSeries}
            />
          ) : (
            <EmptyState
              title="No forecast data returned"
              message="Forecast provider did not return hourly predictions for this location."
            />
          )}
        </div>

        <div>
          <div className="chart-section-label">
            <DataCategoryTag kind="historical" label="Historical Ground Observations (PostgreSQL)" />
            <button
              type="button"
              className="link-btn"
              onClick={() => onNavigate('/history')}
            >
              Open Historical Analysis →
            </button>
          </div>
          {historicalSeries[0].points.length > 0 ? (
            <TimeSeriesChart
              title="7-Day Cached Ground Station Trend"
              subtitle={`${data?.historical_trend_summary?.start_date} to ${data?.historical_trend_summary?.end_date}`}
              yAxisLabel="µg/m³"
              series={historicalSeries}
              breakGapMs={86400 * 1000 * 1.5}
            />
          ) : (
            <EmptyState
              title="No cached historical ground rows yet"
              message={`PostgreSQL cache status is "${data?.data_availability?.cache_status ?? 'cache_miss'}". Open Historical Analysis to backfill missing dates on demand.`}
              action={
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onNavigate('/history')}
                >
                  Open Historical Analysis
                </button>
              }
            />
          )}
        </div>
      </div>
    </div>
  );
};
