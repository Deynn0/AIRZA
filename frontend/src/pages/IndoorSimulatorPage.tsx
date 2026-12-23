import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Check, Fan, ShieldCheck } from 'lucide-react';
import { airQualityApi } from '../api/airQualityApi';
import { purifierApi } from '../api/purifierApi';
import { TimeSeriesChart } from '../components/charts/TimeSeriesChart';
import { KpiCard } from '../components/common/KpiCard';
import { ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';
import type { IndoorSimulateData, PurifierRecommendData } from '../types/api';

export const IndoorSimulatorPage: React.FC = () => {
  const { location } = useLocationContext();

  const [roomLengthFt, setRoomLengthFt] = useState(15);
  const [roomWidthFt, setRoomWidthFt] = useState(12);
  const [roomHeightFt, setRoomHeightFt] = useState(9.5);
  const [outdoorPm25, setOutdoorPm25] = useState<number>(85);
  const [safeTarget, setSafeTarget] = useState<number>(35);
  const [windowsOpen, setWindowsOpen] = useState(false);
  const [ventilationType, setVentilationType] = useState<'natural' | 'mechanical' | 'mixed'>('natural');
  const [purifierCadr, setPurifierCadr] = useState<number>(0);
  const [occupants, setOccupants] = useState<number>(2);
  const [cookingInside, setCookingInside] = useState(false);
  const [smokingInside, setSmokingInside] = useState(false);
  const [budgetTier, setBudgetTier] = useState<'any' | 'budget' | 'mid' | 'premium'>('any');
  const [durationMinutes, setDurationMinutes] = useState(60);

  const [simData, setSimData] = useState<IndoorSimulateData | null>(null);
  const [recData, setRecData] = useState<PurifierRecommendData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const roomAreaSqft = Math.max(40, Math.min(3000, Number((roomLengthFt * roomWidthFt).toFixed(1))));

  // Seed outdoor PM2.5 from live backend air quality when location changes
  useEffect(() => {
    const ctrl = new AbortController();
    void airQualityApi
      .getCurrent(
        {
          latitude: location.latitude,
          longitude: location.longitude,
          city: location.city ?? location.name,
        },
        ctrl.signal
      )
      .then((res) => {
        if (!ctrl.signal.aborted && typeof res.pollutants?.pm25 === 'number') {
          setOutdoorPm25(Math.round(res.pollutants.pm25));
        }
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [location.latitude, location.longitude, location.city, location.name]);

  const runSimulation = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [simRes, recRes] = await Promise.all([
          purifierApi.simulateIndoor(
            {
              outdoor_pm25: outdoorPm25,
              room_area_sqft: roomAreaSqft,
              ceiling_height_ft: roomHeightFt,
              windows_open: windowsOpen,
              windows_count: 1,
              ventilation_type: ventilationType,
              purifier_cadr: purifierCadr,
              occupants,
              cooking_inside: cookingInside,
              smoking_inside: smokingInside,
              safe_pm25_target: safeTarget,
              duration_minutes: durationMinutes,
            },
            signal
          ),
          purifierApi.recommendPurifiers(
            {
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
              budget_tier: budgetTier,
            },
            signal
          ),
        ]);
        if (!signal?.aborted) {
          setSimData(simRes.data);
          setRecData(recRes.data);
        }
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Indoor simulation failed.');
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
      purifierCadr,
      occupants,
      cookingInside,
      smokingInside,
      safeTarget,
      durationMinutes,
      budgetTier,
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

  const timelineSeries = useMemo(() => {
    const pts = simData?.timeline ?? [];
    return [
      {
        id: 'indoor-pm25',
        name: 'Indoor PM2.5',
        color: '#059669',
        unit: 'µg/m³',
        points: pts.map((p) => ({
          timestamp: String(p.minute),
          label: `${p.minute}m`,
          value: p.pm25,
          secondary: `NAQI ${p.aqi}`,
        })),
      },
      {
        id: 'indoor-pm10',
        name: 'Indoor PM10',
        color: '#0284c7',
        unit: 'µg/m³',
        points: pts.map((p) => ({
          timestamp: String(p.minute),
          label: `${p.minute}m`,
          value: p.pm10,
        })),
      },
    ];
  }, [simData]);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">
            Indoor Air &amp; Purifier Engine · /api/v1/indoor/simulate &amp; /purifier/recommend
          </span>
          <h1>Indoor Air Quality Simulator</h1>
          <p>
            Single-zone mass-balance physics and CADR sizing calculated directly by the FastAPI backend.
          </p>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void runSimulation()} />}

      <div className="two-col-grid">
        {/* Room & Source Configuration */}
        <div className="surface-card">
          <h3>Room Dimensions &amp; Air Parameters</h3>
          <div className="form-grid-3" style={{ marginTop: 14 }}>
            <label className="field">
              <span>Length (ft)</span>
              <input
                type="number"
                min={6}
                max={80}
                value={roomLengthFt}
                onChange={(e) => setRoomLengthFt(Math.max(6, Number(e.target.value)))}
              />
            </label>
            <label className="field">
              <span>Width (ft)</span>
              <input
                type="number"
                min={6}
                max={80}
                value={roomWidthFt}
                onChange={(e) => setRoomWidthFt(Math.max(6, Number(e.target.value)))}
              />
            </label>
            <label className="field">
              <span>Height (ft)</span>
              <input
                type="number"
                min={6}
                max={25}
                step={0.5}
                value={roomHeightFt}
                onChange={(e) => setRoomHeightFt(Math.max(6, Number(e.target.value)))}
              />
            </label>
          </div>

          <div className="form-grid-3" style={{ marginTop: 12 }}>
            <label className="field">
              <span>Outdoor PM2.5 (µg/m³)</span>
              <input
                type="number"
                min={0}
                max={1000}
                value={outdoorPm25}
                onChange={(e) => setOutdoorPm25(Math.max(0, Number(e.target.value)))}
              />
            </label>
            <label className="field">
              <span>Target PM2.5 (µg/m³)</span>
              <input
                type="number"
                min={5}
                max={250}
                value={safeTarget}
                onChange={(e) => setSafeTarget(Math.max(5, Number(e.target.value)))}
              />
            </label>
            <label className="field">
              <span>Existing CADR (m³/h, optional)</span>
              <input
                type="number"
                min={0}
                max={1500}
                step={20}
                value={purifierCadr}
                onChange={(e) => setPurifierCadr(Math.max(0, Number(e.target.value)))}
              />
            </label>
          </div>

          <div className="form-grid-3" style={{ marginTop: 12 }}>
            <label className="field">
              <span>Ventilation Type</span>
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
                onChange={(e) => setOccupants(Math.max(0, Number(e.target.value)))}
              />
            </label>
            <label className="field">
              <span>Duration (min)</span>
              <select
                value={durationMinutes}
                onChange={(e) => setDurationMinutes(Number(e.target.value))}
              >
                <option value={60}>60 min</option>
                <option value={120}>120 min</option>
                <option value={240}>240 min</option>
              </select>
            </label>
          </div>

          <div className="toggle-chips-row" style={{ marginTop: 14 }}>
            <button
              type="button"
              className={`btn btn-sm ${windowsOpen ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setWindowsOpen((v) => !v)}
            >
              Windows: {windowsOpen ? 'Open' : 'Closed'}
            </button>
            <button
              type="button"
              className={`btn btn-sm ${cookingInside ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setCookingInside((v) => !v)}
            >
              Cooking Inside: {cookingInside ? 'Yes' : 'No'}
            </button>
            <button
              type="button"
              className={`btn btn-sm ${smokingInside ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setSmokingInside((v) => !v)}
            >
              Smoking Inside: {smokingInside ? 'Yes' : 'No'}
            </button>
          </div>
        </div>

        {/* Simulation KPIs & Chart */}
        <div className="page-stack">
          <div className="kpi-grid">
            <KpiCard
              label="Room Volume"
              value={simData ? simData.room_volume_m3 : '—'}
              unit="m³"
              subtitle={`${roomAreaSqft} sq ft × ${roomHeightFt} ft`}
            />
            <KpiCard
              label="Required CADR"
              value={
                recData
                  ? `${recData.sizing.minimum_cadr_m3_hr}–${recData.sizing.optimal_cadr_m3_hr}`
                  : '—'
              }
              unit="m³/h"
              subtitle={recData ? `Target ACH: ${recData.sizing.target_ach}×/hr` : ''}
            />
            <KpiCard
              label={`Indoor PM2.5 (${durationMinutes}m)`}
              value={simData ? simData.final_pm25 : '—'}
              unit="µg/m³"
              subtitle={simData?.ventilation_verdict ?? ''}
            />
            <KpiCard
              label="Time to Target"
              value={
                simData?.time_to_safe_minutes != null
                  ? `${simData.time_to_safe_minutes} min`
                  : 'Not Reached'
              }
              subtitle={`Target ≤ ${safeTarget} µg/m³`}
            />
          </div>

          {loading && !simData ? (
            <LoadingSkeleton rows={2} height={110} />
          ) : (
            <TimeSeriesChart
              title="Simulated Indoor Particulate Trajectory"
              subtitle={simData?.guidance}
              yAxisLabel="µg/m³"
              series={timelineSeries}
            />
          )}
        </div>
      </div>

      {/* Backend Purifier Recommendations */}
      {recData && (
        <div className="surface-card">
          <div className="card-header-row">
            <div>
              <h3>Backend Purifier Sizing &amp; Recommendations</h3>
              <p className="card-sub">
                {recData.summary}
                {recData.baseline_no_purifier_pm25 != null
                  ? ` · Unpurified baseline: ${recData.baseline_no_purifier_pm25} µg/m³`
                  : ''}
              </p>
            </div>
            <select
              value={budgetTier}
              onChange={(e) =>
                setBudgetTier(e.target.value as 'any' | 'budget' | 'mid' | 'premium')
              }
              aria-label="Budget tier"
            >
              <option value="any">All Tiers</option>
              <option value="budget">Budget</option>
              <option value="mid">Mid-Range</option>
              <option value="premium">Premium</option>
            </select>
          </div>

          <div className="chip-wrap" style={{ marginTop: 10 }}>
            {recData.filter_requirements.map((req) => (
              <span key={req} className="info-chip">
                <ShieldCheck size={12} /> {req}
              </span>
            ))}
          </div>

          <div className="purifier-grid" style={{ marginTop: 16 }}>
            {recData.recommendations.map((rec) => {
              const active = purifierCadr === rec.cadr_m3_hr;
              return (
                <div key={rec.id} className={`purifier-card ${active ? 'is-selected' : ''}`}>
                  <div className="purifier-card__top">
                    <span className="status-pill status-pill--live">{rec.match_score}% Match</span>
                    <span className="mono-cell">{rec.price_band_inr}</span>
                  </div>
                  <h4>{rec.name}</h4>
                  <p className="card-sub">{rec.filter_stack}</p>
                  <dl className="detail-dl">
                    <div>
                      <dt>CADR</dt>
                      <dd className="mono-cell">{rec.cadr_m3_hr} m³/h</dd>
                    </div>
                    <div>
                      <dt>Effective ACH</dt>
                      <dd className="mono-cell">{rec.effective_ach}×/hr</dd>
                    </div>
                    <div>
                      <dt>60m PM2.5</dt>
                      <dd className="mono-cell">{rec.projected_60min_pm25} µg/m³</dd>
                    </div>
                    <div>
                      <dt>Noise / Power</dt>
                      <dd className="mono-cell">
                        {rec.noise_db_range} · {rec.power_watts}W
                      </dd>
                    </div>
                  </dl>
                  <p className="card-sub">{rec.recommended_schedule}</p>
                  <button
                    type="button"
                    className={`btn btn-sm ${active ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => setPurifierCadr(rec.cadr_m3_hr)}
                  >
                    {active ? <Check size={13} /> : <Fan size={13} />}
                    <span>{active ? 'Applied to Simulator' : 'Simulate This CADR'}</span>
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
