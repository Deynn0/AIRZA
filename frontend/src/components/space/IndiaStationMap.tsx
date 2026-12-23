import React, { useMemo, useState } from 'react';
import { Radio } from 'lucide-react';
import type { MonitoringStation } from '../../types/api';

interface IndiaStationMapProps {
  centerLat: number;
  centerLon: number;
  centerName: string;
  stations: MonitoringStation[];
  onSelectStation?: (station: MonitoringStation) => void;
}

// Simplified accurate geographical polygon of India (lon, lat pairs)
const INDIA_OUTLINE_LONLAT: Array<[number, number]> = [
  [74.2, 34.4],
  [75.4, 34.8],
  [76.8, 34.6],
  [78.2, 34.1],
  [78.8, 33.0],
  [78.4, 31.6],
  [79.9, 30.8],
  [81.0, 30.2],
  [80.2, 29.0],
  [82.1, 28.1],
  [84.4, 27.6],
  [86.9, 26.8],
  [88.2, 27.9],
  [88.9, 27.2],
  [89.8, 26.7],
  [91.8, 27.0],
  [93.2, 27.8],
  [95.4, 28.8],
  [96.6, 28.2],
  [97.1, 27.2],
  [95.8, 26.8],
  [94.9, 25.4],
  [94.1, 23.9],
  [93.2, 22.1],
  [92.5, 22.0],
  [92.0, 23.7],
  [91.2, 24.1],
  [91.8, 25.1],
  [90.2, 25.2],
  [89.0, 25.8],
  [88.8, 24.4],
  [88.9, 22.4],
  [88.2, 21.6],
  [87.1, 21.6],
  [86.5, 20.4],
  [85.0, 19.3],
  [83.3, 17.7],
  [82.2, 16.6],
  [80.4, 15.8],
  [80.1, 14.2],
  [80.3, 13.0],
  [79.8, 11.4],
  [79.7, 10.2],
  [79.0, 9.2],
  [77.9, 8.2],
  [77.5, 8.1],
  [76.8, 8.6],
  [76.2, 10.0],
  [75.4, 11.8],
  [74.7, 13.5],
  [74.1, 15.3],
  [73.3, 16.9],
  [72.8, 19.0],
  [72.8, 20.8],
  [72.6, 21.6],
  [71.6, 20.9],
  [69.8, 21.5],
  [69.0, 22.4],
  [68.4, 23.6],
  [69.7, 24.1],
  [70.9, 24.5],
  [70.3, 25.6],
  [69.6, 26.8],
  [70.6, 27.9],
  [72.4, 28.6],
  [73.8, 29.8],
  [74.4, 31.1],
  [74.8, 32.3],
  [73.9, 33.4],
];

// Projection bounds covering mainland India
const LON_MIN = 66.5;
const LON_MAX = 98.5;
const LAT_MIN = 6.5;
const LAT_MAX = 36.5;
const SVG_W = 580;
const SVG_H = 560;

function projectIndia(lon: number, lat: number): { x: number; y: number } {
  const x = ((lon - LON_MIN) / (LON_MAX - LON_MIN)) * (SVG_W - 60) + 30;
  const y = ((LAT_MAX - lat) / (LAT_MAX - LAT_MIN)) * (SVG_H - 52) + 26;
  return { x, y };
}

// Reference geographic city labels (purely spatial anchors, no fabricated AQI data)
const REFERENCE_CITIES: Array<{ name: string; lat: number; lon: number }> = [
  { name: 'Delhi', lat: 28.61, lon: 77.21 },
  { name: 'Ahmedabad', lat: 23.02, lon: 72.57 },
  { name: 'Mumbai', lat: 19.08, lon: 72.88 },
  { name: 'Bengaluru', lat: 12.97, lon: 77.59 },
  { name: 'Hyderabad', lat: 17.39, lon: 78.49 },
  { name: 'Chennai', lat: 13.08, lon: 80.27 },
  { name: 'Kolkata', lat: 22.57, lon: 88.36 },
  { name: 'Jaipur', lat: 26.91, lon: 75.79 },
  { name: 'Guwahati', lat: 26.14, lon: 91.74 },
];

