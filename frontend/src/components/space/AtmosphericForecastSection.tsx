import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  ArrowRight,
  BarChart3,
  Clock,
  Pause,
  Play,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { EmptyState, ErrorState, LoadingSkeleton } from '../common/StateViews';
import type { ForecastItem } from '../../types/api';
import { formatShortTime } from '../../utils/severity';

type ViewMode = 'line' | 'bars' | 'orbit';
type PollutantKey = 'pm25' | 'pm10';

interface AtmosphericForecastSectionProps {
  locationName: string;
  hourly: ForecastItem[];
  loading: boolean;
  error: string | null;
  source?: string | null;
  onOpenFullForecast: () => void;
}

interface Pm25Band {
  label: string;
}

const POLLUTANT_META: Record<
  PollutantKey,
  { label: string; color: string; standard: number; standardLabel: string }
> = {
  pm25: {
    label: 'PM2.5',
    color: '#3fd4e8',
    standard: 60,
    standardLabel: '24h std 60 µg/m³',
  },
  pm10: {
    label: 'PM10',
    color: '#3a8cff',
    standard: 100,
    standardLabel: '24h std 100 µg/m³',
  },
};

function getPm25Category(value: number | null | undefined): Pm25Band {
  if (value == null || !Number.isFinite(value)) return { label: 'Unavailable' };
  if (value <= 30) return { label: 'Good' };
  if (value <= 60) return { label: 'Satisfactory' };
  if (value <= 90) return { label: 'Moderate' };
  if (value <= 120) return { label: 'Poor' };
  if (value <= 250) return { label: 'Very Poor' };
  return { label: 'Severe' };
}

function formatHourDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

