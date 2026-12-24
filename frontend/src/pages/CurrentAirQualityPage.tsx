import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Wind } from 'lucide-react';
import { airQualityApi } from '../api/airQualityApi';
import { buildCacheKey, cachedFetch, getCachedValue } from '../api/queryCache';
import { KpiCard } from '../components/common/KpiCard';
import { DataCategoryTag, ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { PollutantBarChart } from '../components/charts/PollutantBarChart';
import { useLocationContext } from '../context/LocationContext';
import type { CurrentAirQualityResponse } from '../types/api';
import { formatTimestamp, getSeverityFromCategory, sourceLabel } from '../utils/severity';

export const CurrentAirQualityPage: React.FC = () => {
  const { location, selectedStationId, setSelectedStationId } = useLocationContext();
  const cacheKey = buildCacheKey('air-quality-current', {
    latitude: location.latitude,
    longitude: location.longitude,
    city: location.city ?? location.name,
    station_id: selectedStationId ?? undefined,
  });

  const [data, setData] = useState<CurrentAirQualityResponse | null>(
    () => getCachedValue<CurrentAirQualityResponse>(cacheKey) ?? null
  );
  const [loading, setLoading] = useState<boolean>(() => !getCachedValue(cacheKey));
  const [error, setError] = useState<string | null>(null);

  const loadCurrent = useCallback(
    async (force = false, isCancelled?: () => boolean) => {
      const cached = !force ? getCachedValue<CurrentAirQualityResponse>(cacheKey) : undefined;
      if (cached) {
        setData(cached);
        setLoading(false);
        setError(null);
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const res = await cachedFetch(
          cacheKey,
          () =>
            airQualityApi.getCurrent({
              latitude: location.latitude,
              longitude: location.longitude,
              city: location.city ?? location.name,
              station_id: selectedStationId ?? undefined,
            }),
          { ttlMs: 3 * 60 * 1000, force }
        );
        if (!isCancelled?.()) setData(res);
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !isCancelled?.()) {
          setError(err instanceof Error ? err.message : 'Failed to load current air quality.');
        }
      } finally {
        if (!isCancelled?.()) setLoading(false);
      }
    },
    [cacheKey, location.latitude, location.longitude, location.city, location.name, selectedStationId]
  );

  useEffect(() => {
    let cancelled = false;
    void loadCurrent(false, () => cancelled);
    return () => {
      cancelled = true;
    };
  }, [loadCurrent]);

  if (loading && !data) {
    return (
      <div className="page-stack">
        <LoadingSkeleton rows={4} height={90} />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="page-stack">
        <ErrorState message={error} onRetry={() => void loadCurrent()} />
      </div>
    );
  }

  const naqi = data?.naqi;
  const severity = getSeverityFromCategory(naqi?.category, naqi?.aqi);
  const isGround = data?.selected_source === 'ground_station';

  const pollutantBars = [
    { label: 'PM2.5', value: data?.pollutants?.pm25 ?? 0, unit: 'µg/m³', subLabel: 'Fine particulates' },
    { label: 'PM10', value: data?.pollutants?.pm10 ?? 0, unit: 'µg/m³', subLabel: 'Coarse dust' },
    { label: 'NO2', value: data?.pollutants?.nitrogen_dioxide ?? 0, unit: 'µg/m³', subLabel: 'Traffic exhaust' },
    { label: 'O3', value: data?.pollutants?.ozone ?? 0, unit: 'µg/m³', subLabel: 'Ground ozone' },
    { label: 'SO2', value: data?.pollutants?.sulphur_dioxide ?? 0, unit: 'µg/m³', subLabel: 'Industrial / diesel' },
  ].filter((b) => b.value > 0);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Current Air Quality · /api/v1/air-quality/current</span>
          <h1>{location.name}</h1>
          <p>
            {sourceLabel(data?.selected_source, data?.source)} · Observed:{' '}
            {formatTimestamp(data?.time)}
          </p>
        </div>
        <div className="header-actions">
          {selectedStationId && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setSelectedStationId(null)}
            >
              Reset Station Override
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void loadCurrent(true)}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'spin' : ''} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      <div className="kpi-grid">
        <KpiCard
          label="CPCB NAQI"
          value={data?.naqi_requirements_met === false ? 'Withheld' : naqi?.aqi ?? '—'}
          accentColor={severity.color}
          subtitle={
            data?.naqi_requirements_met === false
              ? 'Insufficient CPCB pollutants (<3 parameters)'
              : `${severity.label} · Dominant: ${naqi?.dominant_pollutant ?? '—'}`
          }
          badge={<DataCategoryTag kind={isGround ? 'ground' : 'gridded'} />}
          icon={<Wind size={16} />}
        />
        <KpiCard
          label="Data Quality Status"
          value={data?.data_quality_status ?? 'unknown'}
          subtitle={`Freshness: ${data?.data_freshness ?? 'unknown'}`}
        />
        <KpiCard
          label="Station Distance"
          value={data?.station_distance_km != null ? `${data.station_distance_km.toFixed(2)} km` : 'N/A'}
          subtitle={data?.station_info?.station_name ?? 'Gridded or fallback source'}
        />
        <KpiCard
          label="Station Operator"
          value={data?.station_info?.owner || data?.station_info?.upstream_provider || '—'}
          subtitle={data?.station_info?.provider ? `Provider: ${data.station_info.provider}` : 'Modelled grid'}
        />
      </div>

      <div className="two-col-grid">
        <div className="surface-card">
          <h3>Pollutant Concentrations &amp; Sub-Indices</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Pollutant</th>
                  <th>Concentration</th>
                  <th>NAQI Sub-Index</th>
                </tr>
              </thead>
              <tbody>
                {[
                  { key: 'PM2.5', val: data?.pollutants?.pm25, unit: 'µg/m³' },
                  { key: 'PM10', val: data?.pollutants?.pm10, unit: 'µg/m³' },
                  { key: 'NO2', val: data?.pollutants?.nitrogen_dioxide, unit: 'µg/m³' },
                  { key: 'O3', val: data?.pollutants?.ozone, unit: 'µg/m³' },
                  { key: 'SO2', val: data?.pollutants?.sulphur_dioxide, unit: 'µg/m³' },
                  { key: 'CO', val: data?.pollutants?.carbon_monoxide_mg, unit: 'mg/m³' },
                ].map((row) => (
                  <tr key={row.key}>
                    <td>
                      <strong>{row.key}</strong>
                    </td>
                    <td className="mono-cell">
                      {row.val !== null && row.val !== undefined ? `${row.val} ${row.unit}` : 'Unavailable'}
                    </td>
                    <td className="mono-cell">
                      {naqi?.pollutant_indices?.[row.key] ?? '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data?.additional_pollutants && Object.keys(data.additional_pollutants).length > 0 && (
            <div className="extra-sensors-block">
              <h4>Additional Station Sensors</h4>
              <div className="chip-wrap">
                {Object.entries(data.additional_pollutants).map(([k, v]) => (
                  <span key={k} className="info-chip">
                    {k}: <strong>{v.value}</strong> {v.unit}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {pollutantBars.length > 0 ? (
          <PollutantBarChart
            title="Measured Pollutant Comparison"
            subtitle="Directly returned by /api/v1/air-quality/current"
            items={pollutantBars}
          />
        ) : (
          <div className="surface-card">
            <h3>No Plottable Pollutant Concentrations</h3>
            <p className="card-sub">No positive pollutant concentrations were returned for this source.</p>
          </div>
        )}
      </div>
    </div>
  );
};
