import React, { useMemo, useState } from 'react';

export interface ChartSeriesPoint {
  timestamp: string;
  label: string;
  value: number | null;
  secondary?: string;
}

export interface ChartSeries {
  id: string;
  name: string;
  color: string;
  unit: string;
  points: ChartSeriesPoint[];
}

interface TimeSeriesChartProps {
  title: string;
  yAxisLabel: string;
  series: ChartSeries[];
  height?: number;
  breakGapMs?: number;
  showArea?: boolean;
  subtitle?: string;
}

export const TimeSeriesChart: React.FC<TimeSeriesChartProps> = ({
  title,
  yAxisLabel,
  series,
  height = 240,
  breakGapMs,
  showArea = true,
  subtitle,
}) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const width = 760;
  const padLeft = 48;
  const padRight = 20;
  const padTop = 18;
  const padBottom = 34;

  const geometry = useMemo(() => {
    const allPts = series.flatMap((s) =>
      s.points
        .map((p, idx) => ({
          ...p,
          idx,
          ts: Date.parse(p.timestamp),
        }))
        .filter((p) => p.value !== null && Number.isFinite(p.value))
    );

    if (allPts.length === 0) {
      return {
        paths: [] as Array<{ id: string; color: string; segments: string[]; areas: string[] }>,
        dots: [] as Array<{
          seriesId: string;
          seriesName: string;
          color: string;
          x: number;
          y: number;
          point: ChartSeriesPoint;
          unit: string;
          idx: number;
        }>,
        xTicks: [] as Array<{ x: number; label: string }>,
        yTicks: [0, 50, 100],
        maxY: 100,
      };
    }

    const validTs = allPts.map((p) => p.ts).filter((t) => Number.isFinite(t));
    const minTs = validTs.length ? Math.min(...validTs) : 0;
    const maxTs = validTs.length ? Math.max(minTs + 1, Math.max(...validTs)) : 1;
    const maxVal = Math.max(
      10,
      ...allPts.map((p) => (typeof p.value === 'number' ? p.value : 0))
    );
    const maxY = Math.ceil(maxVal * 1.12);

    const mapX = (ts: number, fallbackIdx: number, total: number) => {
      if (Number.isFinite(ts) && maxTs > minTs) {
        return padLeft + ((ts - minTs) / (maxTs - minTs)) * (width - padLeft - padRight);
      }
      return padLeft + (fallbackIdx / Math.max(1, total - 1)) * (width - padLeft - padRight);
    };

    const mapY = (val: number) =>
      height - padBottom - (val / maxY) * (height - padTop - padBottom);

    const paths: Array<{ id: string; color: string; segments: string[]; areas: string[] }> = [];
    const dots: Array<{
      seriesId: string;
      seriesName: string;
      color: string;
      x: number;
      y: number;
      point: ChartSeriesPoint;
      unit: string;
      idx: number;
    }> = [];

    for (const s of series) {
      const segments: string[] = [];
      const areas: string[] = [];
      let current: Array<{ x: number; y: number; ts: number }> = [];

      s.points.forEach((pt, idx) => {
        if (pt.value === null || !Number.isFinite(pt.value)) {
          if (current.length > 0) {
            segments.push(
              current.map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
            );
            current = [];
          }
          return;
        }
        const ts = Date.parse(pt.timestamp);
        const x = mapX(ts, idx, s.points.length);
        const y = mapY(pt.value);
        dots.push({
          seriesId: s.id,
          seriesName: s.name,
          color: s.color,
          x,
          y,
          point: pt,
          unit: s.unit,
          idx,
        });

        const prev = current[current.length - 1];
        if (
          prev &&
          breakGapMs &&
          Number.isFinite(ts) &&
          Number.isFinite(prev.ts) &&
          ts - prev.ts > breakGapMs
        ) {
          segments.push(
            current.map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
          );
          if (showArea && current.length > 1) {
            const base = height - padBottom;
            areas.push(
              `${current.map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')} L ${current[current.length - 1].x.toFixed(1)} ${base} L ${current[0].x.toFixed(1)} ${base} Z`
            );
          }
          current = [{ x, y, ts }];
        } else {
          current.push({ x, y, ts });
        }
      });

      if (current.length > 0) {
        const lineStr = current
          .map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
          .join(' ');
        segments.push(lineStr);
        if (showArea && current.length > 1) {
          const base = height - padBottom;
          areas.push(
            `${lineStr} L ${current[current.length - 1].x.toFixed(1)} ${base} L ${current[0].x.toFixed(1)} ${base} Z`
          );
        }
      }

      paths.push({ id: s.id, color: s.color, segments, areas });
    }

    const firstSeries = series[0]?.points ?? [];
    const tickCount = Math.min(5, firstSeries.length);
    const xTicks: Array<{ x: number; label: string }> = [];
    if (tickCount > 0) {
      for (let i = 0; i < tickCount; i += 1) {
        const idx = Math.round((i / Math.max(1, tickCount - 1)) * (firstSeries.length - 1));
        const pt = firstSeries[idx];
        if (pt) {
          xTicks.push({
            x: mapX(Date.parse(pt.timestamp), idx, firstSeries.length),
            label: pt.label,
          });
        }
      }
    }

    const yTicks = [0, Math.round(maxY / 2), maxY];
    return { paths, dots, xTicks, yTicks, maxY };
  }, [series, height, breakGapMs, showArea]);

  const hoveredDot = hoveredIdx !== null ? geometry.dots[hoveredIdx] : null;

  return (
    <div className="chart-card">
      <div className="chart-card__head">
        <div>
          <h4 className="chart-card__title">{title}</h4>
          {subtitle && <p className="chart-card__sub">{subtitle}</p>}
        </div>
        <div className="chart-legend">
          {series.map((s) => (
            <span key={s.id} className="chart-legend__item">
              <i style={{ backgroundColor: s.color }} />
              <span>
                {s.name} ({s.unit})
              </span>
            </span>
          ))}
        </div>
      </div>

      <div className="chart-svg-wrap">
        <svg viewBox={`0 0 ${width} ${height}`} className="chart-svg" role="img" aria-label={title}>
          {geometry.yTicks.map((tick) => {
            const y =
              height - padBottom - (tick / Math.max(1, geometry.maxY)) * (height - padTop - padBottom);
            return (
              <g key={tick}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="var(--chart-grid)"
                  strokeDasharray={tick === 0 ? undefined : '4 4'}
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="var(--text-muted)"
                  fontSize="10"
                  fontFamily="var(--font-body)"
                >
                  {tick}
                </text>
              </g>
            );
          })}

          <text
            x={14}
            y={height / 2}
            fill="var(--text-muted)"
            fontSize="10"
            transform={`rotate(-90 14 ${height / 2})`}
            textAnchor="middle"
          >
            {yAxisLabel}
          </text>

          {geometry.xTicks.map((tick, idx) => (
            <text
              key={`${tick.label}-${idx}`}
              x={tick.x}
              y={height - 10}
              textAnchor="middle"
              fill="var(--text-muted)"
              fontSize="10"
              fontFamily="var(--font-body)"
            >
              {tick.label}
            </text>
          ))}

          {geometry.paths.map((p) => (
            <g key={p.id}>
              {p.areas.map((a, idx) => (
                <path key={idx} d={a} fill={p.color} fillOpacity={0.12} />
              ))}
              {p.segments.map((d, idx) => (
                <path
                  key={idx}
                  d={d}
                  fill="none"
                  stroke={p.color}
                  strokeWidth={2.2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              ))}
            </g>
          ))}

          {geometry.dots.map((dot, idx) => (
            <circle
              key={`${dot.seriesId}-${idx}`}
              cx={dot.x}
              cy={dot.y}
              r={hoveredIdx === idx ? 5 : geometry.dots.length > 60 ? 2.2 : 3.4}
              fill={dot.color}
              stroke="var(--surface-card)"
              strokeWidth={1.2}
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
            />
          ))}
        </svg>

        {hoveredDot && (
          <div className="chart-tooltip">
            <strong>{hoveredDot.seriesName}</strong>
            <span>
              {hoveredDot.point.value} {hoveredDot.unit}
            </span>
            <small>
              {hoveredDot.point.label}
              {hoveredDot.point.secondary ? ` · ${hoveredDot.point.secondary}` : ''}
            </small>
          </div>
        )}
      </div>
    </div>
  );
};
