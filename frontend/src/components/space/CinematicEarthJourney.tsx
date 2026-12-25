import React, { useEffect, useMemo, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import {
  ArrowRight,
  ChevronDown,
  Loader2,
  MapPin,
  Radio,
} from 'lucide-react';
import { DataCategoryTag, ErrorState, LoadingSkeleton } from '../common/StateViews';
import { AirshedRadar } from './AirshedRadar';
import type { AppRoute } from '../../App';
import type {
  DashboardAirQualityResponse,
  LocationCandidate,
  MonitoringStation,
} from '../../types/api';
import { formatTimestamp, getSeverityFromCategory, sourceLabel } from '../../utils/severity';

gsap.registerPlugin(ScrollTrigger);

interface CinematicEarthJourneyProps {
  location: {
    name: string;
    latitude: number;
    longitude: number;
  };
  query: string;
  onQueryChange: (val: string) => void;
  suggestions: LocationCandidate[];
  searchingSug: boolean;
  resolving: boolean;
  resolutionError: string | null;
  onSearchSubmit: (e: React.FormEvent) => Promise<boolean> | boolean | void;
  onResolveGps: () => void;
  onSelectSuggestion: (candidate: LocationCandidate) => void;
  dashboard: DashboardAirQualityResponse | null;
  loadingDash: boolean;
  dashError: string | null;
  animatedAqi: number | null;
  stations: MonitoringStation[];
  hasSelectedRegion: boolean;
  onEnterSecondPage: () => void;
  onNavigate: (route: AppRoute) => void;
}

export const CinematicEarthJourney: React.FC<CinematicEarthJourneyProps> = ({
  location,
  query,
  onQueryChange,
  suggestions,
  searchingSug,
  resolving,
  resolutionError,
  onSearchSubmit,
  onResolveGps,
  onSelectSuggestion,
  dashboard,
  loadingDash,
  dashError,
  animatedAqi,
  stations,
  hasSelectedRegion,
  onEnterSecondPage,
  onNavigate,
}) => {
  const triggerRef = useRef<HTMLElement | null>(null);
  const heroLayerRef = useRef<HTMLDivElement | null>(null);
  const heroCopyRef = useRef<HTMLDivElement | null>(null);
  const heroCueRef = useRef<HTMLDivElement | null>(null);
  const earthWrapperRef = useRef<HTMLDivElement | null>(null);
  const earthStageRef = useRef<HTMLDivElement | null>(null);
  const earthGlobeRef = useRef<HTMLDivElement | null>(null);
  const earthDarkenRef = useRef<HTMLDivElement | null>(null);
  const earthHaloRef = useRef<HTMLDivElement | null>(null);
  const earthOrbitsRef = useRef<HTMLDivElement | null>(null);
  const satCaptionRef = useRef<HTMLDivElement | null>(null);
  const blackVeilRef = useRef<HTMLDivElement | null>(null);
  const geoLayerRef = useRef<HTMLDivElement | null>(null);
  const geoHeadingRef = useRef<HTMLDivElement | null>(null);
  const geoMapRef = useRef<HTMLDivElement | null>(null);
  const geoInfoRef = useRef<HTMLDivElement | null>(null);
  const phaseLabelRef = useRef<HTMLSpanElement | null>(null);
  const phaseBarRef = useRef<HTMLDivElement | null>(null);
  const scrollTriggerRef = useRef<ScrollTrigger | null>(null);
  const onEnterSecondPageRef = useRef(onEnterSecondPage);
  const enteredSecondPageRef = useRef(false);

  useEffect(() => {
    onEnterSecondPageRef.current = onEnterSecondPage;
  }, [onEnterSecondPage]);

  const scrollToIndiaAirshed = () => {
    const st = scrollTriggerRef.current;
    if (st && typeof st.end === 'number') {
      window.scrollTo({
        top: st.end,
        behavior: 'smooth',
      });
      return;
    }
    geoLayerRef.current?.scrollIntoView({
      behavior: 'smooth',
      block: 'start',
    });
  };

  const handleFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();

    if (trimmed.length === 1) {
      await onSearchSubmit(e);
      return;
    }

    if (
      trimmed.length >= 2 &&
      trimmed.toLowerCase() !== location.name.toLowerCase()
    ) {
      const resolved = await onSearchSubmit(e);
      if (resolved === false) {
        return;
      }
    }

    onQueryChange('');
    scrollToIndiaAirshed();
  };

  const isSecondPageLoading = resolving || loadingDash;

  const current = dashboard?.current_air_quality;
  const naqi = current?.naqi;
  const severity = getSeverityFromCategory(naqi?.category, naqi?.aqi);
  const isGround = current?.selected_source === 'ground_station';
  const liveCount = stations.filter((s) => s.data_availability_status === 'live_reporting').length;

  // Nearest station selected by default and synced bidirectionally between radar & monitor list
  const nearestStationId = useMemo(() => {
    if (stations.length === 0) return null;
    const sorted = [...stations].sort((a, b) => a.distance_km - b.distance_km);
    return sorted[0].station_id;
  }, [stations]);

  const [selectedStationId, setSelectedStationId] = useState<string | null>(nearestStationId);

  useEffect(() => {
    setSelectedStationId((prev) => {
      if (prev && stations.some((s) => s.station_id === prev)) return prev;
      return nearestStationId;
    });
  }, [nearestStationId, stations]);

  useEffect(() => {
    const triggerEl = triggerRef.current;
    const earthWrapper = earthWrapperRef.current;
    const earthStage = earthStageRef.current;
    const earthGlobe = earthGlobeRef.current;
    const geoLayer = geoLayerRef.current;
    const heroLayer = heroLayerRef.current;
    if (!triggerEl || !earthWrapper || !earthStage || !earthGlobe || !geoLayer || !heroLayer) {
      return undefined;
    }

    const mm = gsap.matchMedia();

    mm.add('(prefers-reduced-motion: reduce)', () => {
      triggerEl.classList.add('is-reduced-motion');
    });

    mm.add('(prefers-reduced-motion: no-preference)', () => {
      triggerEl.classList.remove('is-reduced-motion');

      const getEarthCenterDelta = () => {
        const prevTransform = earthWrapper.style.transform;
        earthWrapper.style.transform = 'none';
        const naturalRect = earthWrapper.getBoundingClientRect();
        earthWrapper.style.transform = prevTransform;
        if (!Number.isFinite(naturalRect.width) || naturalRect.width === 0) {
          return { x: 0, y: 0 };
        }
        return {
          x: window.innerWidth / 2 - (naturalRect.left + naturalRect.width / 2),
          y: window.innerHeight / 2 - (naturalRect.top + naturalRect.height / 2),
        };
      };

      const isCompact = window.innerWidth < 980;

      gsap.set(geoLayer, {
        opacity: 0,
        scale: 0.94,
        y: 20,
        pointerEvents: 'none',
      });
      gsap.set(geoHeadingRef.current, { opacity: 0, y: 20 });
      gsap.set(geoMapRef.current, { opacity: 0, scale: 0.95, y: 14 });
      gsap.set(geoInfoRef.current, { opacity: 0, y: 18 });
      gsap.set(blackVeilRef.current, { opacity: 0 });
      gsap.set(earthDarkenRef.current, { opacity: 0 });
      gsap.set(heroLayer, { pointerEvents: 'auto' });

      const ctx = gsap.context(() => {
        const tl = gsap.timeline({
          scrollTrigger: {
            trigger: triggerEl,
            start: 'top top',
            // One mouse scroll completes the entire Earth → India transition
            end: isCompact ? '+=88%' : '+=100%',
            scrub: 0.45,
            pin: true,
            anticipatePin: 1,
            invalidateOnRefresh: true,
            snap: {
              snapTo: [0, 1],
              duration: { min: 0.32, max: 0.65 },
              delay: 0.04,
              ease: 'power2.inOut',
            },
            onUpdate: (self) => {
              const p = self.progress;
              if (p > 0.015) {
                earthStage.classList.add('is-scroll-locked');
              } else {
                earthStage.classList.remove('is-scroll-locked');
              }

              if (p >= 0.54) {
                heroLayer.style.pointerEvents = 'none';
                geoLayer.style.pointerEvents = 'auto';
                if (!enteredSecondPageRef.current) {
                  enteredSecondPageRef.current = true;
                  onEnterSecondPageRef.current();
                }
              } else {
                heroLayer.style.pointerEvents = 'auto';
                geoLayer.style.pointerEvents = 'none';
                if (enteredSecondPageRef.current && p <= 0.15) {
                  enteredSecondPageRef.current = false;
                }
              }

              if (phaseBarRef.current) {
                phaseBarRef.current.style.transform = `scaleX(${p.toFixed(4)})`;
              }
              if (phaseLabelRef.current) {
                if (p < 0.3) {
                  phaseLabelRef.current.textContent = '01 · ORBIT';
                } else if (p < 0.64) {
                  phaseLabelRef.current.textContent = '02 · DESCENT';
                } else {
                  phaseLabelRef.current.textContent = '03 · INDIA AIRSHED';
                }
              }
            },
          },
        });

        // STEP 1: Move Earth smoothly to center & enlarge; fade hero copy & caption
        tl.to(
          heroCueRef.current,
          { opacity: 0, y: 10, duration: 0.12, ease: 'power1.out' },
          0
        )
          .to(
            heroCopyRef.current,
            {
              opacity: 0,
              x: isCompact ? 0 : -40,
              y: isCompact ? -26 : -12,
              filter: 'blur(3px)',
              duration: 0.3,
              ease: 'power2.inOut',
            },
            0
          )
          .to(
            satCaptionRef.current,
            { opacity: 0, y: 14, duration: 0.22, ease: 'power2.inOut' },
            0.02
          )
          .to(
            earthWrapper,
            {
              x: () => getEarthCenterDelta().x,
              y: () => getEarthCenterDelta().y,
              scale: isCompact ? 1.28 : 1.56,
              duration: 0.42,
              ease: 'power2.inOut',
            },
            0
          )
          .to(
            earthGlobe,
            { rotation: 10, duration: 0.58, ease: 'none' },
            0
          )
          .to(
            earthOrbitsRef.current,
            { opacity: 0, scale: 1.24, duration: 0.32, ease: 'power2.inOut' },
            0.06
          );

        // STEP 2: Darken Earth, dim glow, fade into deep pure black
        tl.to(
          blackVeilRef.current,
          { opacity: 1, duration: 0.38, ease: 'power1.inOut' },
          0.2
        )
          .to(
            earthDarkenRef.current,
            { opacity: 0.94, duration: 0.34, ease: 'power2.inOut' },
            0.26
          )
          .to(
            earthHaloRef.current,
            { opacity: 0, scale: 1.28, duration: 0.3, ease: 'power2.inOut' },
            0.26
          )
          .to(
            earthWrapper,
            {
              scale: isCompact ? 1.52 : 1.92,
              opacity: 0,
              duration: 0.36,
              ease: 'power2.in',
            },
            0.34
          );

        // STEP 3: Reveal Geographical Distribution behind the fading Earth
        tl.to(
          geoLayer,
          { opacity: 1, scale: 1, y: 0, duration: 0.38, ease: 'power2.out' },
          0.44
        )
          .to(
            geoHeadingRef.current,
            { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out' },
            0.5
          )
          .to(
            geoMapRef.current,
            { opacity: 1, scale: 1, y: 0, duration: 0.32, ease: 'power2.out' },
            0.54
          )
          .to(
            geoInfoRef.current,
            { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out' },
            0.6
          );

        // STEP 4: Hold cleanly at 100% before releasing pin
        tl.to({}, { duration: 0.1 }, 0.9);
        scrollTriggerRef.current = tl.scrollTrigger ?? null;
      }, triggerEl);

      return () => {
        scrollTriggerRef.current = null;
        ctx.revert();
      };
    });

    return () => mm.revert();
  }, []);

  return (
    <section
      id="hero"
      ref={triggerRef}
      className="cinematic-journey"
      aria-label="Earth observation to India monitoring station transition"
    >
      {/* Deep black transition veil */}
      <div ref={blackVeilRef} className="cinematic-black-veil" aria-hidden="true" />

      {/* Minimal scroll phase telemetry rail */}
      <div className="cinematic-phase-hud" aria-hidden="true">
        <span ref={phaseLabelRef} className="cinematic-phase-hud__label">
          01 · ORBIT
        </span>
        <div className="cinematic-phase-hud__track">
          <div ref={phaseBarRef} className="cinematic-phase-hud__fill" />
        </div>
      </div>

      {/* ================= LAYER 2 (BEHIND EARTH): GEOGRAPHICAL DISTRIBUTION ================= */}
      <div id="explore" ref={geoLayerRef} className="cinematic-geo-layer">
        <div className="space-container cinematic-geo-inner">
          <div ref={geoHeadingRef} className="cinematic-geo-head">
            <div>
              <span className="space-eyebrow">
                01 · GEOGRAPHICAL STATION DISTRIBUTION · INDIA AIRSHED
              </span>
              <h2>Explore Air Quality Across India</h2>
              <p className="cinematic-geo-sub">
                Real-time telemetry anchored to CPCB, GPCB, and OpenAQ ground monitoring stations
                for <strong>{location.name}</strong>.
              </p>
            </div>
            <button
              type="button"
              className="btn-space-outline"
              onClick={() => onNavigate('/explore')}
            >
              <span>Open Location Explorer</span>
              <ArrowRight size={14} />
            </button>
          </div>

          {isSecondPageLoading ? (
            <div className="cinematic-geo-loading-page" role="status" aria-live="polite">
              <div className="cinematic-geo-loading-page__spinner" aria-hidden="true">
                <Loader2 size={32} className="cinematic-spin" />
              </div>
              <h3>Loading India Airshed Telemetry</h3>
              <p>
                {resolving
                  ? 'Resolving location coordinates across India...'
                  : `Fetching live ground monitors and NAQI data for ${location.name}...`}
              </p>
              <div className="cinematic-geo-loading-page__skeletons" aria-hidden="true">
                <LoadingSkeleton rows={2} height={120} />
              </div>
            </div>
          ) : dashError && !dashboard ? (
            <ErrorState message={dashError} />
          ) : (
            <div className="cinematic-geo-grid">
              <div ref={geoMapRef} className="cinematic-geo-map-wrap">
                <AirshedRadar
                  centerLat={location.latitude}
                  centerLon={location.longitude}
                  centerName={location.name}
                  stations={stations}
                  selectedStationId={selectedStationId}
                  onSelectStation={setSelectedStationId}
                  loading={loadingDash}
                  error={dashError}
                />
              </div>

              <div ref={geoInfoRef} className="cinematic-geo-side">
                <div className="surface-card space-telemetry-card">
                  <div className="card-header-row">
                    <div>
                      <span className="space-eyebrow">ACTIVE LOCATION SNAPSHOT</span>
                      <h3>
                        <MapPin size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                        {location.name}
                      </h3>
                    </div>
                    <DataCategoryTag kind={isGround ? 'ground' : 'gridded'} />
                  </div>

                  <div className="space-naqi-readout">
                    <div className="space-naqi-num" style={{ color: severity.color }}>
                      {current?.naqi_requirements_met === false
                        ? 'Withheld'
                        : animatedAqi != null
                          ? Math.round(animatedAqi)
                          : '—'}
                    </div>
                    <div>
                      <strong style={{ color: severity.color }}>{severity.label}</strong>
                      <p className="card-sub">
                        Dominant: {naqi?.dominant_pollutant ?? '—'} · Updated:{' '}
                        {formatTimestamp(current?.time)}
                      </p>
                    </div>
                  </div>

                  <div className="cinematic-stat-row">
                    <div className="cinematic-stat">
                      <span>STATIONS FOUND</span>
                      <strong>{stations.length}</strong>
                    </div>
                    <div className="cinematic-stat">
                      <span>LIVE REPORTING</span>
                      <strong>
                        <Radio
                          size={12}
                          style={{
                            color: liveCount > 0 ? 'var(--aqi-green)' : 'var(--text-muted)',
                            marginRight: 4,
                            verticalAlign: 'middle',
                          }}
                        />
                        {liveCount}
                      </strong>
                    </div>
                    <div className="cinematic-stat">
                      <span>COORDINATES</span>
                      <strong>
                        {location.latitude.toFixed(2)}°N, {location.longitude.toFixed(2)}°E
                      </strong>
                    </div>
                  </div>

                  <div className="space-card-footer">
                    <span>{sourceLabel(current?.selected_source, current?.source)}</span>
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => onNavigate('/dashboard')}
                    >
                      Open Full Dashboard →
                    </button>
                  </div>
                </div>

                <div className="surface-card cinematic-stations-mini">
                  <div className="card-header-row">
                    <span className="space-eyebrow" style={{ marginBottom: 0 }}>
                      NEARBY GROUND MONITORS
                    </span>
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => onNavigate('/stations')}
                    >
                      View all ({stations.length}) →
                    </button>
                  </div>
                  {stations.length === 0 ? (
                    <p className="card-sub" style={{ marginTop: 8 }}>
                      No ground stations discovered within 25 km of {location.name}.
                    </p>
                  ) : (
                    <div className="cinematic-stations-mini__list">
                      {stations.slice(0, 3).map((st) => {
                        const isSelected = selectedStationId === st.station_id;
                        return (
                          <button
                            key={st.station_id}
                            type="button"
                            className={`cinematic-stations-mini__row ${isSelected ? 'is-selected' : ''}`}
                            onMouseEnter={() => setSelectedStationId(st.station_id)}
                            onFocus={() => setSelectedStationId(st.station_id)}
                            onClick={() => onNavigate('/stations')}
                            aria-current={isSelected ? 'true' : undefined}
                          >
                            <div className="cinematic-stations-mini__meta">
                              <strong>{st.station_name}</strong>
                              <span>
                                {st.provider} · {st.distance_km.toFixed(1)} km
                              </span>
                            </div>
                            <span
                              className={`status-pill ${
                                st.data_availability_status === 'live_reporting'
                                  ? 'status-pill--live'
                                  : 'status-pill--warn'
                              }`}
                            >
                              {st.data_availability_status === 'live_reporting'
                                ? 'Live'
                                : st.data_availability_status === 'stale_measurements'
                                  ? 'Stale'
                                  : 'Meta'}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ================= LAYER 1 (FOREGROUND): REFERENCE-STYLE HERO + CRESCENT EARTH ================= */}
      <div ref={heroLayerRef} className="cinematic-hero-layer ref-hero-layer">
        <div className="space-container ref-hero-grid">
          <div ref={heroCopyRef} className="ref-hero-left">
            <h1 className="ref-hero-title">
              From Space to Your Screen –
              <span>India&apos;s Air, Visualized.</span>
            </h1>
            <p className="ref-hero-desc">
              Explore real-time air quality from space and ground monitoring stations, anywhere in
              India.
            </p>

            {/* White pill search bar matching reference with blue underline */}
            <div className="ref-search-shell">
              <form className="ref-search-pill" onSubmit={handleFormSubmit}>
                <input
                  type="text"
                  value={query}
                  onChange={(e) => onQueryChange(e.target.value)}
                  placeholder="Search your city..."
                  aria-label="Search Indian location"
                />
                <button
                  type="button"
                  className="ref-search-icon-btn"
                  onClick={onResolveGps}
                  disabled={resolving}
                  title="Use current GPS location"
                  aria-label="Use current GPS location"
                >
                  <MapPin size={18} />
                </button>
                <button
                  type="submit"
                  className="ref-search-go-btn"
                  disabled={resolving}
                  title="Go to Explore Air Quality Across India"
                  aria-label="Go to Explore Air Quality Across India"
                >
                  <span>{resolving ? '...' : 'Go'}</span>
                  <ArrowRight size={15} />
                </button>
              </form>
              <div className="ref-search-underline" aria-hidden="true" />

              {searchingSug && (
                <div className="hero-search-status">Searching Indian locations...</div>
              )}

              {resolutionError && (
                <div className="hero-search-error" role="alert">
                  {resolutionError}
                </div>
              )}

              {suggestions.length > 0 && (
                <div className="hero-suggestions" role="listbox">
                  {suggestions.map((item) => (
                    <button
                      key={`${item.provider}-${item.latitude}-${item.longitude}`}
                      type="button"
                      className="hero-suggestion-item"
                      onClick={() => onSelectSuggestion(item)}
                    >
                      <div>
                        <strong>{item.name}</strong>
                        <span>
                          {[item.city, item.district, item.state].filter(Boolean).join(', ')}
                        </span>
                      </div>
                      <small>{item.provider}</small>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Blue-bordered split CTA button matching reference */}
            <div className="ref-hero-cta-row">
              <button
                type="button"
                className="ref-split-cta"
                onClick={() => onNavigate('/air-quality')}
              >
                <span className="ref-split-cta__text">
                  Check my city&apos;s
                  <br />
                  Air
                </span>
                <span className="ref-split-cta__arrow" aria-hidden="true">
                  <ArrowRight size={19} />
                </span>
              </button>
            </div>
          </div>

          {/* Right side: Crescent Earth inside clean concentric rings + satellite caption */}
          <div className="ref-hero-right">
            <div ref={earthWrapperRef} className="cinematic-earth-wrapper ref-earth-wrapper">
              <div
                ref={earthStageRef}
                className="earth-stage cinematic-earth-stage ref-earth-stage"
                aria-label="Earth atmospheric observation visualization"
              >
                <div ref={earthHaloRef} className="ref-earth-halo" aria-hidden="true" />

                {/* Clean concentric circular rings matching reference */}
                <div ref={earthOrbitsRef} className="ref-concentric-rings" aria-hidden="true">
                  <div className="ref-ring ref-ring--outer" />
                  <div className="ref-ring ref-ring--inner" />
                </div>

                {/* Dramatic Crescent Earth Globe */}
                <div ref={earthGlobeRef} className="ref-earth-globe">
                  <div className="ref-earth-surface" />
                  <div ref={earthDarkenRef} className="earth-globe__darken" aria-hidden="true" />
                </div>
              </div>
            </div>

            {/* Editorial centered satellite caption below rings */}
            <div ref={satCaptionRef} className="ref-sat-caption">
              {hasSelectedRegion && (
                <>
                  <p>
                    AIRZA · Active Region: <strong>{location.name}</strong> (
                    {location.latitude.toFixed(2)}°N, {location.longitude.toFixed(2)}°E)
                  </p>
                  <p>
                    Source: {sourceLabel(current?.selected_source, current?.source)}
                    {current?.naqi_requirements_met !== false && naqi?.aqi != null
                      ? ` · NAQI ${naqi.aqi} (${naqi.category || 'Live'})`
                      : ''}
                  </p>
                  <p className="ref-sat-caption__muted">
                    Earth observation &amp; ground-station airshed intelligence across India. Scroll
                    once to descend to the geographical station map.
                  </p>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Scroll descent cue */}
        <div ref={heroCueRef} className="cinematic-scroll-cue" aria-hidden="true">
          <span>SCROLL TO DESCEND</span>
          <ChevronDown size={16} />
        </div>
      </div>
    </section>
  );
};
