import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronUp,
  Fan,
  Minus,
  Plus,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { airQualityApi } from '../api/airQualityApi';
import { purifierApi } from '../api/purifierApi';
import { buildCacheKey, cachedFetch } from '../api/queryCache';
import { IndoorTrajectoryChart } from '../components/charts/IndoorTrajectoryChart';
import { KpiCard } from '../components/common/KpiCard';
import { ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';
import { POPULAR_PURIFIERS } from '../data/popularPurifiers';
import type { IndoorSimulateData } from '../types/api';

const ROOM_PRESETS = [
  { id: 'study', label: 'Study', sub: '10×9 ft', length: 10, width: 9 },
  { id: 'bedroom', label: 'Bedroom', sub: '15×12 ft', length: 15, width: 12 },
  { id: 'living', label: 'Living room', sub: '18×14 ft', length: 18, width: 14 },
] as const;

const OUTDOOR_PRESETS = [
  { label: 'Good', value: 20 },
  { label: 'Moderate', value: 48 },
  { label: 'Poor', value: 120 },
  { label: 'Very poor', value: 250 },
] as const;

interface StepperInputProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit: string;
  onChange: (next: number) => void;
}

const StepperInput: React.FC<StepperInputProps> = ({
  label,
  value,
  min,
  max,
  step = 1,
  unit,
  onChange,
}) => {
  const clamp = (n: number) => Math.min(max, Math.max(min, Math.round(n * 10) / 10));
  return (
    <div className="field">
      <span>
        {label} ({unit})
      </span>
      <div className="stepper-control">
        <button
          type="button"
          className="stepper-btn"
          aria-label={`Decrease ${label}`}
          disabled={value <= min}
          onClick={() => onChange(clamp(value - step))}
        >
          <Minus size={14} />
        </button>
        <input
          type="number"
          min={min}
          max={max}
          step={step}
          value={value}
          aria-label={label}
          onChange={(e) => {
            const parsed = Number(e.target.value);
            if (!Number.isNaN(parsed)) onChange(clamp(parsed));
          }}
        />
        <button
          type="button"
          className="stepper-btn"
          aria-label={`Increase ${label}`}
          disabled={value >= max}
          onClick={() => onChange(clamp(value + step))}
        >
          <Plus size={14} />
        </button>
      </div>
    </div>
  );
};

interface FloorPlanProps {
  lengthFt: number;
  widthFt: number;
  windowsOpen: boolean;
}

const RoomFloorPlan: React.FC<FloorPlanProps> = ({ lengthFt, widthFt, windowsOpen }) => {
  const maxBoxW = 210;
  const maxBoxH = 120;
  const ratio = Math.min(maxBoxW / Math.max(1, lengthFt), maxBoxH / Math.max(1, widthFt));
  const rectW = Math.max(48, Math.round(lengthFt * ratio));
  const rectH = Math.max(36, Math.round(widthFt * ratio));
  const x = Math.round((260 - rectW) / 2);
  const y = Math.round((154 - rectH) / 2);

  return (
    <div className="floorplan-box">
      <svg
        viewBox="0 0 260 154"
        className="floorplan-svg"
        role="img"
        aria-label={`Room floor plan ${lengthFt} by ${widthFt} feet with windows ${windowsOpen ? 'open' : 'closed'}`}
      >
        <rect
          x={x}
          y={y}
          width={rectW}
          height={rectH}
          rx={4}
          fill="#0d1522"
          stroke="#3cc3e0"
          strokeWidth={2}
        />

        {/* Window on top wall */}
        <line
          x1={x + rectW * 0.3}
          y1={y}
          x2={x + rectW * 0.7}
          y2={y}
          stroke={windowsOpen ? '#050608' : '#93d5ea'}
          strokeWidth={windowsOpen ? 4 : 3}
        />
        {windowsOpen && (
          <g stroke="#3cc3e0" strokeWidth={1.4} strokeDasharray="3 2">
            <line x1={x + rectW * 0.42} y1={y - 10} x2={x + rectW * 0.42} y2={y + 12} />
            <line x1={x + rectW * 0.58} y1={y - 10} x2={x + rectW * 0.58} y2={y + 12} />
          </g>
        )}

        <text x={130} y={y + rectH / 2 + 4} textAnchor="middle" fill="#f1f3f5" fontSize="11.5" fontWeight={600}>
          {Math.round(lengthFt * widthFt)} sq ft
        </text>
        <text x={130} y={y + rectH + 15} textAnchor="middle" fill="#9aa1ab" fontSize="10.5">
          {lengthFt} ft × {widthFt} ft · Window {windowsOpen ? 'open' : 'closed'}
        </text>
      </svg>
    </div>
  );
};

