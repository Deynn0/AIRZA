import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Cpu,
  Fan,
  Radio,
  Shield,
} from 'lucide-react';
import { anomalyApi } from '../api/anomalyApi';
import { dashboardApi } from '../api/dashboardApi';
import { locationApi } from '../api/locationApi';
import { EmptyState } from '../components/common/StateViews';
import { AtmosphericForecastSection } from '../components/space/AtmosphericForecastSection';
import { CinematicEarthJourney } from '../components/space/CinematicEarthJourney';
import { CinematicSection } from '../components/space/CinematicSection';
import { SpaceNavbar } from '../components/space/SpaceNavbar';
import { useAnimatedCount } from '../hooks/useAnimatedCount';
import { useLocationContext } from '../context/LocationContext';
import type { AppRoute } from '../App';
import type {
  DashboardAirQualityResponse,
  LocationCandidate,
  MlModelStatusResponse,
} from '../types/api';

export const LandingPage: React.FC<{ onNavigate: (route: AppRoute) => void }> = ({ onNavigate }) => {
  const {
    location,
    resolving,
    resolutionError,
    setLocationFromCandidate,
    resolveByQuery,
    resolveByGps,
  } = useLocationContext();

  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<LocationCandidate[]>([]);
  const [searchingSug, setSearchingSug] = useState(false);
  const [hasSelectedRegion, setHasSelectedRegion] = useState(false);

  const [dashboard, setDashboard] = useState<DashboardAirQualityResponse | null>(null);
  const [mlStatus, setMlStatus] = useState<MlModelStatusResponse | null>(null);
  const [loadingDash, setLoadingDash] = useState(true);
  const [dashError, setDashError] = useState<string | null>(null);

  // Debounced location suggestions
  useEffect(() => {
    if (query.trim().length < 2) {
      setSuggestions([]);
      return undefined;
    }
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      setSearchingSug(true);
      void locationApi
        .search(query.trim(), 5, 'IN', ctrl.signal)
        .then((res) => {
          if (!ctrl.signal.aborted) setSuggestions(res.results ?? []);
        })
        .catch(() => {
          if (!ctrl.signal.aborted) setSuggestions([]);
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setSearchingSug(false);
        });
    }, 300);
    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
    };
  }, [query]);

  // Fetch unified backend data for selected location
  useEffect(() => {
    const ctrl = new AbortController();
    setLoadingDash(true);
    setDashError(null);
    Promise.all([
      dashboardApi.getUnifiedDashboard(
        {
          latitude: location.latitude,
          longitude: location.longitude,
          trend_days: 7,
          station_limit: 6,
          forecast_hours: 24,
        },
        ctrl.signal
      ),
      anomalyApi
        .getModelStatus(
          {
            city: location.city ?? location.name,
            latitude: location.latitude,
            longitude: location.longitude,
          },
          ctrl.signal
        )
        .catch(() => null),
    ])
      .then(([dashRes, mlRes]) => {
        if (!ctrl.signal.aborted) {
          setDashboard(dashRes);
          setMlStatus(mlRes);
        }
      })
      .catch((err) => {
        if ((err as Error)?.name !== 'AbortError' && !ctrl.signal.aborted) {
          setDashError(err instanceof Error ? err.message : 'Unable to reach AIRZA backend.');
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingDash(false);
      });

    return () => ctrl.abort();
  }, [location.latitude, location.longitude, location.city, location.name]);

  const handleSearchSubmit = async (e: React.FormEvent): Promise<boolean> => {
    e.preventDefault();
    setSuggestions([]);
    const resolved = await resolveByQuery(query);
    if (resolved) {
      setHasSelectedRegion(true);
      setQuery('');
      return true;
    }
    return false;
  };

  const handleResolveGps = async () => {
    const resolved = await resolveByGps();
    if (resolved) {
      setHasSelectedRegion(true);
      setQuery('');
      setSuggestions([]);
    }
  };

  const handleEnterSecondPage = useCallback(() => {
    setQuery('');
    setSuggestions([]);
  }, []);

  const current = dashboard?.current_air_quality;
  const naqi = current?.naqi;
  const animatedAqi = useAnimatedCount(
    current?.naqi_requirements_met === false ? null : naqi?.aqi ?? null,
    550
  );
  const stations = dashboard?.nearby_stations_summary?.stations ?? [];
  const forecastHourly = dashboard?.forecast_summary?.hourly ?? [];

  return (
    <div className="space-site">
      <SpaceNavbar onNavigate={onNavigate} />

      {/* ================= HERO → GEOGRAPHICAL DISTRIBUTION (CINEMATIC PINNED JOURNEY) ================= */}
      <CinematicEarthJourney
        location={location}
        query={query}
        onQueryChange={setQuery}
        suggestions={suggestions}
        searchingSug={searchingSug}
        resolving={resolving}
        resolutionError={resolutionError}
        onSearchSubmit={handleSearchSubmit}
        onResolveGps={() => void handleResolveGps()}
        onSelectSuggestion={(item) => {
          setLocationFromCandidate(item, 'resolved');
          setQuery(item.name);
          setSuggestions([]);
          setHasSelectedRegion(true);
        }}
        dashboard={dashboard}
        loadingDash={loadingDash}
        dashError={dashError}
        animatedAqi={animatedAqi}
        stations={stations}
        hasSelectedRegion={hasSelectedRegion}
        onEnterSecondPage={handleEnterSecondPage}
        onNavigate={onNavigate}
      />

      {/* ================= 2. EXPLORE GROUND MONITORING STATIONS ================= */}
      <CinematicSection id="stations-preview" accent="cyan">
        <div className="space-section__head cinematic-stagger">
          <div>
            <span className="space-eyebrow">02 · EXPLORE GROUND MONITORING STATIONS</span>
            <h2>CPCB, GPCB &amp; OpenAQ Ground Sensors</h2>
          </div>
          <button
            type="button"
            className="btn-space-outline"
            onClick={() => onNavigate('/stations')}
          >
            <span>Inspect All Stations</span>
            <ArrowRight size={14} />
          </button>
        </div>

        {stations.length === 0 ? (
          <div className="cinematic-stagger">
            <EmptyState
              title="No nearby ground stations discovered"
              message={`No OpenAQ or CPCB ground monitors matched within 25 km of ${location.name}. AIRZA transparently uses Open-Meteo gridded estimates where needed.`}
            />
          </div>
        ) : (
          <div className="three-col-grid">
            {stations.slice(0, 3).map((st) => (
              <div key={st.station_id} className="surface-card space-hover-card cinematic-stagger">
                <div className="card-header-row">
                  <span className="mono-badge">{st.distance_km.toFixed(2)} km</span>
                  <span
                    className={`status-pill ${st.data_availability_status === 'live_reporting'
                      ? 'status-pill--live'
                      : 'status-pill--warn'
                      }`}
                  >
                    <Radio size={11} /> {st.data_availability_status.replace(/_/g, ' ')}
                  </span>
                </div>
                <h4 style={{ margin: '10px 0 4px' }}>{st.station_name}</h4>
                <p className="card-sub">
                  {st.provider} {st.owner ? `· ${st.owner}` : ''}
                </p>
                <div className="chip-wrap" style={{ marginTop: 10 }}>
                  {(st.reporting_pollutants.length
                    ? st.reporting_pollutants
                    : st.available_pollutants
                  )
                    .slice(0, 5)
                    .map((p) => (
                      <span key={p} className="info-chip">
                        {p}
                      </span>
                    ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </CinematicSection>

      {/* ================= 3. UNDERSTAND THE POLLUTION ================= */}
      <CinematicSection id="air-quality-preview" accent="blue">
        <div className="space-section__head cinematic-stagger">
          <div>
            <span className="space-eyebrow">03 · UNDERSTAND THE POLLUTION</span>
            <h2>Measured Pollutant Concentrations &amp; History</h2>
          </div>
          <button
            type="button"
            className="btn-space-outline"
            onClick={() => onNavigate('/history')}
          >
            <span>Historical Analysis</span>
            <ArrowRight size={14} />
          </button>
        </div>

        <div className="three-col-grid">
          {[
            {
              name: 'PM2.5',
              val: current?.pollutants?.pm25,
              unit: 'µg/m³',
              desc: 'Fine inhalable particles ≤ 2.5 µm from exhaust and combustion.',
            },
            {
              name: 'PM10',
              val: current?.pollutants?.pm10,
              unit: 'µg/m³',
              desc: 'Coarse road dust and construction particulates ≤ 10 µm.',
            },
            {
              name: 'NO2',
              val: current?.pollutants?.nitrogen_dioxide,
              unit: 'µg/m³',
              desc: 'Nitrogen dioxide from traffic corridors and diesel engines.',
            },
            {
              name: 'O3',
              val: current?.pollutants?.ozone,
              unit: 'µg/m³',
              desc: 'Ground-level ozone formed photochemically in afternoon sun.',
            },
            {
              name: 'SO2',
              val: current?.pollutants?.sulphur_dioxide,
              unit: 'µg/m³',
              desc: 'Sulphur dioxide from power generation and industrial fuels.',
            },
            {
              name: 'CO',
              val: current?.pollutants?.carbon_monoxide_mg,
              unit: 'mg/m³',
              desc: 'Carbon monoxide from incomplete combustion and idling traffic.',
            },
          ].map((pol) => (
            <div key={pol.name} className="surface-card space-hover-card cinematic-stagger">
              <div className="card-header-row">
                <strong>{pol.name}</strong>
                <span className="mono-badge">{pol.unit}</span>
              </div>
              <div className="space-pol-val">
                {pol.val != null ? pol.val.toFixed(1) : 'Unavailable'}
              </div>
              <p className="card-sub">{pol.desc}</p>
            </div>
          ))}
        </div>
      </CinematicSection>

      {/* ================= 4. PREDICT WHAT'S COMING ================= */}
      <CinematicSection id="forecast-preview" accent="cyan">
        <AtmosphericForecastSection
          locationName={location.name}
          hourly={forecastHourly}
          loading={loadingDash}
          error={dashError}
          source={dashboard?.forecast_summary?.source}
          onOpenFullForecast={() => onNavigate('/forecast')}
        />
      </CinematicSection>

      {/* ================= 5. DETECT UNUSUAL PATTERNS ================= */}
      <CinematicSection id="intelligence-preview" accent="blue">
        <div className="space-section__head cinematic-stagger">
          <div>
            <span className="space-eyebrow">05 · DETECT UNUSUAL PATTERNS</span>
            <h2>Isolation Forest ML &amp; Sensor Integrity</h2>
          </div>
          <button
            type="button"
            className="btn-space-outline"
            onClick={() => onNavigate('/anomalies')}
          >
            <span>Run Anomaly Scan</span>
            <ArrowRight size={14} />
          </button>
        </div>

        <div className="two-col-grid">
          <div className="surface-card space-hover-card cinematic-stagger">
            <div className="card-header-row">
              <h3>
                <Cpu size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                Registered ML Artifact
              </h3>
              <span className="status-pill status-pill--warn">
                {mlStatus?.anomaly_model?.model_status?.replace(/_/g, ' ') ?? 'unverified labels'}
              </span>
            </div>
            <p className="card-sub" style={{ marginTop: 10 }}>
              Model: <code>{mlStatus?.anomaly_model?.version ?? 'anomaly_iforest.joblib'}</code> ·
              Training domain:{' '}
              <strong>{mlStatus?.anomaly_model?.training_geography ?? 'Ahmedabad, Gujarat'}</strong>
            </p>
            <p className="card-sub" style={{ marginTop: 8 }}>
              {mlStatus?.applicability_assessment?.warnings?.[0] ||
                'Physical sensor consistency checks run independently of Isolation Forest scores.'}
            </p>
          </div>

          <div className="surface-card space-hover-card cinematic-stagger">
            <h3>
              <AlertTriangle size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
              Human-in-the-Loop Verification
            </h3>
            <p className="card-sub" style={{ marginTop: 10 }}>
              Flagged pollution spikes and potential sensor malfunctions are stored in PostgreSQL
              as <code>pending</code> until verified with independent evidence.
            </p>
            <button
              type="button"
              className="btn-space-primary"
              style={{ marginTop: 14 }}
              onClick={() => onNavigate('/anomalies')}
            >
              Open Anomaly Intelligence
            </button>
          </div>
        </div>
      </CinematicSection>

      {/* ================= 6. YOUR PERSONAL EXPOSURE & INDOOR ================= */}
      <CinematicSection id="exposure-preview" accent="emerald">
        <div className="space-section__head cinematic-stagger">
          <div>
            <span className="space-eyebrow">06 · YOUR PERSONAL EXPOSURE &amp; INDOOR AIR</span>
            <h2>Indoor Mass-Balance Physics &amp; Exposure Status</h2>
          </div>
        </div>

        <div className="two-col-grid">
          <div className="surface-card space-hover-card cinematic-stagger">
            <div className="card-header-row">
              <h3>
                <Fan size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                Indoor Air &amp; Purifier Simulator
              </h3>
              <span className="status-pill status-pill--live">Backend Active</span>
            </div>
            <p className="card-sub" style={{ marginTop: 10 }}>
              Model room volume, ventilation ACH, indoor cooking/smoking sources, and required HEPA
              CADR via <code>/api/v1/indoor/simulate</code> &amp; <code>/api/v1/purifier/recommend</code>.
            </p>
            <button
              type="button"
              className="btn-space-primary"
              style={{ marginTop: 14 }}
              onClick={() => onNavigate('/indoor')}
            >
              Launch Indoor Simulator
            </button>
          </div>

          <div className="surface-card space-hover-card cinematic-stagger">
            <div className="card-header-row">
              <h3>
                <Shield size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                Personal Exposure Endpoint
              </h3>
              <span className="status-pill">Backend Placeholder</span>
            </div>
            <p className="card-sub" style={{ marginTop: 10 }}>
              <code>backend/app/api/v1/endpoints/exposure.py</code> is currently a 0-byte
              placeholder. AIRZA does not fabricate exposure API data until the route is mounted.
            </p>
            <button
              type="button"
              className="btn-space-outline"
              style={{ marginTop: 14 }}
              onClick={() => onNavigate('/exposure')}
            >
              View Endpoint Status
            </button>
          </div>
        </div>
      </CinematicSection>

      {/* ================= 7. MAKE BETTER AIR DECISIONS ================= */}
      <CinematicSection id="about" accent="cyan" isLast className="space-cta-section">
        <div className="space-cta-box cinematic-stagger">
          <span className="space-eyebrow">07 · MAKE BETTER AIR DECISIONS</span>
          <h2>Atmospheric Intelligence for Every Indian City &amp; Locality.</h2>
          <p>
            Ground-station transparency, PostgreSQL smart caching, forecast separation, and
            honest ML diagnostics in one platform.
          </p>
          <div className="space-hero__ctas" style={{ justifyContent: 'center' }}>
            <button
              type="button"
              className="btn-space-primary btn-space-lg"
              onClick={() => onNavigate('/dashboard')}
            >
              <span>Open AIRZA Dashboard</span>
              <ArrowRight size={16} />
            </button>
            <button
              type="button"
              className="btn-space-outline btn-space-lg"
              onClick={() => onNavigate('/stations')}
            >
              <Activity size={15} />
              <span>Explore Monitoring Stations</span>
            </button>
          </div>
        </div>
      </CinematicSection>
    </div>
  );
};
