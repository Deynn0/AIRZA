import React, { useMemo } from 'react';
import { Radio } from 'lucide-react';
import type { MonitoringStation } from '../../types/api';
import { formatTimestamp } from '../../utils/severity';

interface AirshedRadarProps {
  centerLat: number;
  centerLon: number;
  centerName: string;
  stations: MonitoringStation[];
  selectedStationId: string | null;
  onSelectStation: (stationId: string) => void;
  loading?: boolean;
  error?: string | null;
}

const HIGHLIGHT_COLOR = '#a879e8';
const EARTH_RADIUS_KM = 6371.0;
const DEG_TO_RAD = Math.PI / 180;
const RAD_TO_DEG = 180 / Math.PI;

/** Real geodesic distance (km) and forward compass bearing (deg, 0=N, 90=E) */
function computeDistanceAndBearing(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number
): { distanceKm: number; bearingDeg: number } {
  const phi1 = lat1 * DEG_TO_RAD;
  const phi2 = lat2 * DEG_TO_RAD;
  const dPhi = (lat2 - lat1) * DEG_TO_RAD;
  const dLambda = (lon2 - lon1) * DEG_TO_RAD;

  const a =
    Math.sin(dPhi / 2) ** 2 +
    Math.cos(phi1) * Math.cos(phi2) * Math.sin(dLambda / 2) ** 2;
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  const distanceKm = EARTH_RADIUS_KM * c;

  const y = Math.sin(dLambda) * Math.cos(phi2);
  const x =
    Math.cos(phi1) * Math.sin(phi2) -
    Math.sin(phi1) * Math.cos(phi2) * Math.cos(dLambda);
  const bearingDeg = ((Math.atan2(y, x) * RAD_TO_DEG) + 360) % 360;

  return { distanceKm, bearingDeg };
}

function getStationStatusMeta(status: string): {
  label: string;
  color: string;
  kind: 'live' | 'stale' | 'meta';
} {
  if (status === 'live_reporting') {
    return { label: 'Live', color: '#2fbf71', kind: 'live' };
  }
  if (status === 'stale_measurements') {
    return { label: 'Stale', color: '#d99a1e', kind: 'stale' };
  }
  return { label: 'Metadata only', color: '#7b8798', kind: 'meta' };
}

function bearingToCompass(deg: number): string {
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  return dirs[Math.round(deg / 45) % 8];
}

