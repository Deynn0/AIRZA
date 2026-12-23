import React from 'react';
import { Radio, AlertCircle, CheckCircle2, Clock } from 'lucide-react';
import type { NearbyStationItem, NearbyStationsResult } from '../lib/airQualityApi';

interface StationDiscoveryPanelProps {
  data: NearbyStationsResult | null;
  loading: boolean;
  error: string | null;
  selectedStationId: string | null;
  onSelectStation: (station: NearbyStationItem | null) => void;
}

export const StationDiscoveryPanel: React.FC<StationDiscoveryPanelProps> = ({
  data,
  loading,
  error,
  selectedStationId,
  onSelectStation,
}) => {
  if (loading) {
    return (
      <div className="station-panel" aria-busy="true">
        <div className="station-panel__head">
          <span className="eyebrow-line">NEARBY MONITORING STATIONS</span>
          <span className="station-skeleton-badge">Discovering OpenAQ &amp; CPCB monitors...</span>
        </div>
        <div className="station-cards-grid">
          {[1, 2, 3].map((idx) => (
            <div key={idx} className="station-card skeleton-card" />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="station-panel">
        <div className="station-empty" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      </div>
    );
  }

  const stations = data?.stations ?? [];
  const failedProviders = (data?.providers ?? []).filter((p) => p.status === 'error');

  return (
    <div className="station-panel" aria-label="Nearby monitoring stations">
      <div className="station-panel__head">
        <div>
          <p className="eyebrow-line">
            NEARBY GROUND MONITORING STATIONS ·{' '}
            {data ? `${data.usable_stations_count} LIVE OF ${data.total_stations}` : '0'}
          </p>
          <p className="station-panel__sub">
            Sorted by Haversine distance. Select a live station to inspect its readings cleanly without mixing gridded estimates.
          </p>
        </div>

        {selectedStationId && (
          <button
            type="button"
            className="station-clear-btn"
            onClick={() => onSelectStation(null)}
          >
            Auto-select best source
          </button>
        )}
      </div>

      {failedProviders.length > 0 && (
        <div className="station-provider-warn" role="status">
          <AlertCircle size={14} />
          <span>
            Partial provider availability:{' '}
            {failedProviders.map((p) => `${p.provider} (${p.message})`).join(' · ')}
          </span>
        </div>
      )}

      {stations.length === 0 ? (
        <div className="station-empty">
          <Radio size={16} />
          <span>
            No ground monitoring stations discovered within {data?.radius_km ?? 25} km. AIRZA falls back transparently to gridded estimates where available.
          </span>
        </div>
      ) : (
        <div className="station-cards-grid">
          {stations.map((st) => {
            const isSelected = selectedStationId === st.station_id;
            const statusClass =
              st.data_availability_status === 'live_reporting'
                ? 'is-live'
                : st.data_availability_status === 'stale_measurements'
                  ? 'is-stale'
                  : 'is-meta';

            const statusLabel =
              st.data_availability_status === 'live_reporting'
                ? 'Live'
                : st.data_availability_status === 'stale_measurements'
                  ? 'Stale'
                  : 'Metadata Only';

            const monitorKind =
              st.source_type === 'government_monitoring_station'
                ? 'Government Monitor'
                : st.is_mobile
                  ? 'Mobile Sensor'
                  : 'Community / Fixed';

            const StatusIcon = st.is_reporting_usable_data ? CheckCircle2 : Clock;

            return (
              <button
                key={st.station_id}
                type="button"
                className={`station-card ${isSelected ? 'is-selected' : ''}`}
                onClick={() => onSelectStation(isSelected ? null : st)}
              >
                <div className="station-card__top">
                  <span className="station-distance">{st.distance_km.toFixed(2)} km</span>
                  <span className={`station-status-badge ${statusClass}`}>
                    <StatusIcon size={11} />
                    <span>{statusLabel}</span>
                  </span>
                </div>

                <h4 className="station-card__name">{st.station_name}</h4>
                <p className="station-card__meta">
                  {monitorKind} · {st.upstream_provider || st.provider}
                </p>

                <div className="station-pollutant-pills">
                  {(st.reporting_pollutants.length > 0
                    ? st.reporting_pollutants
                    : st.available_pollutants
                  )
                    .slice(0, 6)
                    .map((p) => (
                      <span
                        key={p}
                        className={`st-pol-pill ${
                          st.reporting_pollutants.includes(p) ? 'is-reporting' : ''
                        }`}
                      >
                        {p}
                      </span>
                    ))}
                </div>

                <div className="station-card__foot">
                  <span>
                    {st.latest_measurement_at
                      ? st.latest_measurement_at.replace('T', ' ').slice(0, 16)
                      : 'No verified readings'}
                  </span>
                  <span>
                    {st.measurement_age_hours != null
                      ? `${st.measurement_age_hours.toFixed(1)}h ago`
                      : 'Unverified'}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