export const IndoorSimulatorPage: React.FC = () => {
  const { location } = useLocationContext();

  const [roomLengthFt, setRoomLengthFt] = useState(15);
  const [roomWidthFt, setRoomWidthFt] = useState(12);
  const [roomHeightFt, setRoomHeightFt] = useState(9.5);
  const [outdoorPm25, setOutdoorPm25] = useState<number>(85);
  const [windowsOpen, setWindowsOpen] = useState(false);

  // Advanced settings
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [ventilationType, setVentilationType] = useState<'natural' | 'mechanical' | 'mixed'>('natural');
  const [occupants, setOccupants] = useState<number>(2);
  const [cookingInside, setCookingInside] = useState(false);
  const [smokingInside, setSmokingInside] = useState(false);
  const [safeTarget, setSafeTarget] = useState<number>(35);
  const [purifierCadr, setPurifierCadr] = useState<number>(360);

  const [missingImages, setMissingImages] = useState<Record<string, boolean>>({});
  const [baselineSim, setBaselineSim] = useState<IndoorSimulateData | null>(null);
  const [purifierSim, setPurifierSim] = useState<IndoorSimulateData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const roomAreaSqft = Math.max(40, Math.min(3000, Number((roomLengthFt * roomWidthFt).toFixed(1))));

  // Default to live outdoor PM2.5 when available
  useEffect(() => {
    let cancelled = false;
    const key = buildCacheKey('air-quality-current', {
      latitude: location.latitude,
      longitude: location.longitude,
      city: location.city ?? location.name,
    });
    void cachedFetch(
      key,
      () =>
        airQualityApi.getCurrent({
          latitude: location.latitude,
          longitude: location.longitude,
          city: location.city ?? location.name,
        }),
      { ttlMs: 3 * 60 * 1000 }
    )
      .then((res) => {
        if (!cancelled && typeof res.pollutants?.pm25 === 'number') {
          setOutdoorPm25(Math.round(res.pollutants.pm25));
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [location.latitude, location.longitude, location.city, location.name]);

  const runSimulation = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      const commonPayload = {
        outdoor_pm25: outdoorPm25,
        room_area_sqft: roomAreaSqft,
        ceiling_height_ft: roomHeightFt,
        windows_open: windowsOpen,
        windows_count: 1,
        ventilation_type: ventilationType,
        occupants,
        cooking_inside: cookingInside,
        smoking_inside: smokingInside,
        safe_pm25_target: safeTarget,
        duration_minutes: 60,
      };

      try {
        if (purifierCadr <= 0) {
          const baseRes = await purifierApi.simulateIndoor(
            { ...commonPayload, purifier_cadr: 0 },
            signal
          );
          if (!signal?.aborted) {
            setBaselineSim(baseRes.data);
            setPurifierSim(baseRes.data);
          }
        } else {
          const [baseRes, purRes] = await Promise.all([
            purifierApi.simulateIndoor({ ...commonPayload, purifier_cadr: 0 }, signal),
            purifierApi.simulateIndoor({ ...commonPayload, purifier_cadr: purifierCadr }, signal),
          ]);
          if (!signal?.aborted) {
            setBaselineSim(baseRes.data);
            setPurifierSim(purRes.data);
          }
        }
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to run indoor air simulation.');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [
      outdoorPm25,
      roomAreaSqft,
      roomHeightFt,
      windowsOpen,
      ventilationType,
      occupants,
      cookingInside,
      smokingInside,
      safeTarget,
      purifierCadr,
    ]
  );

  useEffect(() => {
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => void runSimulation(ctrl.signal), 180);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [runSimulation]);

  const meetsTarget = useMemo(() => {
    if (!purifierSim) return false;
    return purifierSim.final_pm25 <= safeTarget;
  }, [purifierSim, safeTarget]);

  const verdictText = useMemo(() => {
    if (!purifierSim) return null;
    if (meetsTarget) {
      return purifierSim.time_to_safe_minutes != null
        ? `Safe: Your room reaches ${safeTarget} µg/m³ in ${purifierSim.time_to_safe_minutes} minutes.`
        : `Safe: Indoor air stays at or below your ${safeTarget} µg/m³ target.`;
    }
    return purifierCadr === 0
      ? `Above target (${purifierSim.final_pm25} µg/m³ after 1 hour). Try selecting a purifier below.`
      : `Still above your ${safeTarget} µg/m³ target after 1 hour. Try a higher-CADR purifier or closing windows.`;
  }, [purifierSim, meetsTarget, safeTarget, purifierCadr]);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Indoor Air Simulator · {location.name}</span>
          <h1>Is your room&apos;s air safe?</h1>
          <p>Set your room, then try a purifier.</p>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void runSimulation()} />}

      <div className="two-col-grid">
        {/* Your room card */}
        <div className="surface-card">
          <h3>Your room</h3>

          <div className="form-stack" style={{ marginTop: 12 }}>
            <div className="field">
              <span>Room preset</span>
              <div className="toggle-chips-row">
                {ROOM_PRESETS.map((preset) => {
                  const active = roomLengthFt === preset.length && roomWidthFt === preset.width;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      className={`btn btn-sm ${active ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => {
                        setRoomLengthFt(preset.length);
                        setRoomWidthFt(preset.width);
                      }}
                    >
                      {preset.label} ({preset.sub})
                    </button>
                  );
                })}
              </div>
            </div>

            <RoomFloorPlan lengthFt={roomLengthFt} widthFt={roomWidthFt} windowsOpen={windowsOpen} />

            <div className="form-grid-3">
              <StepperInput
                label="Length"
                value={roomLengthFt}
                min={6}
                max={80}
                step={1}
                unit="ft"
                onChange={setRoomLengthFt}
              />
              <StepperInput
                label="Width"
                value={roomWidthFt}
                min={6}
                max={80}
                step={1}
                unit="ft"
                onChange={setRoomWidthFt}
              />
              <StepperInput
                label="Height"
                value={roomHeightFt}
                min={6}
                max={25}
                step={0.5}
                unit="ft"
                onChange={setRoomHeightFt}
              />
            </div>

            <div className="field">
              <span>Outdoor air (PM2.5: {outdoorPm25} µg/m³)</span>
              <div className="toggle-chips-row">
                {OUTDOOR_PRESETS.map((opt) => (
                  <button
                    key={opt.label}
                    type="button"
                    className={`btn btn-sm ${outdoorPm25 === opt.value ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => setOutdoorPm25(opt.value)}
                  >
                    {opt.label} ({opt.value})
                  </button>
                ))}
              </div>
            </div>

            <div className="field">
              <span>Windows</span>
              <div className="toggle-chips-row">
                <button
                  type="button"
                  className={`btn btn-sm ${!windowsOpen ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setWindowsOpen(false)}
                >
                  Closed
                </button>
                <button
                  type="button"
                  className={`btn btn-sm ${windowsOpen ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setWindowsOpen(true)}
                >
                  Open
                </button>
              </div>
            </div>

            <div className="advanced-disclosure">
              <button
                type="button"
                className="advanced-disclosure__btn"
                aria-expanded={advancedOpen}
                onClick={() => setAdvancedOpen((v) => !v)}
              >
                <span>Advanced settings</span>
                {advancedOpen ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
              </button>

              {advancedOpen && (
                <div className="advanced-disclosure__body">
                  <div className="form-grid-3">
                    <label className="field">
                      <span>Ventilation type</span>
                      <select
                        value={ventilationType}
                        onChange={(e) =>
                          setVentilationType(e.target.value as 'natural' | 'mechanical' | 'mixed')
                        }
                      >
                        <option value="natural">Natural</option>
                        <option value="mechanical">Mechanical</option>
                        <option value="mixed">Mixed</option>
                      </select>
                    </label>

                    <label className="field">
                      <span>Occupants</span>
                      <input
                        type="number"
                        min={0}
                        max={25}
                        value={occupants}
                        onChange={(e) => setOccupants(Math.max(0, Number(e.target.value) || 0))}
                      />
                    </label>

                    <label className="field">
                      <span>Target PM2.5 (µg/m³)</span>
                      <input
                        type="number"
                        min={5}
                        max={250}
                        value={safeTarget}
                        onChange={(e) => setSafeTarget(Math.max(5, Number(e.target.value) || 35))}
                      />
                    </label>
                  </div>

                  <label className="field">
                    <span>Existing CADR (m³/h)</span>
                    <input
                      type="number"
                      min={0}
                      max={1500}
                      step={10}
                      value={purifierCadr}
                      onChange={(e) => setPurifierCadr(Math.max(0, Number(e.target.value) || 0))}
                    />
                  </label>

                  <div className="toggle-chips-row">
                    <button
                      type="button"
                      className={`btn btn-sm ${cookingInside ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => setCookingInside((v) => !v)}
                    >
                      Cooking inside: {cookingInside ? 'Yes' : 'No'}
                    </button>
                    <button
                      type="button"
                      className={`btn btn-sm ${smokingInside ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => setSmokingInside((v) => !v)}
                    >
                      Smoking inside: {smokingInside ? 'Yes' : 'No'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Result card & Chart */}
        <div className="page-stack">
          <div className="surface-card">
            <div className="card-header-row">
              <h3>Result</h3>
              {purifierSim && (
                <span className={`status-pill ${meetsTarget ? 'status-pill--live' : ''}`}>
                  {meetsTarget ? <ShieldCheck size={13} /> : <ShieldAlert size={13} />}
                  <span style={{ marginLeft: 4 }}>{meetsTarget ? 'Meets target' : 'Above target'}</span>
                </span>
              )}
            </div>

            {verdictText && (
              <p style={{ marginTop: 8, fontSize: 14, color: 'var(--text-primary)' }}>{verdictText}</p>
            )}

            <div className="kpi-grid" style={{ marginTop: 14 }}>
              <KpiCard
                label="After 1 hr (No purifier)"
                value={baselineSim ? baselineSim.final_pm25 : '—'}
                unit="µg/m³"
                subtitle="Baseline room air"
              />
              <KpiCard
                label="After 1 hr (With purifier)"
                value={purifierSim ? purifierSim.final_pm25 : '—'}
                unit="µg/m³"
                subtitle={purifierCadr > 0 ? `CADR ${purifierCadr} m³/h` : 'No purifier selected'}
              />
              <KpiCard
                label="Time to reach target"
                value={
                  purifierSim?.time_to_safe_minutes != null
                    ? `${purifierSim.time_to_safe_minutes} min`
                    : 'Not reached'
                }
                subtitle={`Target ≤ ${safeTarget} µg/m³`}
              />
            </div>
          </div>

          {loading && !purifierSim ? (
            <LoadingSkeleton rows={2} height={130} />
          ) : (
            <IndoorTrajectoryChart
              noPurifierTimeline={baselineSim?.timeline ?? []}
              withPurifierTimeline={purifierSim?.timeline ?? []}
              safeTarget={safeTarget}
              hasPurifier={purifierCadr > 0}
            />
          )}
        </div>
      </div>

      {/* Try a popular purifier */}
      <div className="surface-card">
        <h3>Try a popular purifier</h3>
        <p className="card-sub">Select a purifier to compare its 1-hour impact against no purifier.</p>

        <div className="popular-purifier-grid" style={{ marginTop: 14 }}>
          {POPULAR_PURIFIERS.map((item) => {
            const selected = purifierCadr === item.cadr_m3_hr;
            const showPlaceholder = !item.imagePath || missingImages[item.id];
            return (
              <button
                key={item.id}
                type="button"
                className={`popular-purifier-card ${selected ? 'is-selected' : ''}`}
                aria-pressed={selected}
                onClick={() => setPurifierCadr(item.cadr_m3_hr)}
              >
                <div className="popular-purifier-card__media">
                  {showPlaceholder ? (
                    <div className="popular-purifier-card__placeholder" aria-hidden="true">
                      <Fan size={28} />
                    </div>
                  ) : (
                    <img
                      src={item.imagePath!}
                      alt={item.name}
                      onError={() =>
                        setMissingImages((prev) => ({ ...prev, [item.id]: true }))
                      }
                    />
                  )}
                </div>

                <div className="popular-purifier-card__body">
                  <strong>{item.name}</strong>
                  <span className="card-sub">{item.tagline}</span>
                  <div className="popular-purifier-card__meta">
                    <span>{item.cadr_m3_hr > 0 ? `${item.cadr_m3_hr} m³/h` : '0 m³/h'}</span>
                    <span>{item.priceLabel}</span>
                  </div>
                </div>

                {selected && (
                  <span className="popular-purifier-card__badge">
                    <Check size={12} /> Selected
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
