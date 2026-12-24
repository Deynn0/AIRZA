import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { CloudRain, Database, DownloadCloud, Play, RefreshCw, Thermometer, Wind } from 'lucide-react';
import { historicalApi } from '../api/historicalApi';
import { buildCacheKey, cachedFetch, getCachedValue, invalidateCache } from '../api/queryCache';
import { HistoricalDailyChart } from '../components/charts/HistoricalDailyChart';
import { KpiCard } from '../components/common/KpiCard';
import { DataCategoryTag, EmptyState, ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';
import type {
  HistoricalAirQualityResponse,
  HistoricalWeatherResponse,
  IngestionJobResponse,
} from '../types/api';

const POLLUTANTS = ['PM2.5', 'PM10', 'NO2', 'SO2', 'CO', 'O3'] as const;

function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 86400 * 1000).toISOString().slice(0, 10);
}

export const HistoricalAnalysisPage: React.FC = () => {
  const { location } = useLocationContext();

  const [pollutant, setPollutant] = useState<string>('PM2.5');
  const [aggregation, setAggregation] = useState<'raw' | 'hourly' | 'daily'>('daily');
  const [dataType, setDataType] = useState<'ground_station' | 'gridded_modelled'>('ground_station');
  const [startDate, setStartDate] = useState<string>(() => isoDaysAgo(14));
  const [endDate, setEndDate] = useState<string>(() => isoDaysAgo(0));
  const [page, setPage] = useState<number>(1);

  const historyCacheKey = buildCacheKey('air-quality-history', {
    latitude: location.latitude,
    longitude: location.longitude,
    startDate,
    endDate,
    pollutant,
    dataType,
    aggregation,
    page,
  });
  const weatherCacheKey = buildCacheKey('weather-history', {
    latitude: location.latitude,
    longitude: location.longitude,
    startDate,
    endDate,
    aggregation: aggregation === 'raw' ? 'hourly' : aggregation,
  });

  const [history, setHistory] = useState<HistoricalAirQualityResponse | null>(
    () => getCachedValue<HistoricalAirQualityResponse>(historyCacheKey) ?? null
  );
  const [weather, setWeather] = useState<HistoricalWeatherResponse | null>(
    () => getCachedValue<HistoricalWeatherResponse>(weatherCacheKey) ?? null
  );
  const [job, setJob] = useState<IngestionJobResponse | null>(null);

  const [loading, setLoading] = useState<boolean>(
    () => !(getCachedValue(historyCacheKey) && getCachedValue(weatherCacheKey))
  );
  const [ingesting, setIngesting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const availability = history?.availability;

  const loadData = useCallback(
    async (targetPage = page, force = false, isCancelled?: () => boolean) => {
      const targetHistoryKey = buildCacheKey('air-quality-history', {
        latitude: location.latitude,
        longitude: location.longitude,
        startDate,
        endDate,
        pollutant,
        dataType,
        aggregation,
        page: targetPage,
      });

      if (!force) {
        const cachedHist = getCachedValue<HistoricalAirQualityResponse>(targetHistoryKey);
        const cachedWeather = getCachedValue<HistoricalWeatherResponse>(weatherCacheKey);
        if (cachedHist && cachedWeather) {
          setHistory(cachedHist);
          setWeather(cachedWeather);
          setLoading(false);
          setError(null);
          return;
        }
      }

      setLoading(true);
      setError(null);
      try {
        const [histRes, weatherRes] = await Promise.all([
          cachedFetch(
            targetHistoryKey,
            () =>
              historicalApi.getAirQualityHistory({
                latitude: location.latitude,
                longitude: location.longitude,
                start_date: startDate,
                end_date: endDate,
                pollutants: [pollutant],
                data_type: dataType,
                aggregation,
                ensure_fresh: true,
                page: targetPage,
                page_size: 200,
              }),
            { ttlMs: 5 * 60 * 1000, force }
          ),
          cachedFetch(
            weatherCacheKey,
            () =>
              historicalApi.getWeatherHistory({
                latitude: location.latitude,
                longitude: location.longitude,
                start_date: startDate,
                end_date: endDate,
                aggregation: aggregation === 'raw' ? 'hourly' : aggregation,
                ensure_fresh: true,
              }),
            { ttlMs: 5 * 60 * 1000, force }
          ),
        ]);
        if (!isCancelled?.()) {
          setHistory(histRes);
          setWeather(weatherRes);
        }
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !isCancelled?.()) {
          setError(err instanceof Error ? err.message : 'Unable to load historical analysis.');
        }
      } finally {
        if (!isCancelled?.()) setLoading(false);
      }
    },
    [location.latitude, location.longitude, startDate, endDate, pollutant, dataType, aggregation, page, weatherCacheKey]
  );

  useEffect(() => {
    let cancelled = false;
    void loadData(page, false, () => cancelled);
    return () => {
      cancelled = true;
    };
  }, [loadData, page]);

  const pollJobStatus = async (jobId: string) => {
    for (let i = 0; i < 16; i += 1) {
      const st = await historicalApi.getIngestionJob(jobId);
      setJob(st);
      if (!['queued', 'running'].includes(st.status)) break;
      await new Promise((r) => window.setTimeout(r, 900));
    }
  };

  const handleEnsureMissing = async () => {
    setIngesting(true);
    setError(null);
    try {
      const ensured = await historicalApi.ensureAvailability({
        latitude: location.latitude,
        longitude: location.longitude,
        location_name: location.name,
        city: location.city ?? undefined,
        state: location.state ?? undefined,
        start_date: startDate,
        end_date: endDate,
        pollutants: [pollutant],
        data_type: dataType,
        run_in_background: true,
      });
      if (ensured.triggered_job_ids[0]) {
        await pollJobStatus(ensured.triggered_job_ids[0]);
      }
      invalidateCache('air-quality-history');
      invalidateCache('weather-history');
      await loadData(1, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Backfill failed.');
    } finally {
      setIngesting(false);
    }
  };

  const handleFullIngestion = async () => {
    setIngesting(true);
    setError(null);
    try {
      const started = await historicalApi.startIngestion({
        latitude: location.latitude,
        longitude: location.longitude,
        location_name: location.name,
        city: location.city ?? undefined,
        state: location.state ?? undefined,
        start_date: startDate,
        end_date: endDate,
        pollutants: [...POLLUTANTS],
        sources: ['openaq', 'cpcb', 'openmeteo_aq', 'openmeteo_weather'],
        run_in_background: true,
      });
      setJob(started);
      if (started.job_id) {
        await pollJobStatus(started.job_id);
      }
      invalidateCache('air-quality-history');
      invalidateCache('weather-history');
      await loadData(1, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Historical ingestion failed.');
    } finally {
      setIngesting(false);
    }
  };

  const handleResume = async () => {
    if (!job?.job_id) return;
    setIngesting(true);
    try {
      const resumed = await historicalApi.resumeIngestionJob(job.job_id, false);
      setJob(resumed);
      invalidateCache('air-quality-history');
      invalidateCache('weather-history');
      await loadData(1, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Resume failed.');
    } finally {
      setIngesting(false);
    }
  };

  const points = history?.data ?? [];
  const peakPoint = useMemo(() => {
    if (!points.length) return null;
    return points.reduce((max, p) => (p.value > max.value ? p : max), points[0]);
  }, [points]);

  const avgValue = useMemo(() => {
    if (!points.length) return null;
    const sum = points.reduce((acc, p) => acc + p.value, 0);
    return Number((sum / points.length).toFixed(1));
  }, [points]);

  const weatherPoints = weather?.data ?? [];
  const latestWeather = weatherPoints[weatherPoints.length - 1];

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">
            Historical Air Quality &amp; Cache · /api/v1/air-quality/history
          </span>
          <h1>Historical Analysis — {location.name}</h1>
          <p>
            PostgreSQL-cached observations with gap-aware rendering. Missing intervals are never interpolated.
          </p>
        </div>

        <div className="header-actions">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void loadData(page, true)}
            disabled={ingesting || loading}
          >
            <RefreshCw size={14} className={loading ? 'spin' : ''} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void handleEnsureMissing()}
            disabled={ingesting || loading || availability?.cache_status === 'complete_hit'}
          >
            <RefreshCw size={14} className={ingesting ? 'spin' : ''} />
            <span>Ensure Missing Slices</span>
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void handleFullIngestion()}
            disabled={ingesting || loading}
          >
            <DownloadCloud size={14} />
            <span>Ingest All Sources</span>
          </button>
        </div>
      </div>

      {/* Filter Toolbar */}
      <div className="toolbar-card">
        <div className="toolbar-controls">
          <select
            value={pollutant}
            onChange={(e) => {
              setPage(1);
              setPollutant(e.target.value);
            }}
            aria-label="Pollutant"
          >
            {POLLUTANTS.map((p) => (
              <option key={p} value={p}>
                Pollutant: {p}
              </option>
            ))}
          </select>

          <select
            value={aggregation}
            onChange={(e) => {
              setPage(1);
              setAggregation(e.target.value as 'raw' | 'hourly' | 'daily');
            }}
            aria-label="Aggregation"
          >
            <option value="daily">Daily Averages</option>
            <option value="hourly">Hourly Averages</option>
            <option value="raw">Raw Observations</option>
          </select>

          <select
            value={dataType}
            onChange={(e) => {
              setPage(1);
              setDataType(e.target.value as 'ground_station' | 'gridded_modelled');
            }}
            aria-label="Data source type"
          >
            <option value="ground_station">Ground Stations</option>
            <option value="gridded_modelled">Gridded CAMS</option>
          </select>

          <div className="date-range-group">
            <input
              type="date"
              value={startDate}
              max={endDate}
              onChange={(e) => {
                setPage(1);
                setStartDate(e.target.value);
              }}
              aria-label="Start date"
            />
            <span>to</span>
            <input
              type="date"
              value={endDate}
              min={startDate}
              onChange={(e) => {
                setPage(1);
                setEndDate(e.target.value);
              }}
              aria-label="End date"
            />
          </div>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void loadData(page, true)} />}

      {history?.warnings && history.warnings.length > 0 && (
        <div className="notice-banner" role="status">
          <Database size={16} />
          <div>
            <strong>Provider Notes</strong>
            <p style={{ margin: '4px 0 0' }}>{history.warnings.join(' · ')}</p>
          </div>
        </div>
      )}

      {job && (
        <div className="notice-banner" role="status">
          <Database size={16} />
          <div style={{ flex: 1 }}>
            <strong>
              Ingestion Job <code>{job.job_id}</code> · {job.status}
            </strong>
            <p style={{ margin: '4px 0 0' }}>
              {job.total_records_upserted} records persisted ·{' '}
              {job.providers.map((p) => `${p.provider}: ${p.fetch_status} (${p.records_upserted})`).join(' · ')}
            </p>
          </div>
          {['partial', 'failed'].includes(job.status) && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void handleResume()}>
              <Play size={12} /> Resume
            </button>
          )}
        </div>
      )}

      {/* Availability & Coverage KPIs */}
      <div className="kpi-grid">
        <KpiCard
          label="PostgreSQL Cache Status"
          value={availability?.cache_status ?? '—'}
          subtitle={`Freshness: ${
            availability?.data_freshness ??
            (history?.is_stale_or_partial
              ? 'partial / stale'
              : availability?.cache_status === 'complete_hit'
                ? 'fresh'
                : 'missing')
          }`}
          badge={<DataCategoryTag kind="historical" />}
        />
        <KpiCard
          label="Observations Returned"
          value={history?.pagination?.total_records ?? points.length}
          subtitle={`Showing ${points.length} ${aggregation} point(s)`}
        />
        <KpiCard
          label={`${pollutant} Average`}
          value={avgValue ?? '—'}
          unit={points[0]?.unit ?? ''}
          subtitle="Across returned buckets"
        />
        <KpiCard
          label="Pollution Peak"
          value={peakPoint ? peakPoint.value : '—'}
          unit={peakPoint?.unit ?? ''}
          subtitle={peakPoint ? `At ${peakPoint.timestamp.slice(0, 16).replace('T', ' ')}` : 'No peak data'}
        />
      </div>

      {/* Main Gap-Aware Chart */}
      {loading ? (
        <LoadingSkeleton rows={2} height={130} />
      ) : points.length === 0 ? (
        <EmptyState
          title={`No cached ${pollutant} (${dataType.replace('_', ' ')}) records`}
          message={`No valid PostgreSQL rows exist for ${startDate} to ${endDate}. Click "Ensure Missing Slices" or "Ingest All Sources" to fetch available provider data on demand.`}
        />
      ) : (
        <HistoricalDailyChart
          pollutant={pollutant}
          dataTypeLabel={dataType.replace('_', ' ')}
          startDate={startDate}
          endDate={endDate}
          unit={points[0]?.unit ?? (pollutant === 'CO' ? 'mg/m³' : 'µg/m³')}
          points={points}
        />
      )}

      {/* Coverage & Missing Date Ranges */}
      <div className="two-col-grid">
        <div className="surface-card">
          <h3>Data Coverage &amp; Missing Ranges</h3>
          <dl className="detail-dl" style={{ marginTop: 12 }}>
            <div>
              <dt>Available Dates</dt>
              <dd className="mono-cell">
                {availability?.available_date_ranges?.length
                  ? availability.available_date_ranges.map((r) => `${r.start}..${r.end}`).join(', ')
                  : 'None'}
              </dd>
            </div>
            <div>
              <dt>Missing Dates</dt>
              <dd className="mono-cell">
                {availability?.missing_date_ranges?.length
                  ? availability.missing_date_ranges.map((r) => `${r.start}..${r.end}`).join(', ')
                  : 'None'}
              </dd>
            </div>
            <div>
              <dt>Available Pollutants</dt>
              <dd>{availability?.available_pollutants?.join(', ') || 'None'}</dd>
            </div>
            <div>
              <dt>Missing Pollutants</dt>
              <dd>{availability?.missing_pollutants?.join(', ') || 'None'}</dd>
            </div>
          </dl>
        </div>

        <div className="surface-card">
          <h3>Historical Weather Context</h3>
          <p className="card-sub">Source: {weather?.data_source ?? 'open_meteo_weather'}</p>
          {latestWeather ? (
            <div className="mini-pollutants-grid" style={{ marginTop: 12 }}>
              <div className="mini-pol-cell">
                <span>
                  <Thermometer size={12} /> Temp
                </span>
                <strong>{latestWeather.temperature_2m ?? '—'} °C</strong>
              </div>
              <div className="mini-pol-cell">
                <span>Humidity</span>
                <strong>{latestWeather.relative_humidity_2m ?? '—'} %</strong>
              </div>
              <div className="mini-pol-cell">
                <span>
                  <Wind size={12} /> Wind
                </span>
                <strong>
                  {latestWeather.wind_speed_10m ?? '—'} {latestWeather.wind_speed_unit}
                </strong>
              </div>
              <div className="mini-pol-cell">
                <span>
                  <CloudRain size={12} /> Precip
                </span>
                <strong>{latestWeather.precipitation ?? '—'} mm</strong>
              </div>
            </div>
          ) : (
            <p className="card-sub" style={{ marginTop: 12 }}>
              No cached weather rows for this date range.
            </p>
          )}
        </div>
      </div>

      {history?.pagination && history.pagination.total_pages > 1 && (
        <div className="pagination-row">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            Previous
          </button>
          <span className="mono-cell">
            Page {page} of {history.pagination.total_pages}
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={page >= history.pagination.total_pages}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
};