export const IndiaStationMap: React.FC<IndiaStationMapProps> = ({
  centerLat,
  centerLon,
  centerName,
  stations,
  onSelectStation,
}) => {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  const indiaPath = useMemo(() => {
    return (
      INDIA_OUTLINE_LONLAT.map(([lon, lat], i) => {
        const { x, y } = projectIndia(lon, lat);
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(' ') + ' Z'
    );
  }, []);

  const activePoint = useMemo(() => {
    const clampedLon = Math.max(LON_MIN + 1, Math.min(LON_MAX - 1, centerLon));
    const clampedLat = Math.max(LAT_MIN + 1, Math.min(LAT_MAX - 1, centerLat));
    return projectIndia(clampedLon, clampedLat);
  }, [centerLat, centerLon]);

  // Spread close-by stations gently around active point for visual clarity on the national view
  const stationNodes = useMemo(() => {
    return stations.map((st, idx) => {
      const base = projectIndia(st.longitude, st.latitude);
      const distFromActive = Math.hypot(base.x - activePoint.x, base.y - activePoint.y);
      let x = base.x;
      let y = base.y;
      if (distFromActive < 18) {
        const angle = (idx / Math.max(stations.length, 1)) * Math.PI * 2 - Math.PI / 2;
        const spread = 24 + (idx % 2) * 14;
        x = activePoint.x + Math.cos(angle) * spread;
        y = activePoint.y + Math.sin(angle) * spread;
      }
      return { station: st, x, y };
    });
  }, [stations, activePoint]);

  const hoveredStation = stationNodes.find((n) => n.station.station_id === hoveredId) ?? null;

  const graticuleLats = [10, 15, 20, 25, 30, 35];
  const graticuleLons = [70, 75, 80, 85, 90, 95];

  return (
    <div className="india-map-shell">
      <div className="india-map-ambient-glow" aria-hidden="true" />

      <svg
        viewBox={`0 0 ${SVG_W} ${SVG_H}`}
        className="india-map-svg"
        role="img"
        aria-label={`Geographical monitoring station distribution map of India centered on ${centerName}`}
      >
        <defs>
          <radialGradient id="indiaFillGrad" cx="45%" cy="42%" r="60%">
            <stop offset="0%" stopColor="rgba(57, 139, 255, 0.2)" />
            <stop offset="55%" stopColor="rgba(16, 26, 44, 0.55)" />
            <stop offset="100%" stopColor="rgba(6, 10, 18, 0.72)" />
          </radialGradient>
          <filter id="markerGlowCyan" x="-80%" y="-80%" width="260%" height="260%">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <filter id="markerGlowLive" x="-80%" y="-80%" width="260%" height="260%">
            <feGaussianBlur stdDeviation="3.5" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Subtle latitude / longitude graticule */}
        <g opacity="0.22">
          {graticuleLats.map((lat) => {
            const p1 = projectIndia(LON_MIN, lat);
            const p2 = projectIndia(LON_MAX, lat);
            return (
              <g key={`lat-${lat}`}>
                <line
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  stroke="rgba(66, 214, 232, 0.35)"
                  strokeWidth="0.7"
                  strokeDasharray="3 6"
                />
                <text
                  x={10}
                  y={p1.y + 3}
                  fill="rgba(167, 175, 189, 0.7)"
                  fontSize="9"
                  fontFamily="var(--font-body)"
                >
                  {lat}°N
                </text>
              </g>
            );
          })}
          {graticuleLons.map((lon) => {
            const p1 = projectIndia(lon, LAT_MIN);
            const p2 = projectIndia(lon, LAT_MAX);
            return (
              <g key={`lon-${lon}`}>
                <line
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  stroke="rgba(66, 214, 232, 0.25)"
                  strokeWidth="0.7"
                  strokeDasharray="3 6"
                />
                <text
                  x={p1.x - 10}
                  y={SVG_H - 8}
                  fill="rgba(167, 175, 189, 0.7)"
                  fontSize="9"
                  fontFamily="var(--font-body)"
                >
                  {lon}°E
                </text>
              </g>
            );
          })}
        </g>

        {/* Outer orbital scan ring around active region */}
        <circle
          cx={activePoint.x}
          cy={activePoint.y}
          r={88}
          fill="none"
          stroke="rgba(66, 214, 232, 0.14)"
          strokeWidth="1"
          strokeDasharray="4 6"
        />
        <circle
          cx={activePoint.x}
          cy={activePoint.y}
          r={48}
          fill="none"
          stroke="rgba(57, 139, 255, 0.26)"
          strokeWidth="1"
        />

        {/* India landmass outline */}
        <path
          d={indiaPath}
          fill="url(#indiaFillGrad)"
          stroke="rgba(66, 214, 232, 0.65)"
          strokeWidth="1.5"
          strokeLinejoin="round"
          className="india-map-outline"
        />

        {/* Reference cities as subtle spatial anchors */}
        {REFERENCE_CITIES.map((city) => {
          const pt = projectIndia(city.lon, city.lat);
          return (
            <g key={city.name} opacity="0.65">
              <circle cx={pt.x} cy={pt.y} r={2} fill="rgba(213, 220, 230, 0.65)" />
              <text
                x={pt.x + 6}
                y={pt.y + 3}
                fill="rgba(213, 220, 230, 0.68)"
                fontSize="9.5"
                fontFamily="var(--font-body)"
              >
                {city.name}
              </text>
            </g>
          );
        })}

        {/* Telemetry links from active location to discovered stations */}
        {stationNodes.map(({ station, x, y }) => (
          <line
            key={`link-${station.station_id}`}
            x1={activePoint.x}
            y1={activePoint.y}
            x2={x}
            y2={y}
            stroke="rgba(66, 214, 232, 0.35)"
            strokeWidth="0.9"
            strokeDasharray="2 3"
          />
        ))}

        {/* Real glowing monitoring station markers */}
        {stationNodes.map(({ station, x, y }) => {
          const isLive = station.data_availability_status === 'live_reporting';
          const isStale = station.data_availability_status === 'stale_measurements';
          const fill = isLive ? '#35c98a' : isStale ? '#f6c453' : '#64748b';
          const isHovered = hoveredId === station.station_id;

          return (
            <g
              key={station.station_id}
              className="india-station-marker"
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => setHoveredId(station.station_id)}
              onMouseLeave={() => setHoveredId(null)}
              onClick={() => onSelectStation?.(station)}
            >
              <circle
                cx={x}
                cy={y}
                r={isHovered ? 13 : 10}
                fill={fill}
                opacity={isHovered ? 0.32 : 0.18}
              />
              <circle
                cx={x}
                cy={y}
                r={isHovered ? 6 : 4.6}
                fill={fill}
                stroke="#050608"
                strokeWidth="1.2"
                filter="url(#markerGlowLive)"
              />
            </g>
          );
        })}

        {/* Active selected location beacon */}
        <g className="india-active-beacon">
          <circle
            cx={activePoint.x}
            cy={activePoint.y}
            r={16}
            fill="none"
            stroke="#42d6e8"
            strokeWidth="1.2"
            className="india-beacon-ring"
          />
          <circle
            cx={activePoint.x}
            cy={activePoint.y}
            r={6.5}
            fill="#42d6e8"
            stroke="#050608"
            strokeWidth="1.8"
            filter="url(#markerGlowCyan)"
          />
          <rect
            x={Math.min(SVG_W - 148, activePoint.x + 12)}
            y={Math.max(12, activePoint.y - 24)}
            rx={6}
            ry={6}
            width={136}
            height={28}
            fill="rgba(5, 8, 14, 0.9)"
            stroke="rgba(66, 214, 232, 0.45)"
            strokeWidth="1"
          />
          <text
            x={Math.min(SVG_W - 140, activePoint.x + 20)}
            y={Math.max(29, activePoint.y - 7)}
            fill="#ffffff"
            fontSize="10.5"
            fontWeight="600"
            fontFamily="var(--font-body)"
          >
            {centerName.length > 17 ? `${centerName.slice(0, 16)}…` : centerName}
          </text>
        </g>
      </svg>

      {hoveredStation && (
        <div className="india-map-tooltip" role="status">
          <div className="india-map-tooltip__head">
            <Radio size={12} />
            <strong>{hoveredStation.station.station_name}</strong>
          </div>
          <span>
            {hoveredStation.station.provider} · {hoveredStation.station.distance_km.toFixed(2)} km
          </span>
          <small>{hoveredStation.station.data_availability_status.replace(/_/g, ' ')}</small>
        </div>
      )}

      <div className="india-map-legend">
        <span>
          <i className="dot-active-loc" /> Active Location
        </span>
        <span>
          <i className="dot-live" /> Live Station
        </span>
        <span>
          <i className="dot-stale" /> Stale
        </span>
        <span>
          <i className="dot-meta" /> Metadata
        </span>
      </div>
    </div>
  );
};
