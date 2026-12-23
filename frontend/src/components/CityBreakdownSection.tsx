import React, { useEffect, useState } from 'react';
import {
  Search,
  MapPin,
  Wind,
  AlertCircle,
  Clock,
  Fan,
  Layers,
  AlertTriangle,
  Radio,
} from 'lucide-react';
import {
  detectAirAnomalies,
  fetchMlModelStatusApi,
  fetchNearbyStationsApi,
  type AnomalyReport,
  type CityAirSnapshot,
  type MlModelStatusResult,
  type NearbyStationItem,
  type NearbyStationsResult,
} from '../lib/airQualityApi';
import { getAqiCategory, type PollutantKey } from '../lib/naqi';
import { useAnimatedNumber } from '../hooks/useAnimatedNumber';
import { IndoorRoomSimulator } from './IndoorRoomSimulator';
import { AirExplainerDemo } from './AirExplainerDemo';
import { AnomalyDetectionPanel } from './AnomalyDetectionPanel';
import { StationDiscoveryPanel } from './StationDiscoveryPanel';
import { HistoricalDataPanel } from './HistoricalDataPanel';
import { ErrorBoundary } from './ErrorBoundary';
import type { SensitivityProfile } from './ProfileModal';

interface CityBreakdownSectionProps {
  snapshot: CityAirSnapshot;
  loading: boolean;
  error: string | null;
  profile: SensitivityProfile;
  pinnedHourIdx: number | null;
  selectedStationId?: string | null;
  onPinHour: (idx: number | null) => void;
  searchInputRef: React.RefObject<HTMLInputElement>;
  onSearchCity: (cityName: string) => Promise<void>;
  onSelectPreset: (cityId: string) => void;
  onSelectStation?: (station: NearbyStationItem | null) => void;
}

const QUICK_CITIES = [
  { id: 'query:Ahmedabad', label: 'Ahmedabad' },
  { id: 'query:Maninagar, Ahmedabad', label: 'Maninagar' },
  { id: 'delhi', label: 'New Delhi' },
  { id: 'mumbai', label: 'Mumbai' },
  { id: 'bengaluru', label: 'Bengaluru' },
  { id: 'query:Pune', label: 'Pune' },
  { id: 'query:Hyderabad', label: 'Hyderabad' },
];

const POLLUTANT_META: Array<{
  key: PollutantKey;
  plainName: string;
  exampleSource: string;
  unit: string;
  limitNote: string;
}> = [
  {
    key: 'PM2.5',
    plainName: 'Fine Smoke & Exhaust Dust',
    exampleSource: '30× thinner than hair · reaches deep lungs',
    unit: 'µg/m³',
    limitNote: 'Safe ≤ 60',
  },
  {
    key: 'PM10',
    plainName: 'Coarse Road Dust',
    exampleSource: 'From traffic & construction · irritates throat',
    unit: 'µg/m³',
    limitNote: 'Safe ≤ 100',
  },
  {
    key: 'NO2',
    plainName: 'Vehicle Exhaust Gas',
    exampleSource: 'Spikes near busy intersections & highways',
    unit: 'µg/m³',
    limitNote: 'Safe ≤ 80',
  },
  {
    key: 'O3',
    plainName: 'Afternoon Sunlight Smog',
    exampleSource: 'Forms in midday heat · causes chest tightness',
    unit: 'µg/m³',
    limitNote: 'Safe ≤ 100',
  },
  {
    key: 'SO2',
    plainName: 'Industrial & Diesel Fumes',
    exampleSource: 'Power plants & heavy diesel vehicles',
    unit: 'µg/m³',
    limitNote: 'Safe ≤ 80',
  },
  {
    key: 'CO',
    plainName: 'Idling Engine Gas',
    exampleSource: 'Trapped in slow jams & basements',
    unit: 'mg/m³',
    limitNote: 'Safe ≤ 2.0',
  },
];

type WorkbenchTab = 'pollutants' | 'timeline' | 'indoor' | 'stations';