export const AtmosphericForecastSection: React.FC<AtmosphericForecastSectionProps> = ({
  locationName,
  hourly,
  loading,
  error,
  source,
  onOpenFullForecast,
}) => {
  const hours = useMemo(() => hourly.slice(0, 24), [hourly]);
  const [view, setView] = useState<ViewMode>('line');
  const [pollutant, setPollutant] = useState<PollutantKey>('pm25');
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const lineSvgRef = useRef<SVGSVGElement | null>(null);

  // Stop autoplay & clamp index when dataset changes
  useEffect(() => {
    setSelectedIdx((prev) => (hours.length === 0 ? 0 : Math.min(prev, hours.length - 1)));
    setIsPlaying(false);
  }, [hours.length, locationName]);

  // Step through 24 hours every 0.5 seconds; automatically cleaned up on unmount
  useEffect(() => {
    if (!isPlaying || hours.length <= 1) return undefined;
    const timer = window.setInterval(() => {
      setSelectedIdx((prev) => (prev + 1) % hours.length);
    }, 500);
    return () => window.clearInterval(timer);
  }, [isPlaying, hours.length]);

  const activeIdx = hoverIdx ?? selectedIdx;
  const activeItem = hours[activeIdx] ?? null;
  const activePm25 = activeItem?.pollutants?.pm25 ?? null;
  const activePm10 = activeItem?.pollutants?.pm10 ?? null;
  const activeCategory = getPm25Category(activePm25);
  const meta = POLLUTANT_META[pollutant];

  // Extract selected pollutant series
  const values = useMemo(
    () =>
      hours.map((h) => {
        const raw = h.pollutants?.[pollutant];
        return typeof raw === 'number' && Number.isFinite(raw) ? raw : null;
      }),
    [hours, pollutant]
  );

  // Dynamic peak & scale for active pollutant
  const { maxVal, yMax, peakIdx, peakVal } = useMemo(() => {
    let hi = 0;
    let pIdx = -1;
    values.forEach((v, idx) => {
      if (v != null && v > hi) {
        hi = v;
        pIdx = idx;
      }
    });
    const ceiling = Math.max(hi, meta.standard) * 1.18;
    const niceMax = Math.max(20, Math.ceil(ceiling / 10) * 10);
    return { maxVal: hi, yMax: niceMax, peakIdx: pIdx, peakVal: pIdx >= 0 ? hi : null };
  }, [values, meta.standard]);

  // One-line summary generated from live PM2.5 data (cleanest window + peak time)
  const summaryText = useMemo(() => {
    if (hours.length === 0) return null;
    const pm25Pairs = hours.map((h, i) => ({
      i,
      time: formatShortTime(h.time),
      val:
        typeof h.pollutants?.pm25 === 'number' && Number.isFinite(h.pollutants.pm25)
          ? h.pollutants.pm25
          : null,
    }));
    const valid = pm25Pairs.filter((p): p is { i: number; time: string; val: number } => p.val != null);
    if (valid.length === 0) {
      return `Predicted PM2.5 values are currently unavailable for ${locationName}.`;
    }

    const peak = valid.reduce((a, b) => (b.val > a.val ? b : a));

    // Find cleanest contiguous 3-hour window if available
    let cleanestLabel = `${valid[0].time}`;
    let cleanestAvg = valid[0].val;
    if (hours.length >= 3) {
      let bestSum = Infinity;
      let bestStart = -1;
      for (let i = 0; i <= hours.length - 3; i += 1) {
        const w0 = pm25Pairs[i].val;
        const w1 = pm25Pairs[i + 1].val;
        const w2 = pm25Pairs[i + 2].val;
        if (w0 != null && w1 != null && w2 != null) {
          const sum = w0 + w1 + w2;
          if (sum < bestSum) {
            bestSum = sum;
            bestStart = i;
          }
        }
      }
      if (bestStart >= 0) {
        cleanestLabel = `${pm25Pairs[bestStart].time}–${pm25Pairs[bestStart + 2].time}`;
        cleanestAvg = bestSum / 3;
      } else {
        const best = valid.reduce((a, b) => (b.val < a.val ? b : a));
        cleanestLabel = best.time;
        cleanestAvg = best.val;
      }
    } else {
      const best = valid.reduce((a, b) => (b.val < a.val ? b : a));
      cleanestLabel = best.time;
      cleanestAvg = best.val;
    }

    return {
      cleanestLabel,
      cleanestAvg: Math.round(cleanestAvg),
      peakTime: peak.time,
      peakVal: Math.round(peak.val),
    };
  }, [hours, locationName]);

  // Line chart geometry
  const LINE_W = 860;
  const LINE_H = 270;
  const PAD_L = 52;
  const PAD_R = 26;
  const PAD_T = 32;
  const PAD_B = 38;
  const PLOT_W = LINE_W - PAD_L - PAD_R;
  const PLOT_H = LINE_H - PAD_T - PAD_B;

  const getX = (idx: number) =>
    hours.length <= 1 ? PAD_L + PLOT_W / 2 : PAD_L + (idx / (hours.length - 1)) * PLOT_W;
  const getY = (val: number) => PAD_T + PLOT_H - (Math.max(0, Math.min(val, yMax)) / yMax) * PLOT_H;

  const linePathData = useMemo(() => {
    let line = '';
    let area = '';
    let started = false;
    let firstX = 0;
    let lastX = 0;

    values.forEach((v, idx) => {
      if (v == null) {
        started = false;
        return;
      }
      const x = getX(idx);
      const y = getY(v);
      if (!started) {
        line += `M ${x.toFixed(1)} ${y.toFixed(1)} `;
        area += `M ${x.toFixed(1)} ${(PAD_T + PLOT_H).toFixed(1)} L ${x.toFixed(1)} ${y.toFixed(1)} `;
        firstX = x;
        started = true;
      } else {
        line += `L ${x.toFixed(1)} ${y.toFixed(1)} `;
        area += `L ${x.toFixed(1)} ${y.toFixed(1)} `;
      }
      lastX = x;
    });

    if (area && lastX >= firstX) {
      area += `L ${lastX.toFixed(1)} ${(PAD_T + PLOT_H).toFixed(1)} Z`;
    }
    return { line, area };
  }, [values, yMax, hours.length]);

  const handleLinePointer = (clientX: number, commit: boolean) => {
    const svg = lineSvgRef.current;
    if (!svg || hours.length === 0) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * LINE_W;
    const clamped = Math.max(PAD_L, Math.min(LINE_W - PAD_R, relX));
    const ratio = (clamped - PAD_L) / PLOT_W;
    const idx = Math.round(ratio * Math.max(0, hours.length - 1));
    setHoverIdx(idx);
    if (commit) {
      setSelectedIdx(idx);
      setIsPlaying(false);
    }
  };

  const selectHour = (idx: number) => {
    setSelectedIdx(idx);
    setHoverIdx(null);
    setIsPlaying(false);
  };

  const standardY = getY(meta.standard);
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(yMax * f));

  // Orbit clock geometry
  const ORBIT_SIZE = 320;
  const ORBIT_CX = ORBIT_SIZE / 2;
  const ORBIT_CY = ORBIT_SIZE / 2;
  const INNER_R = 72;
  const MAX_BAR_R = 128;

  return (
    <div className="fc24-root">
      {/* 1. Heading + Full Forecast View button + live data summary */}
      <div className="space-section__head cinematic-stagger fc24-head">
        <div>
          <span className="space-eyebrow">04 · PREDICT WHAT&apos;S COMING</span>
          <h2>24-Hour Atmospheric Forecast</h2>
          {summaryText && typeof summaryText === 'object' ? (
            <p className="fc24-summary">
              <span className="fc24-summary__item">
                <TrendingDown size={14} style={{ color: '#3fd4e8' }} />
                Cleanest hours: <strong>{summaryText.cleanestLabel}</strong> (avg{' '}
                {summaryText.cleanestAvg} µg/m³ predicted)
              </span>
              <span className="fc24-summary__sep" aria-hidden="true">
                ·
              </span>
              <span className="fc24-summary__item">
                <TrendingUp size={14} style={{ color: '#3a8cff' }} />
                Peak time: <strong>{summaryText.peakTime}</strong> ({summaryText.peakVal} µg/m³
                predicted)
              </span>
            </p>
          ) : summaryText ? (
            <p className="fc24-summary">{summaryText}</p>
          ) : (
            <p className="fc24-summary">
              Hourly predicted PM2.5 and PM10 curve for <strong>{locationName}</strong>.
            </p>
          )}
        </div>
        <button
          type="button"
          className="btn-space-outline"
          onClick={onOpenFullForecast}
        >
          <span>Full Forecast View</span>
          <ArrowRight size={14} />
        </button>
      </div>

      {/* Loading / Error / Empty states */}
      {loading && hours.length === 0 ? (
        <div className="fc24-card cinematic-stagger">
          <LoadingSkeleton rows={3} height={92} />
        </div>
      ) : error && hours.length === 0 ? (
        <div className="fc24-card cinematic-stagger">
          <ErrorState message={error} />
        </div>
      ) : hours.length === 0 ? (
        <div className="fc24-card cinematic-stagger">
          <EmptyState
            title="Forecast stream unavailable"
            message={`No 24-hour forecast curve returned for ${locationName}.`}
          />
        </div>
      ) : (
        <>
          {/* 2. Selected Hour Card */}
          <div className="fc24-card fc24-selected-card cinematic-stagger" aria-live="polite">
            <div className="fc24-selected-grid">
              <div className="fc24-metric">
                <span className="fc24-metric__label">SELECTED PREDICTED HOUR</span>
                <strong className="fc24-metric__time">
                  {activeItem ? formatHourDate(activeItem.time) : '—'}
                </strong>
                <span className="fc24-metric__sub">
                  Hour {activeIdx + 1} of {hours.length} · Forecast only
                </span>
              </div>

              <div className="fc24-metric">
                <span className="fc24-metric__label">PREDICTED PM2.5</span>
                <strong className="fc24-metric__num" style={{ color: '#3fd4e8' }}>
                  {activePm25 != null ? activePm25.toFixed(1) : '—'}
                  <span> µg/m³</span>
                </strong>
              </div>

              <div className="fc24-metric">
                <span className="fc24-metric__label">PREDICTED PM10</span>
                <strong className="fc24-metric__num" style={{ color: '#3a8cff' }}>
                  {activePm10 != null ? activePm10.toFixed(1) : '—'}
                  <span> µg/m³</span>
                </strong>
              </div>

              <div className="fc24-metric">
                <span className="fc24-metric__label">PM2.5 CATEGORY (PREDICTED)</span>
                <span
                  className="fc24-cat-pill"
                  style={{
                    color: '#3fd4e8',
                    background: 'rgba(63, 212, 232, 0.12)',
                    borderColor: 'rgba(63, 212, 232, 0.42)',
                  }}
                >
                  <i style={{ background: '#3fd4e8' }} />
                  {activeCategory.label}
                </span>
              </div>
            </div>
          </div>

          {/* 3. Interactive Chart Card */}
          <div className="fc24-card fc24-chart-card cinematic-stagger">
            {/* Toolbar: Views + Pollutant + Play/Pause */}
            <div className="fc24-toolbar">
              <div className="fc24-btn-group" role="group" aria-label="Chart view mode">
                <button
                  type="button"
                  className={`fc24-seg-btn ${view === 'line' ? 'is-active' : ''}`}
                  onClick={() => setView('line')}
                  aria-pressed={view === 'line'}
                >
                  <Activity size={14} />
                  <span>Line</span>
                </button>
                <button
                  type="button"
                  className={`fc24-seg-btn ${view === 'bars' ? 'is-active' : ''}`}
                  onClick={() => setView('bars')}
                  aria-pressed={view === 'bars'}
                >
                  <BarChart3 size={14} />
                  <span>Bars</span>
                </button>
                <button
                  type="button"
                  className={`fc24-seg-btn ${view === 'orbit' ? 'is-active' : ''}`}
                  onClick={() => setView('orbit')}
                  aria-pressed={view === 'orbit'}
                >
                  <Clock size={14} />
                  <span>Orbit clock</span>
                </button>
              </div>

              <div className="fc24-toolbar__right">
                <div className="fc24-btn-group" role="group" aria-label="Select pollutant">
                  <button
                    type="button"
                    className={`fc24-seg-btn ${pollutant === 'pm25' ? 'is-active is-pm25' : ''}`}
                    onClick={() => setPollutant('pm25')}
                    aria-pressed={pollutant === 'pm25'}
                  >
                    PM2.5
                  </button>
                  <button
                    type="button"
                    className={`fc24-seg-btn ${pollutant === 'pm10' ? 'is-active is-pm10' : ''}`}
                    onClick={() => setPollutant('pm10')}
                    aria-pressed={pollutant === 'pm10'}
                  >
                    PM10
                  </button>
                </div>

                <button
                  type="button"
                  className={`fc24-play-btn ${isPlaying ? 'is-playing' : ''}`}
                  onClick={() => setIsPlaying((p) => !p)}
                  aria-label={isPlaying ? 'Pause 24-hour playback' : 'Play 24-hour playback'}
                >
                  {isPlaying ? <Pause size={14} /> : <Play size={14} />}
                  <span>{isPlaying ? 'Pause' : 'Play'}</span>
                </button>
              </div>
            </div>

            {/* Chart Stage */}
            <div className="fc24-stage">
              {view === 'line' && (
                <svg
                  ref={lineSvgRef}
                  viewBox={`0 0 ${LINE_W} ${LINE_H}`}
                  className="fc24-line-svg"
                  role="img"
                  aria-label={`Predicted ${meta.label} 24-hour line forecast for ${locationName}`}
                  onMouseMove={(e) => handleLinePointer(e.clientX, false)}
                  onMouseLeave={() => setHoverIdx(null)}
                  onClick={(e) => handleLinePointer(e.clientX, true)}
                >
                  <defs>
                    <linearGradient id={`fc24Area-${pollutant}`} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={meta.color} stopOpacity="0.34" />
                      <stop offset="85%" stopColor={meta.color} stopOpacity="0.03" />
                      <stop offset="100%" stopColor={meta.color} stopOpacity="0" />
                    </linearGradient>
                    <filter id={`fc24Glow-${pollutant}`} x="-15%" y="-25%" width="130%" height="150%">
                      <feGaussianBlur stdDeviation="3.5" result="blur" />
                      <feMerge>
                        <feMergeNode in="blur" />
                        <feMergeNode in="SourceGraphic" />
                      </feMerge>
                    </filter>
                  </defs>

                  {/* Y-axis gridlines & labels */}
                  {yTicks.map((tick) => {
                    const y = getY(tick);
                    return (
                      <g key={tick}>
                        <line
                          x1={PAD_L}
                          y1={y}
                          x2={LINE_W - PAD_R}
                          y2={y}
                          stroke="rgba(255,255,255,0.06)"
                          strokeWidth="1"
                        />
                        <text
                          x={PAD_L - 10}
                          y={y + 4}
                          textAnchor="end"
                          fill="#8a94a6"
                          fontSize="10.5"
                          fontFamily="var(--font-body)"
                        >
                          {tick}
                        </text>
                      </g>
                    );
                  })}

                  {/* Dashed 24-hour standard reference line */}
                  <line
                    x1={PAD_L}
                    y1={standardY}
                    x2={LINE_W - PAD_R}
                    y2={standardY}
                    stroke={`${meta.color}99`}
                    strokeWidth="1.25"
                    strokeDasharray="5 5"
                  />
                  <text
                    x={LINE_W - PAD_R - 2}
                    y={standardY - 6}
                    textAnchor="end"
                    fill={meta.color}
                    fontSize="10"
                    fontWeight="600"
                    fontFamily="var(--font-body)"
                  >
                    {meta.standardLabel}
                  </text>

                  {/* Area fill */}
                  {linePathData.area && (
                    <path d={linePathData.area} fill={`url(#fc24Area-${pollutant})`} />
                  )}

                  {/* Glowing line */}
                  {linePathData.line && (
                    <path
                      d={linePathData.line}
                      fill="none"
                      stroke={meta.color}
                      strokeWidth="2.6"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                      filter={`url(#fc24Glow-${pollutant})`}
                    />
                  )}

                  {/* Peak callout label */}
                  {peakIdx >= 0 && peakVal != null && (
                    <g>
                      <circle
                        cx={getX(peakIdx)}
                        cy={getY(peakVal)}
                        r="4.5"
                        fill={meta.color}
                        stroke="#10141a"
                        strokeWidth="1.5"
                      />
                      <rect
                        x={Math.max(PAD_L, Math.min(LINE_W - PAD_R - 110, getX(peakIdx) - 55))}
                        y={Math.max(4, getY(peakVal) - 27)}
                        width="110"
                        height="20"
                        rx="5"
                        fill="#171d26"
                        stroke={`${meta.color}88`}
                        strokeWidth="1"
                      />
                      <text
                        x={Math.max(PAD_L + 55, Math.min(LINE_W - PAD_R - 55, getX(peakIdx)))}
                        y={Math.max(17, getY(peakVal) - 13)}
                        textAnchor="middle"
                        fill={meta.color}
                        fontSize="10"
                        fontWeight="600"
                        fontFamily="var(--font-body)"
                      >
                        Peak {peakVal.toFixed(0)} · {formatShortTime(hours[peakIdx].time)}
                      </text>
                    </g>
                  )}

                  {/* Active crosshair & dot */}
                  {values[activeIdx] != null && (
                    <g>
                      <line
                        x1={getX(activeIdx)}
                        y1={PAD_T}
                        x2={getX(activeIdx)}
                        y2={PAD_T + PLOT_H}
                        stroke="rgba(255,255,255,0.28)"
                        strokeWidth="1"
                        strokeDasharray="3 4"
                      />
                      <circle
                        cx={getX(activeIdx)}
                        cy={getY(values[activeIdx]!)}
                        r="9"
                        fill={meta.color}
                        opacity="0.22"
                      />
                      <circle
                        cx={getX(activeIdx)}
                        cy={getY(values[activeIdx]!)}
                        r="5"
                        fill={meta.color}
                        stroke="#10141a"
                        strokeWidth="2"
                      />
                    </g>
                  )}

                  {/* X-axis hour labels */}
                  {hours.map((h, idx) => {
                    if (idx % 3 !== 0 && idx !== hours.length - 1) return null;
                    return (
                      <text
                        key={h.time}
                        x={getX(idx)}
                        y={LINE_H - 12}
                        textAnchor="middle"
                        fill={idx === activeIdx ? '#ffffff' : '#8a94a6'}
                        fontWeight={idx === activeIdx ? '600' : '400'}
                        fontSize="10.5"
                        fontFamily="var(--font-body)"
                      >
                        {formatShortTime(h.time)}
                      </text>
                    );
                  })}
                </svg>
              )}

              {view === 'bars' && (
                <div className="fc24-bars-wrap" role="img" aria-label={`Predicted ${meta.label} 24-hour bar chart`}>
                  <div
                    className="fc24-bars-std"
                    style={{
                      bottom: `${(meta.standard / yMax) * 100}%`,
                      borderTopColor: `${meta.color}99`,
                    }}
                  >
                    <span style={{ color: meta.color }}>{meta.standardLabel}</span>
                  </div>
                  <div className="fc24-bars-grid">
                    {hours.map((h, idx) => {
                      const val = values[idx];
                      const pct = val != null ? Math.max(4, (val / yMax) * 100) : 2;
                      const isActive = idx === activeIdx;

                      return (
                        <button
                          key={h.time}
                          type="button"
                          className={`fc24-bar-col ${isActive ? 'is-active' : ''}`}
                          onMouseEnter={() => setHoverIdx(idx)}
                          onMouseLeave={() => setHoverIdx(null)}
                          onClick={() => selectHour(idx)}
                          aria-label={`${formatShortTime(h.time)}: predicted ${meta.label} ${
                            val != null ? `${val.toFixed(1)} µg/m³` : 'unavailable'
                          }`}
                        >
                          <div className="fc24-bar-track">
                            <span
                              className="fc24-bar-fill"
                              style={{
                                height: `${pct}%`,
                                background: meta.color,
                                opacity: isActive ? 1 : 0.42,
                                boxShadow: isActive ? `0 0 16px ${meta.color}88` : 'none',
                              }}
                            />
                          </div>
                          <span className="fc24-bar-label">
                            {idx % 3 === 0 || isActive ? formatShortTime(h.time) : ''}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {view === 'orbit' && (
                <div className="fc24-orbit-wrap">
                  <svg
                    viewBox={`0 0 ${ORBIT_SIZE} ${ORBIT_SIZE}`}
                    className="fc24-orbit-svg"
                    role="img"
                    aria-label={`Predicted ${meta.label} 24-hour orbit clock`}
                  >
                    {/* Base rings */}
                    <circle
                      cx={ORBIT_CX}
                      cy={ORBIT_CY}
                      r={INNER_R - 6}
                      fill="#0b0f14"
                      stroke="#232a35"
                      strokeWidth="1.2"
                    />
                    <circle
                      cx={ORBIT_CX}
                      cy={ORBIT_CY}
                      r={MAX_BAR_R}
                      fill="none"
                      stroke="rgba(255,255,255,0.06)"
                      strokeDasharray="3 5"
                    />
                    <circle
                      cx={ORBIT_CX}
                      cy={ORBIT_CY}
                      r={INNER_R + ((MAX_BAR_R - INNER_R) * meta.standard) / yMax}
                      fill="none"
                      stroke={`${meta.color}66`}
                      strokeDasharray="4 4"
                      strokeWidth="1"
                    />

                    {/* 24 radial bars */}
                    {hours.map((h, idx) => {
                      const val = values[idx];
                      const angleDeg = (idx / hours.length) * 360 - 90;
                      const rad = (angleDeg * Math.PI) / 180;
                      const norm = val != null ? Math.max(0.08, Math.min(1, val / yMax)) : 0.05;
                      const rOut = INNER_R + norm * (MAX_BAR_R - INNER_R);
                      const x1 = ORBIT_CX + Math.cos(rad) * INNER_R;
                      const y1 = ORBIT_CY + Math.sin(rad) * INNER_R;
                      const x2 = ORBIT_CX + Math.cos(rad) * rOut;
                      const y2 = ORBIT_CY + Math.sin(rad) * rOut;
                      const isActive = idx === activeIdx;

                      const lx = ORBIT_CX + Math.cos(rad) * (MAX_BAR_R + 18);
                      const ly = ORBIT_CY + Math.sin(rad) * (MAX_BAR_R + 18);

                      return (
                        <g
                          key={h.time}
                          style={{ cursor: 'pointer' }}
                          onMouseEnter={() => setHoverIdx(idx)}
                          onMouseLeave={() => setHoverIdx(null)}
                          onClick={() => selectHour(idx)}
                        >
                          <line
                            x1={x1}
                            y1={y1}
                            x2={x2}
                            y2={y2}
                            stroke={meta.color}
                            strokeWidth={isActive ? 10 : 6.5}
                            strokeLinecap="round"
                            opacity={isActive ? 1 : 0.36}
                          />
                          {(idx % 6 === 0 || isActive) && (
                            <text
                              x={lx}
                              y={ly + 3.5}
                              textAnchor="middle"
                              fill={isActive ? '#ffffff' : '#8a94a6'}
                              fontSize={isActive ? '10.5' : '9.5'}
                              fontWeight={isActive ? '700' : '400'}
                              fontFamily="var(--font-body)"
                            >
                              {formatShortTime(h.time)}
                            </text>
                          )}
                        </g>
                      );
                    })}

                    {/* Center readout */}
                    <text
                      x={ORBIT_CX}
                      y={ORBIT_CY - 16}
                      textAnchor="middle"
                      fill="#8a94a6"
                      fontSize="10"
                      fontWeight="600"
                      fontFamily="var(--font-body)"
                    >
                      {activeItem ? formatShortTime(activeItem.time) : '—'} · PREDICTED
                    </text>
                    <text
                      x={ORBIT_CX}
                      y={ORBIT_CY + 14}
                      textAnchor="middle"
                      fill={meta.color}
                      fontSize="28"
                      fontWeight="700"
                      fontFamily="var(--font-body)"
                    >
                      {values[activeIdx] != null ? values[activeIdx]!.toFixed(1) : '—'}
                    </text>
                    <text
                      x={ORBIT_CX}
                      y={ORBIT_CY + 32}
                      textAnchor="middle"
                      fill="#a7afbd"
                      fontSize="10.5"
                      fontFamily="var(--font-body)"
                    >
                      {meta.label} µg/m³
                    </text>
                  </svg>
                </div>
              )}
            </div>

            {/* Hour Slider */}
            <div className="fc24-slider-row">
              <label htmlFor="fc24-hour-slider" className="fc24-slider-label">
                <span>Selected hour</span>
                <strong>{activeItem ? formatShortTime(activeItem.time) : '—'}</strong>
              </label>
              <input
                id="fc24-hour-slider"
                type="range"
                min={0}
                max={Math.max(0, hours.length - 1)}
                step={1}
                value={selectedIdx}
                onChange={(e) => selectHour(Number(e.target.value))}
                className="fc24-range"
                style={{ accentColor: meta.color }}
                aria-label="Select forecast hour"
              />
            </div>

            {/* 24-Block Intensity Heat Strip (uses only PM2.5 / PM10 accent) */}
            <div className="fc24-heatstrip-wrap">
              <div className="fc24-heatstrip" role="group" aria-label={`24-hour ${meta.label} intensity strip`}>
                {hours.map((h, idx) => {
                  const val = values[idx];
                  const ratio = val != null && yMax > 0 ? Math.max(0.18, Math.min(1, val / yMax)) : 0.12;
                  const isActive = idx === activeIdx;
                  return (
                    <button
                      key={`strip-${h.time}`}
                      type="button"
                      className={`fc24-heat-block ${isActive ? 'is-active' : ''}`}
                      style={{
                        background: meta.color,
                        opacity: isActive ? 1 : ratio,
                      }}
                      title={`${formatShortTime(h.time)} · Predicted ${meta.label} ${
                        val != null ? `${val.toFixed(1)} µg/m³` : '—'
                      }`}
                      aria-label={`Hour ${formatShortTime(h.time)}: predicted ${meta.label} ${
                        val != null ? `${val.toFixed(1)} µg/m³` : 'unavailable'
                      }`}
                      aria-pressed={isActive}
                      onMouseEnter={() => setHoverIdx(idx)}
                      onMouseLeave={() => setHoverIdx(null)}
                      onClick={() => selectHour(idx)}
                    />
                  );
                })}
              </div>
              <div className="fc24-heatstrip-meta">
                <span>{formatShortTime(hours[0].time)}</span>
                <span>
                  {maxVal > 0 ? `Max ${meta.label}: ${maxVal.toFixed(1)} µg/m³ (predicted)` : ''}
                  {source ? ` · Source: ${source}` : ''}
                </span>
                <span>{formatShortTime(hours[hours.length - 1].time)}</span>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
