import React, { useEffect, useMemo, useState } from 'react';
import {
  Wind,
  Fan,
  Lock,
  Sparkles,
  Flame,
  Cigarette,
  Users,
  ShieldCheck,
  Check,
} from 'lucide-react';
import {
  recommendPurifiersApi,
  simulateIndoorAirApi,
  type CityAirSnapshot,
  type IndoorSimulationResponse,
  type PurifierRecommendationResponse,
} from '../lib/airQualityApi';
import type { SensitivityProfile } from './ProfileModal';
import { AirExplainerDemo } from './AirExplainerDemo';

interface IndoorRoomSimulatorProps {
  snapshot: CityAirSnapshot;
  profile: SensitivityProfile;
}

const PURIFIER_MODES = [
  { id: 'off', label: 'Off', cadr: 0 },
  { id: 'quiet', label: 'Night Quiet', cadr: 120 },
  { id: 'auto', label: 'Standard', cadr: 240 },
  { id: 'turbo', label: 'Turbo Clean', cadr: 380 },
];

export const IndoorRoomSimulator: React.FC<IndoorRoomSimulatorProps> = ({
  snapshot,
  profile,
}) => {
  const outdoorPm25 = snapshot.pollutants['PM2.5'] ?? 45;
  const outdoorPm10 = snapshot.pollutants.PM10;
  const outdoorNo2 = snapshot.pollutants.NO2;

  const [windowsOpen, setWindowsOpen] = useState<boolean>(outdoorPm25 <= 55);
  const [purifierId, setPurifierId] = useState<string>(outdoorPm25 > 65 ? 'auto' : 'off');
  const [customCadr, setCustomCadr] = useState<number | null>(null);
  const [roomSqFt, setRoomSqFt] = useState<number>(180);
  const [occupants, setOccupants] = useState<number>(2);
  const [cookingInside, setCookingInside] = useState<boolean>(false);
  const [smokingInside, setSmokingInside] = useState<boolean>(false);
  const [budgetTier, setBudgetTier] = useState<'any' | 'budget' | 'mid' | 'premium'>('any');

  const [simResult, setSimResult] = useState<IndoorSimulationResponse | null>(null);
  const [purifierPlan, setPurifierPlan] = useState<PurifierRecommendationResponse | null>(null);
  const [loadingPlan, setLoadingPlan] = useState<boolean>(false);

  const selectedMode = PURIFIER_MODES.find((p) => p.id === purifierId) ?? PURIFIER_MODES[0];
  const activeCadr = customCadr !== null ? customCadr : selectedMode.cadr;

  useEffect(() => {
    let active = true;
    void simulateIndoorAirApi({
      outdoor_pm25: outdoorPm25,
      outdoor_pm10: outdoorPm10,
      room_area_sqft: roomSqFt,
      ceiling_height_ft: 9.5,
      windows_open: windowsOpen,
      windows_count: 1,
      ventilation_type: 'natural',
      purifier_cadr: activeCadr,
      occupants,
      cooking_inside: cookingInside,
      smoking_inside: smokingInside,
      safe_pm25_target: profile.safePm25Target,
      duration_minutes: 60,
    }).then((res) => {
      if (active) setSimResult(res);
    });
    return () => {
      active = false;
    };
  }, [
    outdoorPm25,
    outdoorPm10,
    roomSqFt,
    windowsOpen,
    activeCadr,
    occupants,
    cookingInside,
    smokingInside,
    profile.safePm25Target,
  ]);

  useEffect(() => {
    let active = true;
    setLoadingPlan(true);
    void recommendPurifiersApi({
      outdoor_pm25: outdoorPm25,
      outdoor_pm10: outdoorPm10,
      outdoor_no2: outdoorNo2,
      room_area_sqft: roomSqFt,
      ceiling_height_ft: 9.5,
      windows_open: windowsOpen,
      windows_count: 1,
      ventilation_type: 'natural',
      occupants,
      cooking_inside: cookingInside,
      smoking_inside: smokingInside,
      safe_pm25_target: profile.safePm25Target,
      budget_tier: budgetTier,
    })
      .then((res) => {
        if (active) setPurifierPlan(res);
      })
      .finally(() => {
        if (active) setLoadingPlan(false);
      });
    return () => {
      active = false;
    };
  }, [
    outdoorPm25,
    outdoorPm10,
    outdoorNo2,
    roomSqFt,
    windowsOpen,
    occupants,
    cookingInside,
    smokingInside,
    profile.safePm25Target,
    budgetTier,
  ]);

  const points = useMemo(() => {
    if (simResult?.timeline?.length) {
      return simResult.timeline.map((pt) => ({ min: pt.minute, pm25: pt.pm25 }));
    }
    return [
      { min: 0, pm25: Math.round(outdoorPm25 * 0.78) },
      { min: 60, pm25: Math.round(outdoorPm25 * 0.5) },
    ];
  }, [simResult, outdoorPm25]);

  const finalPm25 = simResult?.final_pm25 ?? points[points.length - 1].pm25;
  const meetsTarget = simResult?.meets_target ?? finalPm25 <= profile.safePm25Target;

  const svgPaths = useMemo(() => {
    const w = 360;
    const h = 110;
    const padX = 10;
    const padY = 14;
    const maxSeries = Math.max(...points.map((p) => p.pm25), 0);
    const maxVal = Math.max(outdoorPm25, profile.safePm25Target, maxSeries, 40) * 1.08;

    const toCoord = (idx: number, val: number) => {
      const x = padX + (idx / Math.max(points.length - 1, 1)) * (w - padX * 2);
      const y = h - padY - (Math.min(val, maxVal) / maxVal) * (h - padY * 2);
      return { x, y };
    };

    const coords = points.map((pt, i) => toCoord(i, pt.pm25));
    let line = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
    for (let i = 1; i < coords.length; i += 1) {
      line += ` L ${coords[i].x.toFixed(1)} ${coords[i].y.toFixed(1)}`;
    }
    const area = `${line} L ${coords[coords.length - 1].x.toFixed(1)} ${h} L ${coords[0].x.toFixed(1)} ${h} Z`;
    const targetY =
      h - padY - (Math.min(profile.safePm25Target, maxVal) / maxVal) * (h - padY * 2);

    return { line, area, coords, targetY };
  }, [points, outdoorPm25, profile.safePm25Target]);

  const applyPreset = (
    openWin: boolean,
    purId: string,
    sqFt: number,
    cooking = false,
    smoking = false
  ) => {
    setWindowsOpen(openWin);
    setPurifierId(purId);
    setCustomCadr(null);
    setRoomSqFt(sqFt);
    setCookingInside(cooking);
    setSmokingInside(smoking);
  };

  const roomSizeLabel =
    roomSqFt <= 140 ? 'Small Bedroom' : roomSqFt <= 240 ? 'Standard Bedroom' : 'Living Room';

  return (
    <div className="room-sim">
      <div className="room-sim__header">
        <div>
          <p className="eyebrow-line">
            INDOOR AIR SIMULATION ENGINE · {snapshot.city.toUpperCase()}
          </p>
          <h3 className="room-sim__title">
            Should I open windows{' '}
            <span className="text-blush">or run a purifier?</span>
          </h3>
        </div>
        <div className={`room-verdict ${meetsTarget ? 'is-safe' : 'is-warn'}`}>
          {simResult?.ventilation_verdict ?? (meetsTarget ? 'Safe Room Air' : 'Needs Filtration')}
        </div>
      </div>

      {/* 1-click real-life examples */}
      <div className="example-presets">
        <span className="example-presets__label">
          <Sparkles size={13} /> Try a real-life example:
        </span>
        <button
          type="button"
          className="example-preset-btn"
          onClick={() => applyPreset(true, 'off', 180, false, false)}
        >
          Open Windows (No Purifier)
        </button>
        <button
          type="button"
          className="example-preset-btn"
          onClick={() => applyPreset(false, 'quiet', 160, false, false)}
        >
          Sleep Mode (Sealed + Quiet)
        </button>
        <button
          type="button"
          className="example-preset-btn"
          onClick={() => applyPreset(false, 'turbo', 200, true, false)}
        >
          Cooking + Turbo HEPA
        </button>
      </div>

      <div className="room-sim__grid">
        <div className="room-controls">
          <div className="room-control-group">
            <span className="room-label">Windows</span>
            <div className="toggle-pair">
              <button
                type="button"
                className={`toggle-btn ${windowsOpen ? 'is-active' : ''}`}
                onClick={() => setWindowsOpen(true)}
              >
                <Wind size={14} />
                <span>Open</span>
              </button>
              <button
                type="button"
                className={`toggle-btn ${!windowsOpen ? 'is-active' : ''}`}
                onClick={() => setWindowsOpen(false)}
              >
                <Lock size={14} />
                <span>Closed / Sealed</span>
              </button>
            </div>
          </div>

          <div className="room-control-group">
            <div className="slider-head">
              <span className="room-label">Air Purifier Fan Speed</span>
              <span className="room-val">CADR {activeCadr} m³/h</span>
            </div>
            <div className="purifier-pills">
              {PURIFIER_MODES.map((m) => {
                const isActive = customCadr === null && purifierId === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={`purifier-pill ${isActive ? 'is-active' : ''}`}
                    onClick={() => {
                      setCustomCadr(null);
                      setPurifierId(m.id);
                    }}
                  >
                    <Fan size={12} />
                    <span>{m.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="room-control-group">
            <div className="slider-head">
              <span className="room-label">Room Size</span>
              <span className="room-val">
                {roomSizeLabel} ({roomSqFt} sq ft)
              </span>
            </div>
            <input
              type="range"
              min={100}
              max={420}
              step={20}
              value={roomSqFt}
              onChange={(e) => setRoomSqFt(Number(e.target.value))}
              className="slate-slider"
            />
          </div>

          <div className="room-control-group">
            <span className="room-label">Indoor Pollution Sources &amp; Occupants</span>
            <div className="indoor-sources-row">
              <button
                type="button"
                className={`source-chip ${cookingInside ? 'is-active' : ''}`}
                onClick={() => setCookingInside((v) => !v)}
              >
                <Flame size={12} />
                <span>Cooking</span>
              </button>
              <button
                type="button"
                className={`source-chip ${smokingInside ? 'is-active' : ''}`}
                onClick={() => setSmokingInside((v) => !v)}
              >
                <Cigarette size={12} />
                <span>Smoke</span>
              </button>
              <div className="occupants-stepper">
                <Users size={12} />
                <span>{occupants}</span>
                <button
                  type="button"
                  aria-label="Decrease occupants"
                  onClick={() => setOccupants((n) => Math.max(1, n - 1))}
                >
                  −
                </button>
                <button
                  type="button"
                  aria-label="Increase occupants"
                  onClick={() => setOccupants((n) => Math.min(8, n + 1))}
                >
                  +
                </button>
              </div>
            </div>
          </div>
        </div>

        <div className="room-chart-panel">
          <div className="room-chart-top">
            <span>Room Dust After 60 Minutes</span>
            <strong>
              {finalPm25} µg/m³ <small>(vs {outdoorPm25} outside)</small>
            </strong>
          </div>

          <svg viewBox="0 0 360 110" className="room-svg" preserveAspectRatio="none">
            <defs>
              <linearGradient id="roomGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="rgba(230, 194, 196, 0.34)" />
                <stop offset="100%" stopColor="rgba(230, 194, 196, 0.02)" />
              </linearGradient>
            </defs>

            <line
              x1={8}
              y1={svgPaths.targetY}
              x2={352}
              y2={svgPaths.targetY}
              stroke="rgba(126, 196, 167, 0.65)"
              strokeWidth="1"
              strokeDasharray="4 3"
            />
            <text
              x={12}
              y={Math.max(11, svgPaths.targetY - 5)}
              fill="rgba(126, 196, 167, 0.9)"
              fontSize="8.5"
            >
              Safe Target ({profile.safePm25Target} µg/m³)
            </text>

            <path d={svgPaths.area} fill="url(#roomGrad)" />
            <path d={svgPaths.line} fill="none" stroke="#E6C2C4" strokeWidth="2" />

            <circle
              cx={svgPaths.coords[svgPaths.coords.length - 1].x}
              cy={svgPaths.coords[svgPaths.coords.length - 1].y}
              r="4"
              fill="#F4F5F3"
              stroke="#162934"
              strokeWidth="1.5"
            />
          </svg>

          <div className="sim-metrics-strip">
            <div>
              <span>Volume</span>
              <strong>{simResult ? `${simResult.room_volume_m3} m³` : '—'}</strong>
            </div>
            <div>
              <span>Purifier ACH</span>
              <strong>{simResult ? `${simResult.ach_purifier}×/hr` : '—'}</strong>
            </div>
            <div>
              <span>Steady State</span>
              <strong>{simResult ? `${simResult.steady_state_pm25} µg/m³` : '—'}</strong>
            </div>
            <div>
              <span>Time to Safe</span>
              <strong>
                {simResult?.time_to_safe_minutes !== null &&
                simResult?.time_to_safe_minutes !== undefined
                  ? `${simResult.time_to_safe_minutes} min`
                  : 'Needs CADR'}
              </strong>
            </div>
          </div>

          <p className="room-advice">{simResult?.guidance ?? 'Computing mass-balance trajectory...'}</p>
        </div>
      </div>

      {/* Purifier Recommendation Engine Section */}
      <div className="purifier-rec-section">
        <div className="purifier-rec__head">
          <div>
            <p className="eyebrow-line">PURIFIER RECOMMENDATION ENGINE</p>
            <h4 className="purifier-rec__title">
              Sized for your {roomSqFt} sq ft room in {snapshot.city}
            </h4>
          </div>

          <div className="budget-pills" role="group" aria-label="Purifier budget tier">
            {(['any', 'budget', 'mid', 'premium'] as const).map((tier) => (
              <button
                key={tier}
                type="button"
                className={`budget-pill ${budgetTier === tier ? 'is-active' : ''}`}
                onClick={() => setBudgetTier(tier)}
              >
                {tier === 'any' ? 'All Tiers' : tier[0].toUpperCase() + tier.slice(1)}
              </button>
            ))}
          </div>
        </div>

        {purifierPlan && (
          <>
            <div className="cadr-sizing-bar">
              <div className="cadr-pill">
                <span>Minimum CADR</span>
                <strong>{purifierPlan.sizing.minimum_cadr_m3_hr} m³/h</strong>
              </div>
              <div className="cadr-pill is-highlight">
                <span>Optimal CADR ({purifierPlan.sizing.target_ach} ACH)</span>
                <strong>{purifierPlan.sizing.optimal_cadr_m3_hr} m³/h</strong>
              </div>
              <div className="cadr-pill">
                <span>Activated Carbon</span>
                <strong>
                  {purifierPlan.needs_activated_carbon ? 'Required (VOC / Smoke)' : 'Standard'}
                </strong>
              </div>
            </div>

            <div className="filter-req-list">
              {purifierPlan.filter_requirements.map((req) => (
                <span key={req} className="filter-req-chip">
                  <ShieldCheck size={12} />
                  <span>{req}</span>
                </span>
              ))}
            </div>

            <div className="purifier-cards-grid">
              {purifierPlan.recommendations.slice(0, 3).map((rec, idx) => {
                const isTesting = customCadr === rec.cadr_m3_hr;
                return (
                  <div
                    key={rec.id}
                    className={`purifier-rec-card ${idx === 0 ? 'is-top-match' : ''}`}
                  >
                    <div className="purifier-rec-card__top">
                      <span className="match-score-pill">
                        {idx === 0 ? 'Top Match · ' : ''}
                        {rec.match_score}% fit
                      </span>
                      <span className="price-band">{rec.price_band_inr}</span>
                    </div>

                    <h5 className="purifier-rec-card__name">{rec.name}</h5>
                    <p className="purifier-rec-card__stack">{rec.filter_stack}</p>

                    <div className="purifier-rec-specs">
                      <div>
                        <span>CADR</span>
                        <strong>{rec.cadr_m3_hr} m³/h</strong>
                      </div>
                      <div>
                        <span>Room ACH</span>
                        <strong>{rec.effective_ach}×/hr</strong>
                      </div>
                      <div>
                        <span>60-min PM2.5</span>
                        <strong>{rec.projected_60min_pm25} µg/m³</strong>
                      </div>
                    </div>

                    <p className="purifier-rec-schedule">{rec.recommended_schedule}</p>

                    <button
                      type="button"
                      className={`test-purifier-btn ${isTesting ? 'is-active' : ''}`}
                      onClick={() => setCustomCadr(rec.cadr_m3_hr)}
                    >
                      {isTesting ? <Check size={13} /> : <Fan size={13} />}
                      <span>
                        {isTesting ? `Testing (${rec.cadr_m3_hr} m³/h)` : 'Test in Room Simulator'}
                      </span>
                    </button>
                  </div>
                );
              })}
            </div>
            {loadingPlan && <p className="purifier-loading-note">Updating recommendations...</p>}
          </>
        )}
      </div>

      <AirExplainerDemo
        mode="room"
        snapshot={snapshot}
        windowsOpen={windowsOpen}
        purifierActive={activeCadr > 0}
      />
    </div>
  );
};
