import React, { useMemo, useState } from 'react';
import { ArrowRight, Search, RotateCcw } from 'lucide-react';
import { PRESET_CITIES, type CityAirSnapshot } from '../lib/airQualityApi';
import { getAqiCategory } from '../lib/naqi';
import { useAnimatedNumber } from '../hooks/useAnimatedNumber';

interface AirWindowCardProps {
  snapshot: CityAirSnapshot;
  activeCityId: string;
  loading: boolean;
  pinnedHourIdx: number | null;
  onPinHour: (idx: number | null) => void;
  onSelectPresetCity: (cityId: string) => void;
  onOpenSearch: () => void;
  onCalculateExposure: () => void;
  onExplorePollutants: () => void;
}

export const AirWindowCard: React.FC<AirWindowCardProps> = ({
  snapshot,
  activeCityId,
  loading,
  pinnedHourIdx,
  onPinHour,
  onSelectPresetCity,
  onOpenSearch,
  onCalculateExposure,
  onExplorePollutants,
}) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);

  const chartData = useMemo(() => {
    const points = snapshot.hourly.slice(0, 24);
    const width = 300;
    const height = 78;
    const padX = 6;
    const padY = 13;

    if (points.length < 2) {
      return {
        linePath: `M ${padX} ${height / 2} L ${width - padX} ${height / 2}`,
        areaPath: `M ${padX} ${height} L ${padX} ${height / 2} L ${width - padX} ${height / 2} L ${width - padX} ${height} Z`,
        coords: [],
        bestCoord: { x: width * 0.35, y: height * 0.65 },
      };
    }

    const values = points.map((p) => p.pm25);
    const minVal = Math.min(...values);
    const maxVal = Math.max(...values);
    const span = Math.max(maxVal - minVal, 8);

    const coords = points.map((pt, i) => {
      const x = padX + (i / (points.length - 1)) * (width - padX * 2);
      const norm = (pt.pm25 - minVal) / span;
      const y = height - padY - norm * (height - padY * 2);
      return { x, y, pt };
    });

    let linePath = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
    for (let i = 0; i < coords.length - 1; i += 1) {
      const curr = coords[i];
      const next = coords[i + 1];
      const midX = ((curr.x + next.x) / 2).toFixed(1);
      linePath += ` C ${midX} ${curr.y.toFixed(1)}, ${midX} ${next.y.toFixed(1)}, ${next.x.toFixed(1)} ${next.y.toFixed(1)}`;
    }

    const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${height} L ${coords[0].x.toFixed(1)} ${height} Z`;
    const bestCoord = coords[snapshot.bestWindow.index] ?? coords[0];

    return { linePath, areaPath, coords, bestCoord };
  }, [snapshot]);

  const activeIdx = hoveredIdx ?? pinnedHourIdx;
  const activePoint =
    activeIdx !== null && chartData.coords[activeIdx]
      ? chartData.coords[activeIdx]
      : null;

  const targetPm25 = activePoint
    ? activePoint.pt.pm25
    : snapshot.pollutants['PM2.5'] ?? snapshot.bestWindow.pm25;
  const targetAqi = activePoint ? activePoint.pt.aqi : snapshot.naqi.aqi;

  const animPm25 = Math.round(useAnimatedNumber(targetPm25, 380));
  const animAqi = Math.round(useAnimatedNumber(targetAqi, 380));
  const activeCategory = getAqiCategory(targetAqi).category;

  const displayTime = activePoint ? activePoint.pt.label : snapshot.bestWindow.timeLabel;
  const isPreset = PRESET_CITIES.some((c) => c.id === activeCityId);

  const markerCoord = activePoint ?? chartData.bestCoord;
  const markerLabel = activePoint
    ? `${activePoint.pt.label.replace(':00 ', '')}`
    : 'LOW';

  return (
    <aside className="air-card" aria-label="Clean air window forecast">
      <div className="air-card__header">
        <span className="air-card__eyebrow">
          CLEAN AIR WINDOW · {snapshot.city.toUpperCase()}
        </span>
        <div className="air-card__header-right">
          <button
            type="button"
            className="card-search-trigger"
            onClick={onOpenSearch}
            title="Search any city"
            aria-label="Search any city"
          >
            <Search size={12} />
          </button>
          <span
            className={`live-pill ${
              snapshot.source === 'live' && snapshot.dataFreshness !== 'stale'
                ? 'is-live'
                : ''
            }`}
          >
            {loading
              ? 'Syncing'
              : snapshot.dataFreshness === 'stale'
                ? 'Stale'
                : snapshot.source === 'live'
                  ? snapshot.selectedSource === 'ground_station'
                    ? 'Station'
                    : 'Live'
                  : 'Baseline'}
          </span>
        </div>
      </div>

      <div className="air-card__tabs" role="tablist" aria-label="Quick city switch">
        {PRESET_CITIES.map((city) => {
          const active = isPreset ? activeCityId === city.id : false;
          const shortName = city.city === 'New Delhi' ? 'Delhi' : city.city;
          return (
            <button
              key={city.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`air-card__tab ${active ? 'is-active' : ''}`}
              onClick={() => onSelectPresetCity(city.id)}
            >
              {shortName}
            </button>
          );
        })}
      </div>

      <div className="chart-toolbar">
        <span className="chart-hint">
          {pinnedHourIdx !== null
            ? `Pinned ${chartData.coords[pinnedHourIdx]?.pt.label ?? ''}`
            : 'Scrub or click wave to inspect hour'}
        </span>
        {pinnedHourIdx !== null && (
          <button
            type="button"
            className="reset-pin-btn"
            onClick={() => onPinHour(null)}
          >
            <RotateCcw size={10} />
            <span>Best</span>
          </button>
        )}
      </div>

      <div
        className="air-card__chart"
        onMouseLeave={() => {
          setHoveredIdx(null);
          setDragging(false);
        }}
        onMouseUp={() => setDragging(false)}
      >
        <svg viewBox="0 0 300 78" className="air-wave-svg" preserveAspectRatio="none">
          <defs>
            <linearGradient id="airAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="rgba(255,255,255,0.2)" />
              <stop offset="100%" stopColor="rgba(255,255,255,0.02)" />
            </linearGradient>
          </defs>

          <path d={chartData.areaPath} fill="url(#airAreaGrad)" />
          <path
            d={chartData.linePath}
            fill="none"
            stroke="rgba(255, 255, 255, 0.78)"
            strokeWidth="1.5"
          />

          <line
            x1={markerCoord.x}
            y1={4}
            x2={markerCoord.x}
            y2={78}
            stroke="rgba(255, 255, 255, 0.45)"
            strokeWidth="1"
            strokeDasharray="2.5 2.5"
          />

          <text
            x={Math.min(Math.max(markerCoord.x + 6, 10), 252)}
            y={20}
            fill="rgba(255,255,255,0.68)"
            fontSize="7.5"
            letterSpacing="1"
          >
            {markerLabel}
          </text>

          <circle
            cx={markerCoord.x}
            cy={markerCoord.y}
            r="4.2"
            fill="#E6C2C4"
            stroke="#162934"
            strokeWidth="1.3"
          />

          {chartData.coords.map((c, idx) => (
            <rect
              key={idx}
              x={c.x - 6}
              y={0}
              width={12}
              height={78}
              fill="transparent"
              style={{ cursor: 'ew-resize' }}
              onMouseDown={() => {
                setDragging(true);
                onPinHour(idx);
              }}
              onMouseEnter={() => {
                setHoveredIdx(idx);
                if (dragging) onPinHour(idx);
              }}
              onClick={() => onPinHour(idx === pinnedHourIdx ? null : idx)}
            />
          ))}
        </svg>
      </div>

      <div className="air-card__metrics">
        <div>
          <span className="metric-label">
            {activePoint ? 'SELECTED HOUR' : 'BEST WINDOW'}
          </span>
          <span className="metric-value">{displayTime}</span>
        </div>
        <div>
          <span className="metric-label">NAQI</span>
          <span className="metric-value">
            {animAqi} · {activeCategory}
          </span>
        </div>
        <div>
          <span className="metric-label">PM2.5</span>
          <span className="metric-value">{animPm25} µg/m³</span>
        </div>
      </div>

      <p className="air-card__summary">{snapshot.summary}</p>

      <button
        type="button"
        className="air-card__cta"
        onClick={onCalculateExposure}
      >
        {activePoint
          ? `Model exposure at ${displayTime}`
          : 'Calculate my exposure'}
      </button>

      <button
        type="button"
        className="air-card__link"
        onClick={onExplorePollutants}
      >
        <span>Open interactive air workbench</span>
        <ArrowRight size={14} strokeWidth={1.6} />
      </button>
    </aside>
  );
};