export const AirshedRadar: React.FC<AirshedRadarProps> = ({
  centerLat,
  centerLon,
  centerName,
  stations,
  selectedStationId,
  onSelectStation,
  loading = false,
  error = null,
}) => {
  const SIZE = 420;
  const CX = SIZE / 2;
  const CY = SIZE / 2;
  const OUTER_R = 162;

  const plotted = useMemo(() => {
    const raw = stations.map((st) => {
      const geo = computeDistanceAndBearing(centerLat, centerLon, st.latitude, st.longitude);
      // Use computed geodesic distance if coordinates differ; fall back to backend distance_km
      const dist = Number.isFinite(geo.distanceKm) && geo.distanceKm > 0.001
        ? geo.distanceKm
        : st.distance_km;
      return {
        station: st,
        distanceKm: dist,
        bearingDeg: geo.bearingDeg,
        status: getStationStatusMeta(st.data_availability_status),
      };
    });

    const farthest = raw.reduce((mx, r) => Math.max(mx, r.distanceKm), 0);
    const scaleMax = Math.max(5, Math.ceil((farthest * 1.16) / 5) * 5);

    const nodes = raw.map((r) => {
      // Polar → Cartesian (0° = North = top)
      const rad = (r.bearingDeg - 90) * DEG_TO_RAD;
      const rPx = Math.min(OUTER_R - 6, Math.max(20, (r.distanceKm / scaleMax) * OUTER_R));
      return {
        ...r,
        x: CX + Math.cos(rad) * rPx,
        y: CY + Math.sin(rad) * rPx,
      };
    });

    return { nodes, scaleMax };
  }, [stations, centerLat, centerLon]);

  const activeNode =
    plotted.nodes.find((n) => n.station.station_id === selectedStationId) ??
    plotted.nodes[0] ??
    null;

  const ringFractions = [1 / 3, 2 / 3, 1];
  const shortCenter = centerName.length > 18 ? `${centerName.slice(0, 17)}…` : centerName;

  return (
    <div className="airshed-radar-card" aria-label={`${centerName} airshed radar`}>
      <div className="airshed-radar-head">
        <div>
          <h3>{centerName} airshed</h3>
          <p>Stations placed by distance from you</p>
        </div>
        <span className="airshed-radar-count">
          {stations.length} {stations.length === 1 ? 'station' : 'stations'}
        </span>
      </div>

      {loading && stations.length === 0 ? (
        <div className="airshed-radar-state">
          <div className="airshed-radar-spinner" aria-hidden="true" />
          <p>Loading nearby monitoring stations…</p>
        </div>
      ) : error && stations.length === 0 ? (
        <div className="airshed-radar-state airshed-radar-state--error">
          <p>{error}</p>
        </div>
      ) : (
        <div className="airshed-radar-stage">
          <svg
            viewBox={`0 0 ${SIZE} ${SIZE}`}
            className="airshed-radar-svg"
            role="img"
            aria-label={`Radar plot showing monitoring stations around ${centerName} scaled to ${plotted.scaleMax} km`}
          >
            <defs>
              <linearGradient id="airshedSweepGrad" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="#3fd4e8" stopOpacity="0.28" />
                <stop offset="55%" stopColor="#3fd4e8" stopOpacity="0.06" />
                <stop offset="100%" stopColor="#3fd4e8" stopOpacity="0" />
              </linearGradient>
              <clipPath id="airshedClip">
                <circle cx={CX} cy={CY} r={OUTER_R} />
              </clipPath>
            </defs>

            {/* Crosshair axes */}
            <line
              x1={CX}
              y1={CY - OUTER_R}
              x2={CX}
              y2={CY + OUTER_R}
              stroke="rgba(63, 212, 232, 0.14)"
              strokeWidth="1"
            />
            <line
              x1={CX - OUTER_R}
              y1={CY}
              x2={CX + OUTER_R}
              y2={CY}
              stroke="rgba(63, 212, 232, 0.14)"
              strokeWidth="1"
            />

            {/* Concentric distance rings + km labels */}
            {ringFractions.map((frac, idx) => {
              const r = OUTER_R * frac;
              const km = Math.round(plotted.scaleMax * frac);
              return (
                <g key={idx}>
                  <circle
                    cx={CX}
                    cy={CY}
                    r={r}
                    fill="none"
                    stroke={idx === 2 ? '#163240' : 'rgba(63, 212, 232, 0.18)'}
                    strokeWidth={idx === 2 ? 1.5 : 1}
                    strokeDasharray={idx === 2 ? undefined : '4 5'}
                  />
                  <text
                    x={CX + r - 4}
                    y={CY - 5}
                    textAnchor="end"
                    fill="#8fa4b5"
                    fontSize="9.5"
                    fontFamily="var(--font-body)"
                  >
                    {km} km
                  </text>
                </g>
              );
            })}

            {/* Compass directions */}
            <text x={CX} y={CY - OUTER_R - 10} textAnchor="middle" fill="#8fa4b5" fontSize="10" fontWeight="600" fontFamily="var(--font-body)">N</text>
            <text x={CX} y={CY + OUTER_R + 18} textAnchor="middle" fill="#8fa4b5" fontSize="10" fontWeight="600" fontFamily="var(--font-body)">S</text>
            <text x={CX + OUTER_R + 12} y={CY + 3.5} textAnchor="start" fill="#8fa4b5" fontSize="10" fontWeight="600" fontFamily="var(--font-body)">E</text>
            <text x={CX - OUTER_R - 12} y={CY + 3.5} textAnchor="end" fill="#8fa4b5" fontSize="10" fontWeight="600" fontFamily="var(--font-body)">W</text>

            {/* Decorative rotating cyan sweep (6s) */}
            <g clipPath="url(#airshedClip)">
              <g className="airshed-sweep-arm" style={{ transformOrigin: `${CX}px ${CY}px` }}>
                <path
                  d={`M ${CX} ${CY} L ${CX} ${CY - OUTER_R} A ${OUTER_R} ${OUTER_R} 0 0 1 ${CX + OUTER_R * 0.78} ${CY - OUTER_R * 0.62} Z`}
                  fill="url(#airshedSweepGrad)"
                />
                <line
                  x1={CX}
                  y1={CY}
                  x2={CX}
                  y2={CY - OUTER_R}
                  stroke="#3fd4e8"
                  strokeOpacity="0.45"
                  strokeWidth="1.2"
                />
              </g>
            </g>

            {/* Connector line to currently selected station */}
            {activeNode && (
              <line
                x1={CX}
                y1={CY}
                x2={activeNode.x}
                y2={activeNode.y}
                stroke={HIGHLIGHT_COLOR}
                strokeOpacity="0.72"
                strokeWidth="1.4"
                strokeDasharray="3 4"
              />
            )}

            {/* Center active location dot & label */}
            <g className="airshed-center-node">
              <circle cx={CX} cy={CY} r="9" fill="rgba(63, 212, 232, 0.18)" />
              <circle cx={CX} cy={CY} r="5" fill="#3fd4e8" stroke="#070c13" strokeWidth="1.8" />
              <rect
                x={CX - 54}
                y={CY + 12}
                width="108"
                height="20"
                rx="5"
                fill="rgba(7, 12, 19, 0.9)"
                stroke="#163240"
                strokeWidth="1"
              />
              <text
                x={CX}
                y={CY + 25.5}
                textAnchor="middle"
                fill="#ffffff"
                fontSize="9.5"
                fontWeight="600"
                fontFamily="var(--font-body)"
              >
                {shortCenter}
              </text>
            </g>

            {/* Real monitoring station markers */}
            {plotted.nodes.map((node) => {
              const isSelected = activeNode?.station.station_id === node.station.station_id;
              return (
                <g
                  key={node.station.station_id}
                  className="airshed-station-node"
                  role="button"
                  tabIndex={0}
                  aria-label={`${node.station.station_name}, ${node.station.provider}, ${node.distanceKm.toFixed(1)} km ${bearingToCompass(node.bearingDeg)}, ${node.status.label}`}
                  onMouseEnter={() => onSelectStation(node.station.station_id)}
                  onFocus={() => onSelectStation(node.station.station_id)}
                  onClick={() => onSelectStation(node.station.station_id)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onSelectStation(node.station.station_id);
                    }
                  }}
                >
                  {/* Live pulsing ripple */}
                  {node.status.kind === 'live' && (
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r="10"
                      fill="none"
                      stroke="#2fbf71"
                      strokeWidth="1.4"
                      className="airshed-live-ripple"
                    />
                  )}

                  {/* Selected highlight halo */}
                  {isSelected && (
                    <>
                      <circle
                        cx={node.x}
                        cy={node.y}
                        r="14"
                        fill={HIGHLIGHT_COLOR}
                        fillOpacity="0.22"
                      />
                      <circle
                        cx={node.x}
                        cy={node.y}
                        r="11.5"
                        fill="none"
                        stroke={HIGHLIGHT_COLOR}
                        strokeWidth="1.8"
                      />
                    </>
                  )}

                  {/* Main dot (larger hit target for touch) */}
                  <circle cx={node.x} cy={node.y} r="14" fill="transparent" />
                  <circle
                    cx={node.x}
                    cy={node.y}
                    r={isSelected ? 7.2 : 5.2}
                    fill={isSelected ? HIGHLIGHT_COLOR : node.status.color}
                    stroke={isSelected ? '#ffffff' : '#070c13'}
                    strokeWidth={isSelected ? 1.8 : 1.5}
                  />
                </g>
              );
            })}
          </svg>

          {/* Selected station detail bar (prevents label overlap inside radar) */}
          {activeNode ? (
            <div className="airshed-detail-bar" role="status" aria-live="polite">
              <div className="airshed-detail-bar__head">
                <span className="airshed-detail-name">
                  <Radio size={13} style={{ color: activeNode.status.color, flexShrink: 0 }} />
                  <strong>{activeNode.station.station_name}</strong>
                </span>
                <span
                  className="airshed-detail-status"
                  style={{
                    color: activeNode.status.color,
                    borderColor: `${activeNode.status.color}66`,
                    background: `${activeNode.status.color}18`,
                  }}
                >
                  {activeNode.status.label}
                </span>
              </div>
              <div className="airshed-detail-meta">
                <span>Source: {activeNode.station.provider}</span>
                <span>
                  {activeNode.distanceKm.toFixed(1)} km {bearingToCompass(activeNode.bearingDeg)}
                </span>
                <span>
                  Last reading:{' '}
                  {activeNode.station.latest_measurement_at
                    ? formatTimestamp(activeNode.station.latest_measurement_at)
                    : 'Unavailable'}
                </span>
              </div>
            </div>
          ) : (
            <div className="airshed-detail-bar airshed-detail-bar--empty">
              No monitoring stations found near {centerName}.
            </div>
          )}
        </div>
      )}

      {/* Legend */}
      <div className="airshed-radar-legend">
        <span>
          <i style={{ background: '#3fd4e8' }} /> Active location
        </span>
        <span>
          <i style={{ background: HIGHLIGHT_COLOR }} /> Selected / hovered
        </span>
        <span>
          <i style={{ background: '#2fbf71' }} /> Live
        </span>
        <span>
          <i style={{ background: '#d99a1e' }} /> Stale
        </span>
        <span>
          <i style={{ background: '#7b8798' }} /> Metadata only
        </span>
      </div>
    </div>
  );
};
