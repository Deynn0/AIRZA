import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  CloudRain,
  Database,
  RefreshCw,
  Thermometer,
  Wind,
} from 'lucide-react';
import {
  ensureDataAvailabilityApi,
  fetchDataAvailabilityApi,
  fetchHistoricalAirQualityApi,
  fetchHistoricalWeatherApi,
  fetchIngestionJobStatusApi,
  type DataAvailabilityReport,
  type HistoricalSeriesPoint,
  type IngestionJobStatusResult,
  type WeatherHistoryPoint,
} from '../lib/airQualityApi';

interface HistoricalDataPanelProps {
  city: string;
  state?: string;
  latitude: number;
  longitude: number;
  selectedStationDbId?: number;
}

const POLLUTANT_OPTIONS = ['PM2.5', 'PM10', 'NO2', 'SO2', 'CO', 'O3'] as const;

function isoDaysAgo(days: number): string {
  const dt = new Date(Date.now() - days * 86400 * 1000);
  return dt.toISOString().slice(0, 10);
}

export const HistoricalDataPanel: React.FC<HistoricalDataPanelProps> = ({
  city,
  state,
  latitude,
  longitude,
}) => {
  const [pollutant, setPollutant] = useState<string>('PM2.5');
  const [aggregation, setAggregation] = useState<'hourly' | 'daily'>('daily');
  const [dataType, setDataType] = useState<'ground_station' | 'gridded_modelled'>('ground_station');
  const [startDate, setStartDate] = useState<string>(() => isoDaysAgo(6));
  const [endDate, setEndDate] = useState<string>(() => isoDaysAgo(0));

  const [availability, setAvailability] = useState<DataAvailabilityReport | null>(null);
  const [series, setSeries] = useState<HistoricalSeriesPoint[]>([]);
  const [weather, setWeather] = useState<WeatherHistoryPoint[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [syncing, setSyncing] = useState<boolean>(false);
  const [jobStatus, setJobStatus] = useState<IngestionJobStatusResult | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadCachedHistory = async () => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError(null);
    setWarnings([]);

    try {
      const [availRes, histRes, weatherRes] = await Promise.all([
        fetchDataAvailabilityApi(
          {
            latitude,
            longitude,
            start_date: startDate,
            end_date: endDate,
            pollutants: [pollutant],
            data_type: dataType,
          },
          ctrl.signal
        ),
        fetchHistoricalAirQualityApi(
          {
            latitude,
            longitude,
            start_date: startDate,
            end_date: endDate,
            pollutants: [pollutant],
            data_type: dataType,
            aggregation,
            ensure_fresh: false,
          },
          ctrl.signal
        ),
        fetchHistoricalWeatherApi(
          {
            latitude,
            longitude,
            start_date: startDate,
            end_date: endDate,
            aggregation,
            ensure_fresh: false,
          },
          ctrl.signal
        ),
      ]);

      if (!ctrl.signal.aborted) {
        setAvailability(availRes);
        setSeries(histRes.data ?? []);
        setWeather(weatherRes.data ?? []);
        setWarnings([...(histRes.warnings ?? []), ...(weatherRes.warnings ?? [])]);
      }
    } catch (err) {
      if ((err as Error)?.name !== 'AbortError') {
        setError(err instanceof Error ? err.message : 'Unable to load historical data.');
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void loadCachedHistory();
    return () => {
      abortRef.current?.abort();
    };
  }, [latitude, longitude, pollutant, aggregation, dataType, startDate, endDate]);

  const handleBackfillMissing = async () => {
    setSyncing(true);
    setError(null);
    try {
      const ensured = await ensureDataAvailabilityApi({
        latitude,
        longitude,
        location_name: city,
        state,
        start_date: startDate,
        end_date: endDate,
        pollutants: [pollutant],
        data_type: dataType,
        run_in_background: true,
      });
      setWarnings(ensured.provider_warnings ?? []);
      const jobId = ensured.triggered_job_ids[0];
      if (jobId) {
        for (let i = 0; i < 15; i += 1) {
          const st = await fetchIngestionJobStatusApi(jobId);
          setJobStatus(st);
          if (!['queued', 'running'].includes(st.status)) {
            break;
          }
          await new Promise((r) => window.setTimeout(r, 800));
        }
      }
      await loadCachedHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Backfill ingestion failed.');
    } finally {
      setSyncing(false);
    }
  };

  // Build gap-aware polyline segments: NEVER bridge missing timestamps/days
  const chartGeometry = useMemo(() => {
    const width = 760;
    const height = 210;
    const padX = 36;
    const padY = 22;

    if (series.length === 0) {
      return { segments: [] as string[], points: [], minVal: 0, maxVal: 0 };
    }

    const stepMs = aggregation === 'hourly' ? 3600 * 1000 : 86400 * 1000;
    const timestamps = series.map((pt) => Date.parse(pt.timestamp));
    const minTs = Math.min(...timestamps);
    const maxTs = Math.max(minTs + stepMs, Math.max(...timestamps));
    const values = series.map((pt) => pt.value);
    const minVal = 0;
    const maxVal = Math.max(10, ...values);

    const mapped = series.map((pt, idx) => {
      const ts = timestamps[idx];
      const x = padX + ((ts - minTs) / Math.max(maxTs - minTs, 1)) * (width - padX * 2);
      const y = height - padY - ((pt.value - minVal) / (maxVal - minVal)) * (height - padY * 2);
      return { x, y, ts, pt };
    });

    const segments: string[] = [];
    let currentSeg: typeof mapped = [];
    for (let i = 0; i < mapped.length; i += 1) {
      const item = mapped[i];
      if (currentSeg.length === 0) {
        currentSeg.push(item);
      } else {
        const prev = currentSeg[currentSeg.length - 1];
        // Split line whenever time gap exceeds 1.5x expected bucket interval!
        if (item.ts - prev.ts > stepMs * 1.5) {
          segments.push(
            currentSeg
              .map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
              .join(' ')
          );
          currentSeg = [item];
        } else {
          currentSeg.push(item);
        }
      }
    }
    if (currentSeg.length > 0) {
      segments.push(
        currentSeg
          .map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
          .join(' ')
      );
    }

    return { segments, points: mapped, minVal, maxVal };
  }, [series, aggregation]);

  const latestWeather = weather[weather.length - 1];

  const cacheBadgeLabel = loading
    ? 'Checking PostgreSQL cache...'
    : syncing
      ? 'Fetching missing slices...'
      : availability?.cache_status === 'complete_hit'
        ? 'Cached data available'
        : availability?.cache_status === 'partial_hit'
          ? 'Partial data available'
          : availability?.cache_status === 'stale'
            ? 'Stale cache'
            : 'No cached observations yet';

  return (
    <div className="history-panel" aria-label="Historical air quality and weather trends">
      <div className="history-panel__head">
        <div>
          <p className="eyebrow-line">
            HISTORICAL TRENDS &amp; DATA AVAILABILITY · {city.toUpperCase()}
          </p>
          <span className={`avail-badge status-${availability?.cache_status ?? 'miss'}`}>
            <Database size={12} />
            <span>{cacheBadgeLabel}</span>
          </span>
        </div>

        <button
          type="button"
          className="history-sync-btn"
          onClick={() => void handleBackfillMissing()}
          disabled={syncing || loading || availability?.cache_status === 'complete_hit'}
        >
          <RefreshCw size={13} className={syncing ? 'spin-icon' : ''} />
          <span>{syncing ? 'Ingesting...' : 'Fetch Missing History'}</span>
        </button>
      </div>

      {/* Controls row */}
      <div className="history-controls-row">
        <div className="history-pill-group" role="group" aria-label="Pollutant selector">
          {POLLUTANT_OPTIONS.map((p) => (
            <button
              key={p}
              type="button"
              className={`h-pill ${pollutant === p ? 'is-active' : ''}`}
              onClick={() => setPollutant(p)}
            >
              {p}
            </button>
          ))}
        </div>

        <div className="history-pill-group" role="group" aria-label="Aggregation">
          <button
            type="button"
            className={`h-pill ${aggregation === 'hourly' ? 'is-active' : ''}`}
            onClick={() => setAggregation('hourly')}
          >
            Hourly
          </button>
          <button
            type="button"
            className={`h-pill ${aggregation === 'daily' ? 'is-active' : ''}`}
            onClick={() => setAggregation('daily')}
          >
            Daily
          </button>
        </div>

        <div className="history-pill-group" role="group" aria-label="Source type">
          <button
            type="button"
            className={`h-pill ${dataType === 'ground_station' ? 'is-active' : ''}`}
            onClick={() => setDataType('ground_station')}
          >
            Ground Station
          </button>
          <button
            type="button"
            className={`h-pill ${dataType === 'gridded_modelled' ? 'is-active' : ''}`}
            onClick={() => setDataType('gridded_modelled')}
          >
            Gridded CAMS
          </button>
        </div>

        <div className="history-date-inputs">
          <input
            type="date"
            value={startDate}
            max={endDate}
            onChange={(e) => setStartDate(e.target.value)}
            aria-label="Start date"
          />
          <span>to</span>
          <input
            type="date"
            value={endDate}
            min={startDate}
            onChange={(e) => setEndDate(e.target.value)}
            aria-label="End date"
          />
        </div>
      </div>

      {jobStatus && (
        <div className="ingestion-job-strip" role="status">
          <span>
            Ingestion Job <code>{jobStatus.job_id}</code> · <strong>{jobStatus.status}</strong> (
            {jobStatus.total_records_upserted} records persisted)
          </span>
        </div>
      )}

      {(error || warnings.length > 0) && (
        <div className="history-warn-strip" role="status">
          <AlertCircle size={14} />
          <span>{error || warnings.join(' · ')}</span>
        </div>
      )}

      {/* Chart Area */}
      {loading ? (
        <div className="history-chart-skeleton" />
      ) : series.length === 0 ? (
        <div className="history-empty-state">
          <p>
            No valid <strong>{pollutant}</strong> ({dataType.replace('_', ' ')}) records stored in
            PostgreSQL for {startDate} to {endDate}.
          </p>
          <span>
            Click &ldquo;Fetch Missing History&rdquo; above to retrieve and cache available data without mixing sources or inventing missing readings.
          </span>
        </div>
      ) : (
        <div className="history-chart-wrap">
          <svg
            viewBox="0 0 760 210"
            className="history-svg"
            role="img"
            aria-label={`${pollutant} ${aggregation} trend`}
          >
            <line x1="36" y1="22" x2="724" y2="22" stroke="rgba(255,255,255,0.08)" />
            <line x1="36" y1="105" x2="724" y2="105" stroke="rgba(255,255,255,0.08)" strokeDasharray="4 4" />
            <line x1="36" y1="188" x2="724" y2="188" stroke="rgba(255,255,255,0.16)" />
            <text x="6" y="26" fill="rgba(255,255,255,0.5)" fontSize="10">
              {Math.round(chartGeometry.maxVal)}
            </text>
            <text x="6" y="190" fill="rgba(255,255,255,0.5)" fontSize="10">
              0
            </text>

            {chartGeometry.segments.map((d, idx) => (
              <path
                key={idx}
                d={d}
                fill="none"
                stroke="#e6c2c4"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ))}

            {chartGeometry.points.map((pt, idx) => (
              <circle
                key={idx}
                cx={pt.x}
                cy={pt.y}
                r={chartGeometry.points.length <= 40 ? 3.5 : 2}
                fill="#ffffff"
              >
                <title>{`${pt.pt.timestamp}: ${pt.pt.value} ${pt.pt.unit} (n=${pt.pt.sample_count})`}</title>
              </circle>
            ))}
          </svg>
          <p className="history-gap-note">
            Showing {series.length} {aggregation} bucket(s). Missing intervals stay explicitly disconnected—no interpolated or fabricated points.
          </p>
        </div>
      )}

      {/* Historical Weather Strip */}
      {latestWeather && (
        <div className="weather-strip">
          <div className="weather-chip">
            <Thermometer size={13} />
            <span>Temp: {latestWeather.temperature_2m ?? '—'} °C</span>
          </div>
          <div className="weather-chip">
            <span>Humidity: {latestWeather.relative_humidity_2m ?? '—'} %</span>
          </div>
          <div className="weather-chip">
            <Wind size={13} />
            <span>
              Wind: {latestWeather.wind_speed_10m ?? '—'} {latestWeather.wind_speed_unit}
            </span>
          </div>
          <div className="weather-chip">
            <CloudRain size={13} />
            <span>Precip: {latestWeather.precipitation ?? '—'} mm</span>
          </div>
        </div>
      )}
    </div>
  );
};
