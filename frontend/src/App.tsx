import { useEffect, useRef, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { Navbar } from './components/Navbar';
import { AtmosphereCanvas } from './components/AtmosphereCanvas';
import { AirWindowCard } from './components/AirWindowCard';
import { CityBreakdownSection } from './components/CityBreakdownSection';
import {
  ExposureImpactSection,
  type LoggedSession,
} from './components/ExposureImpactSection';
import { NaqiGuidanceSection } from './components/NaqiGuidanceSection';
import { LogDrawer } from './components/LogDrawer';
import { CitySearchModal } from './components/CitySearchModal';
import { ErrorBoundary } from './components/ErrorBoundary';
import {
  ProfileModal,
  SENSITIVITY_PROFILES,
  type SensitivityProfileId,
} from './components/ProfileModal';
import {
  PRESET_CITIES,
  fetchLiveAirQuality,
  geocodeCity,
  getFallbackSnapshot,
  type CityAirSnapshot,
  type NearbyStationItem,
} from './lib/airQualityApi';
import './App.css';

export function App() {
  const [activeCityId, setActiveCityId] = useState<string>('bengaluru');
  const [snapshot, setSnapshot] = useState<CityAirSnapshot>(() =>
    getFallbackSnapshot('bengaluru')
  );
  const [selectedStationId, setSelectedStationId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [pinnedHourIdx, setPinnedHourIdx] = useState<number | null>(null);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [searchModalOpen, setSearchModalOpen] = useState<boolean>(false);
  const [profileModalOpen, setProfileModalOpen] = useState<boolean>(false);
  const [profileId, setProfileId] = useState<SensitivityProfileId>('standard');
  const [logs, setLogs] = useState<LoggedSession[]>([]);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const searchInputRef = useRef<HTMLInputElement>(null);
  const locationAbortRef = useRef<AbortController | null>(null);

  const beginLocationRequest = () => {
    locationAbortRef.current?.abort();
    const ctrl = new AbortController();
    locationAbortRef.current = ctrl;
    return ctrl.signal;
  };

  const activeProfile =
    SENSITIVITY_PROFILES.find((p) => p.id === profileId) ?? SENSITIVITY_PROFILES[0];

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => {
      setToastMessage((curr) => (curr === msg ? null : curr));
    }, 2600);
  };

  const loadPresetCity = async (cityId: string) => {
    const signal = beginLocationRequest();
    const preset = PRESET_CITIES.find((c) => c.id === cityId) ?? PRESET_CITIES[2];
    setActiveCityId(preset.id);
    setSelectedStationId(null);
    setPinnedHourIdx(null);
    setError(null);
    setSnapshot(getFallbackSnapshot(preset.id));
    setLoading(true);
    try {
      const live = await fetchLiveAirQuality(preset, { signal });
      if (!signal.aborted) {
        setSnapshot(live);
      }
    } catch {
      // Keep fallback snapshot silently if offline
    } finally {
      if (!signal.aborted) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void loadPresetCity('bengaluru');
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.key === '/' &&
        document.activeElement?.tagName !== 'INPUT' &&
        document.activeElement?.tagName !== 'TEXTAREA'
      ) {
        e.preventDefault();
        setSearchModalOpen(true);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const handleSelectResolvedLocation = async (geo: {
    city: string;
    state: string;
    country: string;
    latitude: number;
    longitude: number;
  }) => {
    const signal = beginLocationRequest();
    setLoading(true);
    setError(null);
    setSelectedStationId(null);
    try {
      const customId = `custom:${geo.city.toLowerCase()}`;
      setActiveCityId(customId);
      setPinnedHourIdx(null);
      const live = await fetchLiveAirQuality(
        {
          id: customId,
          city: geo.city,
          state: geo.state,
          country: geo.country,
          latitude: geo.latitude,
          longitude: geo.longitude,
        },
        { signal }
      );
      if (!signal.aborted) {
        setSnapshot(live);
        showToast(`Loaded NAQI for ${live.city}`);
      }
    } catch (err) {
      if ((err as Error)?.name !== 'AbortError') {
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to fetch live air quality for that location.'
        );
      }
    } finally {
      if (!signal.aborted) {
        setLoading(false);
      }
    }
  };

  const handleSelectStation = async (station: NearbyStationItem | null) => {
    const signal = beginLocationRequest();
    const nextId = station ? station.station_id : null;
    setSelectedStationId(nextId);
    setLoading(true);
    try {
      const live = await fetchLiveAirQuality(
        {
          id: snapshot.id,
          city: snapshot.city,
          state: snapshot.state,
          country: snapshot.country,
          latitude: snapshot.latitude,
          longitude: snapshot.longitude,
        },
        { stationId: nextId ?? undefined, signal }
      );
      if (!signal.aborted) {
        setSnapshot(live);
        if (station) showToast(`Switched to ${station.station_name}`);
      }
    } catch (err) {
      if ((err as Error)?.name !== 'AbortError') {
        setError('Unable to load readings for selected monitoring station.');
      }
    } finally {
      if (!signal.aborted) {
        setLoading(false);
      }
    }
  };

  const handleSearchCity = async (cityName: string) => {
    setLoading(true);
    setError(null);
    try {
      const geo = await geocodeCity(cityName);
      await handleSelectResolvedLocation(geo);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to fetch live air quality for that location.'
      );
      setLoading(false);
    }
  };

  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: 'smooth' });
  };

  const currentPm25 = snapshot.pollutants['PM2.5'] ?? 40;
  const heroTone =
    snapshot.naqi.aqi > 200
      ? 'tone-severe'
      : snapshot.naqi.aqi > 100
        ? 'tone-moderate'
        : 'tone-clear';

  return (
    <div id="top" className={`site-root ${heroTone}`}>
      {/* Fixed unified atmospheric background shared across all sections */}
      <div className="site-backdrop" aria-hidden="true">
        <div className="site-backdrop__img" />
        <div className="site-backdrop__scrim" />
        <AtmosphereCanvas aqi={snapshot.naqi.aqi} pm25={currentPm25} />
      </div>

      <div className="site-content">
        <Navbar
          logCount={logs.length}
          activeCityLabel={snapshot.city}
          profileLabel={activeProfile.label}
          onOpenLog={() => setDrawerOpen(true)}
          onOpenSearch={() => setSearchModalOpen(true)}
          onOpenProfile={() => setProfileModalOpen(true)}
        />

        <main>
          <section className="hero" aria-label="AIRZA Air Quality Intelligence">
            <div className="hero__inner">
            <div className="hero__content">
              <p className="hero__eyebrow">
                <svg
                  className="hero__eyebrow-wave"
                  viewBox="0 0 24 10"
                  fill="none"
                  xmlns="http://www.w3.org/2000/svg"
                  aria-hidden="true"
                >
                  <path
                    d="M1 6C3.8 2 6.6 2 9.4 6C12.2 10 15 10 17.8 6C19.8 3.2 21.4 2.8 23 4.5"
                    stroke="currentColor"
                    strokeWidth="1.4"
                    strokeLinecap="round"
                  />
                </svg>
                <span>
                  {snapshot.city.toUpperCase()} · NAQI {snapshot.naqi.aqi} (
                  {snapshot.naqi.category.toUpperCase()})
                </span>
              </p>

              <h1 className="hero__title">
                Clear air today.
                <span className="hero__title-accent">Healthier every year.</span>
              </h1>

              <div className="hero__bottom-row">
                <p className="hero__desc">
                  Live Indian National AQI tracking, personal PM2.5 dose math, and
                  actionable clean-air windows for adults planning outdoor life across
                  Indian cities.
                </p>

                <div className="hero__ctas">
                  <button
                    type="button"
                    className="btn-primary-light"
                    onClick={() => setSearchModalOpen(true)}
                  >
                    <span>Analyze your city</span>
                    <ArrowRight size={15} strokeWidth={1.7} />
                  </button>
                  <a href="#live-aqi" className="link-underlined">
                    Interactive workbench
                  </a>
                </div>
              </div>
            </div>

            <div className="hero__card-wrap">
              <AirWindowCard
                snapshot={snapshot}
                activeCityId={activeCityId}
                loading={loading}
                pinnedHourIdx={pinnedHourIdx}
                onPinHour={setPinnedHourIdx}
                onSelectPresetCity={(id) => void loadPresetCity(id)}
                onOpenSearch={() => setSearchModalOpen(true)}
                onCalculateExposure={() => scrollToSection('exposure')}
                onExplorePollutants={() => scrollToSection('live-aqi')}
              />
            </div>
          </div>
        </section>

        <ErrorBoundary>
          <CityBreakdownSection
            snapshot={snapshot}
            loading={loading}
            error={error}
            profile={activeProfile}
            pinnedHourIdx={pinnedHourIdx}
            selectedStationId={selectedStationId}
            onPinHour={setPinnedHourIdx}
            searchInputRef={searchInputRef}
            onSearchCity={handleSearchCity}
            onSelectPreset={(id) => void loadPresetCity(id)}
            onSelectStation={(st) => void handleSelectStation(st)}
          />
        </ErrorBoundary>

        <ExposureImpactSection
          snapshot={snapshot}
          profile={activeProfile}
          pinnedHourIdx={pinnedHourIdx}
          onSaveSession={(entry) => {
            setLogs((prev) => [entry, ...prev]);
            showToast(`Saved ${entry.city} (${entry.durationMinutes} min) to exposure log`);
          }}
        />

        <NaqiGuidanceSection
          currentCategory={snapshot.naqi.category}
          currentCity={snapshot.city}
        />
      </main>

        <footer className="site-footer">
          <div className="container footer-inner">
            <div className="footer-brand">
              <strong>AIRZA</strong>
              <span>Indian NAQI · Personal Exposure &amp; Impact Engine</span>
            </div>
            <span>Press / anytime to switch cities · Live feed via Open-Meteo</span>
          </div>
        </footer>
      </div>

      <CitySearchModal
        open={searchModalOpen}
        loading={loading}
        error={error}
        currentCity={snapshot.city}
        onClose={() => setSearchModalOpen(false)}
        onSearchCity={handleSearchCity}
        onSelectLocation={handleSelectResolvedLocation}
        onSelectPreset={(id) => void loadPresetCity(id)}
      />

      <ProfileModal
        open={profileModalOpen}
        activeProfileId={profileId}
        onSelectProfile={(id) => {
          setProfileId(id);
          const chosen = SENSITIVITY_PROFILES.find((p) => p.id === id);
          if (chosen) showToast(`Profile switched to ${chosen.label}`);
        }}
        onClose={() => setProfileModalOpen(false)}
      />

      <LogDrawer
        open={drawerOpen}
        entries={logs}
        onClose={() => setDrawerOpen(false)}
        onRemoveEntry={(id) =>
          setLogs((prev) => prev.filter((item) => item.id !== id))
        }
        onClearAll={() => setLogs([])}
      />

      {toastMessage && (
        <div className="toast-banner" role="status" aria-live="polite">
          {toastMessage}
        </div>
      )}
    </div>
  );
}

export default App;
