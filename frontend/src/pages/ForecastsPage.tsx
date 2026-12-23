import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, RefreshCw } from 'lucide-react';
import { forecastApi } from '../api/forecastApi';
import { TimeSeriesChart } from '../components/charts/TimeSeriesChart';
import { KpiCard } from '../components/common/KpiCard';
import { DataCategoryTag, EmptyState, ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';
import type { ForecastResponse } from '../types/api';
import { formatShortTime } from '../utils/severity';

export const ForecastsPage: React.FC = () => {
  const { location } = useLocationContext();
  const [hours, setHours] = useState<number>(24);
  const [data, setData] = useState<ForecastResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadForecast = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await forecastApi.getForecast(
          {
            latitude: location.latitude,
            longitude: location.longitude,
            hours,
            city: location.city ?? location.name,
          },
          signal
        );
        if (!signal?.aborted) setData(res);
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load air quality forecast.');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [location.latitude, location.longitude, hours, location.city, location.name]
  );

  useEffect(() => {
    const ctrl = new AbortController();
    void loadForecast(ctrl.signal);
    return () => ctrl.abort();
  }, [loadForecast]);

  const items = data?.data ?? [];
  const pmSeries = useMemo(
    () => [
      {
        id: 'fc-pm25',
        name: 'PM2.5 Forecast',
        color: '#059669',
        unit: 'µg/m³',
        points: items.map((i) => ({
          timestamp: i.time,
          label: formatShortTime(i.time),
          value: i.pollutants?.pm25 ?? null,
          secondary: i.aqi != null ? `NAQI ${i.aqi} (${i.category ?? ''})` : undefined,
        })),
      },
      {
        id: 'fc-pm10',
        name: 'PM10 Forecast',
        color: '#0284c7',
        unit: 'µg/m³',
        points: items.map((i) => ({
          timestamp: i.time,
          label: formatShortTime(i.time),
          value: i.pollutants?.pm10 ?? null,
        })),
      },
    ],
    [items]
  );

  const gasSeries = useMemo(
    () => [
      {
        id: 'fc-no2',
        name: 'NO2 Forecast',
        color: '#d97706',
        unit: 'µg/m³',
        points: items.map((i) => ({
          timestamp: i.time,
          label: formatShortTime(i.time),
          value: i.pollutants?.nitrogen_dioxide ?? null,
        })),
      },
      {
        id: 'fc-o3',
        name: 'O3 Forecast',
        color: '#7c3aed',
        unit: 'µg/m³',
        points: items.map((i) => ({
          timestamp: i.time,
          label: formatShortTime(i.time),
          value: i.pollutants?.ozone ?? null,
        })),
      },
    ],
    [items]
  );

  if (loading && !data) {
    return (
      <div className="page-stack">
        <LoadingSkeleton rows={4} height={96} />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="page-stack">
        <ErrorState message={error} onRetry={() => void loadForecast()} />
      </div>
    );
  }

  const aqis = items.map((i) => i.aqi).filter((v): v is number => typeof v === 'number');
  const minAqi = aqis.length ? Math.min(...aqis) : null;
  const maxAqi = aqis.length ? Math.max(...aqis) : null;

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Air Quality Forecast · /api/v1/forecast/</span>
          <h1>Forecast — {location.name}</h1>
          <p>{data?.model_note}</p>
        </div>

        <div className="header-actions">
          <div className="segmented-tabs">
            {[24, 48, 72].map((h) => (
              <button
                key={h}
                type="button"
                className={hours === h ? 'is-active' : ''}
                onClick={() => setHours(h)}
              >
                {h}h
              </button>
            ))}
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void loadForecast()}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'spin' : ''} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      <div className="kpi-grid">
        <KpiCard
          label="Forecast Category"
          value={data?.data_category ?? 'forecast_prediction'}
          subtitle={`Source: ${data?.source ?? 'open_meteo_forecast'}`}
          badge={<DataCategoryTag kind="forecast" />}
          icon={<Activity size={16} />}
        />
        <KpiCard
          label="Predicted NAQI Range"
          value={minAqi != null && maxAqi != null ? `${minAqi} – ${maxAqi}` : '—'}
          subtitle={`Over next ${data?.forecast_hours ?? hours} hours`}
        />
        <KpiCard
          label="Forecast Sufficiency"
          value={data?.external_forecast_sufficiency?.is_sufficient ? 'Sufficient' : 'Limited'}
          subtitle={`Available hours: ${data?.external_forecast_sufficiency?.available_hours ?? items.length}`}
        />
        <KpiCard
          label="Time Horizon"
          value={
            items.length >= 2
              ? `${formatShortTime(items[0].time)} → ${formatShortTime(items[items.length - 1].time)}`
              : '—'
          }
          subtitle={`${items.length} hourly steps`}
        />
      </div>

      {items.length === 0 ? (
        <EmptyState
          title="No forecast data available"
          message="The backend forecast endpoint did not return hourly predictions for this location."
        />
      ) : (
        <div className="two-col-grid">
          <TimeSeriesChart
            title="Predicted Particulate Matter (PM2.5 & PM10)"
            subtitle="Strictly model forecast — separate from ground observations"
            yAxisLabel="µg/m³"
            series={pmSeries}
          />
          <TimeSeriesChart
            title="Predicted Gaseous Pollutants (NO2 & O3)"
            subtitle="Hourly atmospheric dispersion forecast"
            yAxisLabel="µg/m³"
            series={gasSeries}
          />
        </div>
      )}
    </div>
  );
};
