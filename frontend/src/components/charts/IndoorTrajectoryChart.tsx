import React, { useMemo, useState } from 'react';

interface TrajectoryPoint {
  minute: number;
  pm25: number;
  pm10: number;
  aqi: number;
}

interface IndoorTrajectoryChartProps {
  noPurifierTimeline: TrajectoryPoint[];
  withPurifierTimeline: TrajectoryPoint[];
  safeTarget: number;
  hasPurifier: boolean;
  height?: number;
}

export const IndoorTrajectoryChart: React.FC<IndoorTrajectoryChartProps> = ({
  noPurifierTimeline,
  withPurifierTimeline,
  safeTarget,
  hasPurifier,
  height = 250,
}) => {
  const [hoveredMin, setHoveredMin] = useState<number | null>(null);

  const width = 760;
  const padLeft = 48;
  const padRight = 20;
  const padTop = 20;
  const padBottom = 34;

  const geometry = useMemo(() => {
    const allPts = [...noPurifierTimeline, ...withPurifierTimeline];
    const maxMin = Math.max(60, ...allPts.map((p) => p.minute));
    const maxVal = Math.max(safeTarget * 1.2, 20, ...allPts.map((p) => p.pm25));
    const maxY = Math.ceil(maxVal * 1.12);

    const mapX = (minute: number) =>
      padLeft + (minute / Math.max(1, maxMin)) * (width - padLeft - padRight);
    const mapY = (val: number) =>
      height - padBottom - (val / maxY) * (height - padTop - padBottom);

    const buildPath = (pts: TrajectoryPoint[]) =>
      pts
        .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${mapX(p.minute).toFixed(1)} ${mapY(p.pm25).toFixed(1)}`)
        .join(' ');

    const yTicks = [0, Math.round(maxY * 0.33), Math.round(maxY * 0.66), maxY];
    const xTicks = [0, Math.round(maxMin * 0.25), Math.round(maxMin * 0.5), Math.round(maxMin * 0.75), maxMin];

    return {
      maxMin,
      maxY,
      mapX,
      mapY,
      baselinePath: buildPath(noPurifierTimeline),
      purifierPath: buildPath(withPurifierTimeline),
      targetY: mapY(safeTarget),
      yTicks,
      xTicks,
    };
  }, [noPurifierTimeline, withPurifierTimeline, safeTarget, height]);

  const activeBaseline = hoveredMin !== null
    ? noPurifierTimeline.find((p) => p.minute === hoveredMin)
    : null;
  const activePurifier = hoveredMin !== null
    ? withPurifierTimeline.find((p) => p.minute === hoveredMin)
    : null;

  return (
    <div className="chart-card">
      <div className="chart-card__head">
        <div>
          <h3 className="chart-card__title">Indoor PM2.5 Decay Trajectory</h3>
          <p className="chart-card__sub">
            {hasPurifier
              ? 'Comparing baseline (no purifier) vs active HEPA filtration'
              : 'Baseline indoor PM2.5 trajectory without purifier'}
          </p>
        </div>
        <div className="chart-legend" style={{ display: 'flex', gap: 14, fontSize: 12 }}>
          <span style={{ color: '#f97316' }}>● No purifier</span>
          {hasPurifier && <span style={{ color: '#22c55e' }}>● With purifier</span>}
          <span style={{ color: '#38bdf8' }}>--- Target ({safeTarget} µg/m³)</span>
        </div>
      </div>

      <div className="chart-svg-wrap">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="chart-svg"
          role="img"
          aria-label="Indoor PM2.5 trajectory chart"
          onMouseLeave={() => setHoveredMin(null)}
        >
          {geometry.yTicks.map((tick) => {
            const y = geometry.mapY(tick);
            return (
              <g key={tick}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="rgba(148, 163, 184, 0.16)"
                  strokeDasharray="3 4"
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  fontSize="11"
                  fill="var(--text-muted, #94a3b8)"
                >
                  {tick}
                </text>
              </g>
            );
          })}

          {geometry.xTicks.map((min) => (
            <text
              key={min}
              x={geometry.mapX(min)}
              y={height - 10}
              textAnchor="middle"
              fontSize="11"
              fill="var(--text-muted, #94a3b8)"
            >
              {min}m
            </text>
          ))}

          {/* Safe target threshold */}
          <line
            x1={padLeft}
            y1={geometry.targetY}
            x2={width - padRight}
            y2={geometry.targetY}
            stroke="#38bdf8"
            strokeWidth={1.5}
            strokeDasharray="6 4"
          />

          {/* Baseline line */}
          {geometry.baselinePath && (
            <path
              d={geometry.baselinePath}
              fill="none"
              stroke="#f97316"
              strokeWidth={2.2}
              strokeDasharray={hasPurifier ? '5 4' : undefined}
              strokeLinecap="round"
            />
          )}

          {/* Purifier line */}
          {hasPurifier && geometry.purifierPath && (
            <path
              d={geometry.purifierPath}
              fill="none"
              stroke="#22c55e"
              strokeWidth={2.8}
              strokeLinecap="round"
            />
          )}

          {/* Interactive hover targets */}
          {(hasPurifier ? withPurifierTimeline : noPurifierTimeline).map((pt) => (
            <circle
              key={pt.minute}
              cx={geometry.mapX(pt.minute)}
              cy={geometry.mapY(pt.pm25)}
              r={hoveredMin === pt.minute ? 5 : 3}
              fill={hasPurifier ? '#22c55e' : '#f97316'}
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => setHoveredMin(pt.minute)}
            />
          ))}
        </svg>

        {hoveredMin !== null && (activeBaseline || activePurifier) && (
          <div className="chart-tooltip" style={{ marginTop: 8 }}>
            <strong>Minute {hoveredMin}</strong>
            {activeBaseline && ` • No purifier: ${activeBaseline.pm25.toFixed(1)} µg/m³`}
            {hasPurifier && activePurifier && ` • With purifier: ${activePurifier.pm25.toFixed(1)} µg/m³`}
          </div>
        )}
      </div>
    </div>
  );
};