export const CityBreakdownSection: React.FC<CityBreakdownSectionProps> = ({
  snapshot,
  loading,
  error,
  profile,
  pinnedHourIdx,
  selectedStationId = null,
  onPinHour,
  searchInputRef,
  onSearchCity,
  onSelectPreset,
  onSelectStation,
}) => {
  const [query, setQuery] = useState('');
  const [activeTab, setActiveTab] = useState<WorkbenchTab>('pollutants');
  const [anomalyReport, setAnomalyReport] = useState<AnomalyReport | null>(null);
  const [anomalyLoading, setAnomalyLoading] = useState(false);
  const [spikeSimulated, setSpikeSimulated] = useState(false);
  const [stationsData, setStationsData] = useState<NearbyStationsResult | null>(null);
  const [stationsLoading, setStationsLoading] = useState(false);
  const [stationsError, setStationsError] = useState<string | null>(null);
  const [mlStatus, setMlStatus] = useState<MlModelStatusResult | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setStationsLoading(true);
    setStationsError(null);
    void fetchNearbyStationsApi(snapshot.latitude, snapshot.longitude, 25, 10, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) setStationsData(res);
      })
      .catch((err) => {
        if (!ctrl.signal.aborted && (err as Error)?.name !== 'AbortError') {
          setStationsError(err instanceof Error ? err.message : 'Unable to fetch nearby stations.');
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setStationsLoading(false);
      });

    void fetchMlModelStatusApi(
      { city: snapshot.city, latitude: snapshot.latitude, longitude: snapshot.longitude },
      ctrl.signal
    )
      .then((res) => {
        if (!ctrl.signal.aborted) setMlStatus(res);
      })
      .catch(() => {
        // Optional ML status badge
      });

    return () => ctrl.abort();
  }, [snapshot.latitude, snapshot.longitude, snapshot.city]);

  useEffect(() => {
    let active = true;
    setAnomalyLoading(true);
    const override = spikeSimulated
      ? { pm25: 265, pm10: 295, no2: 145, co_mg: 3.8 }
      : undefined;
    void detectAirAnomalies(snapshot, override)
      .then((report) => {
        if (active) setAnomalyReport(report);
      })
      .finally(() => {
        if (active) setAnomalyLoading(false);
      });
    return () => {
      active = false;
    };
  }, [snapshot, spikeSimulated]);

  const selectedHour =
    pinnedHourIdx !== null && snapshot.hourly[pinnedHourIdx]
      ? snapshot.hourly[pinnedHourIdx]
      : null;

  const displayAqi = Math.round(
    useAnimatedNumber(selectedHour ? selectedHour.aqi : snapshot.naqi.aqi, 420)
  );
  const categoryMeta = getAqiCategory(selectedHour ? selectedHour.aqi : snapshot.naqi.aqi);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    await onSearchCity(query.trim());
  };

  const handleChipClick = (itemId: string) => {
    if (itemId.startsWith('query:')) {
      const name = itemId.replace('query:', '');
      setQuery(name);
      void onSearchCity(name);
    } else {
      setQuery('');
      onSelectPreset(itemId);
    }
  };

  const maxHourlyPm25 = Math.max(...snapshot.hourly.map((h) => h.pm25), 40);
  const peakHour = snapshot.hourly.reduce(
    (max, h) => (h.pm25 > max.pm25 ? h : max),
    snapshot.hourly[0] ?? { label: '9:00 pm', pm25: 60 }
  );

  return (
    <section id="live-aqi" className="section-slate">
      <div className="container">
        <div className="section-header-grid">
          <div>
            <p className="eyebrow-line">UNDERSTAND YOUR CITY&apos;S AIR</p>
            <h2 className="section-title">
              See what&apos;s in the air,
              <br />
              <span className="text-blush">when to go out, &amp; how to clean a room.</span>
            </h2>
          </div>

          <div className="city-search-wrap">
            <form className="city-search-form" onSubmit={handleSubmit}>
              <Search size={16} className="search-icon" aria-hidden="true" />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search any Indian city (e.g. Pune, Jaipur, Kolkata)"
                aria-label="Search city for air quality"
              />
              <button type="submit" disabled={loading}>
                {loading ? 'Loading...' : 'Analyze'}
              </button>
            </form>

            <div className="city-chips" role="group" aria-label="Popular Indian cities">
              {QUICK_CITIES.map((c) => {
                const isActive =
                  c.id === snapshot.id ||
                  c.label.toLowerCase() === snapshot.city.toLowerCase();
                return (
                  <button
                    key={c.id}
                    type="button"
                    className={`city-chip ${isActive ? 'is-active' : ''}`}
                    onClick={() => handleChipClick(c.id)}
                  >
                    {c.label}
                  </button>
                );
              })}
            </div>

            {error && (
              <p className="search-error" role="alert">
                <AlertCircle size={14} />
                <span>{error}</span>
              </p>
            )}
          </div>
        </div>

        {/* Plain-English Mode Switcher */}
        <div className="workbench-tabs" role="tablist" aria-label="Analysis modes">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'pollutants'}
            className={`workbench-tab ${activeTab === 'pollutants' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('pollutants')}
          >
            <Layers size={15} />
            <span>1. What&apos;s in the air</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'timeline'}
            className={`workbench-tab ${activeTab === 'timeline' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('timeline')}
          >
            <Clock size={15} />
            <span>2. Best time to go out</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'indoor'}
            className={`workbench-tab ${activeTab === 'indoor' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('indoor')}
          >
            <Fan size={15} />
            <span>3. Should I open windows?</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'stations'}
            className={`workbench-tab ${activeTab === 'stations' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('stations')}
          >
            <Radio size={15} />
            <span>4. Stations &amp; History</span>
          </button>
        </div>

        <div className="location-provenance-bar">
          <span>
            <MapPin size={12} /> {snapshot.latitude.toFixed(4)}°N, {snapshot.longitude.toFixed(4)}°E
          </span>
          <span>
            Source:{' '}
            <strong>
              {snapshot.stationName
                ? `${snapshot.stationName}${snapshot.stationDistanceKm != null ? ` (${snapshot.stationDistanceKm} km)` : ''}`
                : snapshot.selectedSource === 'open_meteo_gridded'
                  ? 'Open-Meteo Gridded Estimate'
                  : snapshot.source === 'fallback'
                    ? 'Cached Baseline'
                    : 'Open-Meteo Live'}
            </strong>
          </span>
          <span className={`prov-freshness is-${snapshot.dataFreshness ?? 'fresh'}`}>
            {snapshot.dataFreshness === 'stale'
              ? 'Stale Reading'
              : snapshot.source === 'fallback'
                ? 'Offline Baseline'
                : 'Fresh Reading'}
          </span>
          {snapshot.naqiRequirementsMet === false && (
            <span className="prov-naqi-warn">Partial station sensors (CPCB NAQI withheld)</span>
          )}
        </div>

        {activeTab === 'pollutants' && (
          <>
            <div className="naqi-overview-grid">
              <div className="naqi-score-panel">
                <div className="naqi-location-row">
                  <MapPin size={15} />
                  <span>
                    {snapshot.city}
                    {snapshot.state ? `, ${snapshot.state}` : ''} ·{' '}
                    {selectedHour ? `Hour: ${selectedHour.label}` : 'Current reading'}
                  </span>
                </div>

                <div className="naqi-big-row">
                  <div className="naqi-number">{displayAqi}</div>
                  <div className="naqi-meta-stack">
                    <span
                      className="naqi-badge"
                      style={{
                        borderColor: categoryMeta.accentColor,
                        color: categoryMeta.accentColor,
                      }}
                    >
                      {categoryMeta.category}
                    </span>
                    <span className="naqi-dominant">
                      Main culprit: <strong>{snapshot.naqi.dominantPollutant}</strong>
                    </span>
                  </div>
                </div>

                <p className="naqi-advisory">
                  <strong>{profile.advisoryPrefix}</strong> {categoryMeta.healthMessage}
                </p>

                <div className="naqi-guidance-box">
                  <Wind size={15} />
                  <span>{categoryMeta.guidance}</span>
                </div>
              </div>

              <div className="pollutant-grid">
                {POLLUTANT_META.map((item) => {
                  const conc =
                    selectedHour && item.key === 'PM2.5'
                      ? selectedHour.pm25
                      : selectedHour && item.key === 'PM10'
                        ? selectedHour.pm10
                        : snapshot.pollutants[item.key];
                  const subIndex = snapshot.naqi.pollutantIndices[item.key];
                  const pct = subIndex !== undefined ? Math.min(100, (subIndex / 300) * 100) : 0;
                  const isDom = snapshot.naqi.dominantPollutant === item.key;

                  return (
                    <div
                      key={item.key}
                      className={`pollutant-card ${isDom ? 'is-dominant' : ''}`}
                    >
                      <div className="pollutant-card__top">
                        <span className="pollutant-name">{item.key}</span>
                        {isDom && <span className="dominant-tag">Main culprit</span>}
                      </div>
                      <div className="pollutant-plain-title">{item.plainName}</div>
                      <div className="pollutant-value">
                        {conc !== undefined ? conc : '—'}{' '}
                        <span className="pollutant-unit">{item.unit}</span>
                      </div>
                      <div className="pollutant-bar-track">
                        <div
                          className="pollutant-bar-fill"
                          style={{
                            width: `${pct}%`,
                            backgroundColor:
                              subIndex !== undefined
                                ? getAqiCategory(subIndex).accentColor
                                : 'rgba(255,255,255,0.2)',
                          }}
                        />
                      </div>
                      <p className="pollutant-example">{item.exampleSource}</p>
                      <div className="pollutant-card__foot">
                        <span>Score: {subIndex ?? 'N/A'}</span>
                        <span>{item.limitNote}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <AirExplainerDemo mode="pollutants" snapshot={snapshot} />

            <AnomalyDetectionPanel
              city={snapshot.city}
              report={anomalyReport}
              loading={anomalyLoading}
              spikeSimulated={spikeSimulated}
              onToggleSpike={() => setSpikeSimulated((prev) => !prev)}
              applicabilityStatus={mlStatus?.applicability_assessment?.applicability_status}
              applicabilityWarnings={mlStatus?.applicability_assessment?.warnings}
            />
          </>
        )}

        {activeTab === 'timeline' && (
          <>
            <div className="timeline-panel">
              <div className="timeline-panel__head">
                <div>
                  <h3 className="timeline-title">
                    Best vs. worst hours in {snapshot.city}
                  </h3>
                  <p className="timeline-sub">
                    Example: Stepping out around <strong>{snapshot.bestWindow.timeLabel}</strong>{' '}
                    exposes you to <strong>{snapshot.bestWindow.pm25} µg/m³</strong> PM2.5 instead
                    of <strong>{peakHour.pm25} µg/m³</strong> at {peakHour.label}. Click any bar to
                    test that hour below.
                  </p>
                </div>
                <div className="timeline-selected-pill">
                  <span>
                    {selectedHour
                      ? `Testing: ${selectedHour.label} · ${selectedHour.pm25} µg/m³`
                      : `Cleanest: ${snapshot.bestWindow.timeLabel} · ${snapshot.bestWindow.pm25} µg/m³`}
                  </span>
                  {pinnedHourIdx !== null && (
                    <button
                      type="button"
                      className="timeline-clear"
                      onClick={() => onPinHour(null)}
                    >
                      Use live
                    </button>
                  )}
                </div>
              </div>

              <div className="timeline-bars" role="group" aria-label="24-hour PM2.5 selector">
                {snapshot.hourly.slice(0, 24).map((hr, idx) => {
                  const heightPct = Math.max(12, Math.round((hr.pm25 / maxHourlyPm25) * 100));
                  const meta = getAqiCategory(hr.aqi);
                  const isSelected = pinnedHourIdx === idx;
                  const isBest = snapshot.bestWindow.index === idx;
                  const hrAnomaly = anomalyReport?.hourly_results[idx];
                  const isAnomalous = Boolean(hrAnomaly?.is_anomaly);
                  return (
                    <button
                      key={hr.time}
                      type="button"
                      className={`tbar-btn ${isSelected ? 'is-selected' : ''} ${isBest ? 'is-best' : ''} ${isAnomalous ? 'is-anomaly' : ''}`}
                      onClick={() => onPinHour(idx === pinnedHourIdx ? null : idx)}
                      title={`${hr.label}: PM2.5 ${hr.pm25} µg/m³ (NAQI ${hr.aqi})${isAnomalous ? ' · Isolation Forest Anomaly' : ''}`}
                    >
                      <span className="tbar-val">
                        {isAnomalous && <AlertTriangle size={9} className="tbar-anom-icon" />}
                        {hr.pm25}
                      </span>
                      <div className="tbar-track">
                        <div
                          className="tbar-fill"
                          style={{
                            height: `${heightPct}%`,
                            backgroundColor: isSelected
                              ? '#E6C2C4'
                              : isAnomalous
                                ? '#DF8B93'
                                : meta.accentColor,
                          }}
                        />
                      </div>
                      <span className="tbar-hour">{hr.time.slice(0, 2)}h</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <AirExplainerDemo mode="timing" snapshot={snapshot} />
          </>
        )}

        {activeTab === 'indoor' && (
          <IndoorRoomSimulator snapshot={snapshot} profile={profile} />
        )}

        {activeTab === 'stations' && (
          <ErrorBoundary>
            <StationDiscoveryPanel
              data={stationsData}
              loading={stationsLoading}
              error={stationsError}
              selectedStationId={selectedStationId}
              onSelectStation={(st) => onSelectStation?.(st)}
            />
            <HistoricalDataPanel
              city={snapshot.city}
              state={snapshot.state}
              latitude={snapshot.latitude}
              longitude={snapshot.longitude}
            />
          </ErrorBoundary>
        )}
      </div>
    </section>
  );
};
