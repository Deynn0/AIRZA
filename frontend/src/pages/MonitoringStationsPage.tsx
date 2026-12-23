import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Clock, List, Map as MapIcon, Radio, RefreshCw, Search } from 'lucide-react';
import { stationApi } from '../api/stationApi';
import { StationMap } from '../components/charts/StationMap';
import { EmptyState, ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';
import type { AppRoute } from '../App';
import type { MonitoringStation, NearbyStationsResponse } from '../types/api';
import { formatTimestamp } from '../utils/severity';

export const MonitoringStationsPage: React.FC<{ onNavigate: (route: AppRoute) => void }> = ({
  onNavigate,
}) => {
  const { location, defaultRadiusKm, selectedStationId, setSelectedStationId } =
    useLocationContext();

  const [radiusKm, setRadiusKm] = useState<number>(defaultRadiusKm);
  const [viewMode, setViewMode] = useState<'split' | 'map' | 'list'>('split');
  const [searchFilter, setSearchFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [providerFilter, setProviderFilter] = useState<string>('all');
  const [compareIds, setCompareIds] = useState<string[]>([]);

  const [data, setData] = useState<NearbyStationsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadStations = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await stationApi.getNearby(
          {
            latitude: location.latitude,
            longitude: location.longitude,
            radius_km: radiusKm,
            limit: 20,
            include_latest: true,
          },
          signal
        );
        if (!signal?.aborted) setData(res);
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to discover monitoring stations.');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [location.latitude, location.longitude, radiusKm]
  );

  useEffect(() => {
    const ctrl = new AbortController();
    void loadStations(ctrl.signal);
    return () => ctrl.abort();
  }, [loadStations]);

  const stations = data?.stations ?? [];
  const providers = useMemo(
    () => Array.from(new Set(stations.map((s) => s.provider))),
    [stations]
  );

  const filteredStations = useMemo(() => {
    const q = searchFilter.trim().toLowerCase();
    return stations.filter((s) => {
      if (statusFilter !== 'all' && s.data_availability_status !== statusFilter) return false;
      if (providerFilter !== 'all' && s.provider !== providerFilter) return false;
      if (q) {
        const hay = `${s.station_name} ${s.provider_station_id} ${s.owner ?? ''} ${s.city ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [stations, searchFilter, statusFilter, providerFilter]);

  const activeStation =
    stations.find((s) => s.station_id === selectedStationId) ?? filteredStations[0] ?? null;

  const comparedStations = stations.filter((s) => compareIds.includes(s.station_id));

  const toggleCompare = (stationId: string) => {
    setCompareIds((prev) =>
      prev.includes(stationId)
        ? prev.filter((id) => id !== stationId)
        : prev.length >= 3
          ? [...prev.slice(1), stationId]
          : [...prev, stationId]
    );
  };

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
        <ErrorState message={error} onRetry={() => void loadStations()} />
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">
            Monitoring Stations · /api/v1/location/nearby-stations
          </span>
          <h1>Ground Monitors Near {location.name}</h1>
          <p>{data?.data_quality_notice}</p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadStations()}
          disabled={loading}
        >
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Provider discovery status */}
      {data?.providers && data.providers.length > 0 && (
        <div className="provider-status-strip">
          {data.providers.map((p) => (
            <div key={p.provider} className={`provider-chip status-${p.status}`}>
              <strong>{p.provider}</strong>
              <span>
                {p.status} · {p.stations_within_radius} within {radiusKm} km
              </span>
            </div>
          ))}
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="toolbar-card">
        <div className="toolbar-search">
          <Search size={15} />
          <input
            type="text"
            value={searchFilter}
            onChange={(e) => setSearchFilter(e.target.value)}
            placeholder="Filter by station name, ID, or owner..."
          />
        </div>

        <div className="toolbar-controls">
          <select
            value={radiusKm}
            onChange={(e) => setRadiusKm(Number(e.target.value))}
            aria-label="Search radius"
          >
            <option value={10}>Radius: 10 km</option>
            <option value={25}>Radius: 25 km</option>
            <option value={50}>Radius: 50 km</option>
            <option value={100}>Radius: 100 km</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Station status"
          >
            <option value="all">All Statuses</option>
            <option value="live_reporting">Live Reporting</option>
            <option value="stale_measurements">Stale Measurements</option>
            <option value="metadata_only">Metadata Only</option>
          </select>

          <select
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            aria-label="Provider"
          >
            <option value="all">All Providers</option>
            {providers.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>

          <div className="segmented-tabs">
            <button
              type="button"
              className={viewMode === 'split' ? 'is-active' : ''}
              onClick={() => setViewMode('split')}
            >
              Split
            </button>
            <button
              type="button"
              className={viewMode === 'map' ? 'is-active' : ''}
              onClick={() => setViewMode('map')}
            >
              <MapIcon size={13} /> Map
            </button>
            <button
              type="button"
              className={viewMode === 'list' ? 'is-active' : ''}
              onClick={() => setViewMode('list')}
            >
              <List size={13} /> List
            </button>
          </div>
        </div>
      </div>

      {filteredStations.length === 0 ? (
        <EmptyState
          title="No stations match current filters"
          message={`Discovered ${stations.length} station(s) within ${radiusKm} km. Try expanding the search radius or resetting filters.`}
        />
      ) : (
        <div className={viewMode === 'split' ? 'two-col-grid' : 'page-stack'}>
          {(viewMode === 'split' || viewMode === 'map') && (
            <StationMap
              centerLat={location.latitude}
              centerLon={location.longitude}
              centerName={location.name}
              radiusKm={radiusKm}
              stations={filteredStations}
              selectedStationId={activeStation?.station_id ?? null}
              onSelectStation={(st) => setSelectedStationId(st.station_id)}
            />
          )}

          {(viewMode === 'split' || viewMode === 'list') && (
            <div className="station-list-stack">
              {filteredStations.map((st: MonitoringStation) => {
                const isSelected = activeStation?.station_id === st.station_id;
                const isCompared = compareIds.includes(st.station_id);
                return (
                  <div
                    key={st.station_id}
                    className={`station-list-card ${isSelected ? 'is-selected' : ''}`}
                  >
                    <div className="station-list-card__top">
                      <div>
                        <button
                          type="button"
                          className="station-title-btn"
                          onClick={() => setSelectedStationId(st.station_id)}
                        >
                          {st.station_name}
                        </button>
                        <p className="card-sub">
                          ID: <code>{st.provider_station_id}</code> · {st.provider}
                          {st.owner ? ` · ${st.owner}` : ''}
                        </p>
                      </div>

                      <div className="station-badges-col">
                        <span className="mono-badge">{st.distance_km.toFixed(2)} km</span>
                        <span
                          className={`status-pill ${
                            st.data_availability_status === 'live_reporting'
                              ? 'status-pill--live'
                              : st.data_availability_status === 'stale_measurements'
                                ? 'status-pill--warn'
                                : ''
                          }`}
                        >
                          {st.is_reporting_usable_data ? (
                            <CheckCircle2 size={11} />
                          ) : (
                            <Clock size={11} />
                          )}{' '}
                          {st.data_availability_status.replace(/_/g, ' ')}
                        </span>
                      </div>
                    </div>

                    <div className="station-meta-row">
                      <span>
                        Coords: {st.latitude.toFixed(4)}°N, {st.longitude.toFixed(4)}°E
                      </span>
                      <span>
                        Latest: {formatTimestamp(st.latest_measurement_at)}
                        {st.measurement_age_hours != null
                          ? ` (${st.measurement_age_hours.toFixed(1)}h ago)`
                          : ''}
                      </span>
                    </div>

                    <div className="chip-wrap">
                      {(st.reporting_pollutants.length
                        ? st.reporting_pollutants
                        : st.available_pollutants
                      ).map((p) => (
                        <span key={p} className="info-chip">
                          {p}
                        </span>
                      ))}
                    </div>

                    <div className="station-card-actions">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => {
                          setSelectedStationId(st.station_id);
                          onNavigate('/air-quality');
                        }}
                      >
                        <Radio size={12} /> Inspect in Current Air
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${isCompared ? 'btn-primary' : 'btn-secondary'}`}
                        onClick={() => toggleCompare(st.station_id)}
                      >
                        {isCompared ? 'Comparing' : 'Compare'}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Station Comparison Table */}
      {comparedStations.length >= 2 && (
        <div className="surface-card">
          <div className="card-header-row">
            <h3>Station Comparison ({comparedStations.length} selected)</h3>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setCompareIds([])}
            >
              Clear Comparison
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Station</th>
                  <th>Distance</th>
                  <th>Provider</th>
                  <th>Status</th>
                  <th>PM2.5</th>
                  <th>PM10</th>
                  <th>NO2</th>
                </tr>
              </thead>
              <tbody>
                {comparedStations.map((st) => (
                  <tr key={st.station_id}>
                    <td>
                      <strong>{st.station_name}</strong>
                    </td>
                    <td className="mono-cell">{st.distance_km.toFixed(2)} km</td>
                    <td>{st.provider}</td>
                    <td>{st.data_availability_status.replace(/_/g, ' ')}</td>
                    <td className="mono-cell">
                      {st.latest_measurements['PM2.5']?.value ?? '—'}
                    </td>
                    <td className="mono-cell">
                      {st.latest_measurements['PM10']?.value ?? '—'}
                    </td>
                    <td className="mono-cell">
                      {st.latest_measurements['NO2']?.value ?? '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
