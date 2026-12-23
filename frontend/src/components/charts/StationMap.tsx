import React from 'react';
import type { MonitoringStation } from '../../types/api';

interface StationMapProps {
  centerLat: number;
  centerLon: number;
  centerName: string;
  radiusKm: number;
  stations: MonitoringStation[];
  selectedStationId: string | null;
  onSelectStation: (station: MonitoringStation) => void;
}

export const StationMap: React.FC<StationMapProps> = ({
  centerLat,
  centerLon,
  centerName,
  radiusKm,
  stations,
  selectedStationId,
  onSelectStation,
}) => {
  const width = 560;
  const height = 340;
  const cx = width / 2;
  const cy = height / 2;
  const maxPxRadius = Math.min(width, height) * 0.42;

  const kmPerDegLat = 111.0;
  const kmPerDegLon = Math.max(20.0, 111.0 * Math.cos((centerLat * Math.PI) / 180));
  const scaleKm = Math.max(radiusKm, ...stations.map((s) => s.distance_km), 5);

  const project = (lat: number, lon: number) => {
    const dNorthKm = (lat - centerLat) * kmPerDegLat;
    const dEastKm = (lon - centerLon) * kmPerDegLon;
    const x = cx + (dEastKm / scaleKm) * maxPxRadius;
    const y = cy - (dNorthKm / scaleKm) * maxPxRadius;
    return {
      x: Math.max(20, Math.min(width - 20, x)),
      y: Math.max(20, Math.min(height - 20, y)),
    };
  };

  return (
    <div className="station-map-card">
      <div className="station-map-card__head">
        <div>
          <h4>Geographic Station Distribution</h4>
          <p>
            Centered on {centerName} ({centerLat.toFixed(4)}°N, {centerLon.toFixed(4)}°E) ·
            Radius {radiusKm} km
          </p>
        </div>
        <div className="map-legend">
          <span>
            <i className="dot-live" /> Live
          </span>
          <span>
            <i className="dot-stale" /> Stale
          </span>
          <span>
            <i className="dot-meta" /> Metadata Only
          </span>
        </div>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} className="station-map-svg" role="img" aria-label="Monitoring station map">
        <line x1={cx} y1={16} x2={cx} y2={height - 16} stroke="var(--chart-grid)" strokeDasharray="3 3" />
        <line x1={16} y1={cy} x2={width - 16} y2={cy} stroke="var(--chart-grid)" strokeDasharray="3 3" />

        {[0.5, 1].map((frac) => (
          <g key={frac}>
            <circle
              cx={cx}
              cy={cy}
              r={maxPxRadius * frac}
              fill="none"
              stroke="var(--chart-grid)"
              strokeDasharray="4 4"
            />
            <text
              x={cx + maxPxRadius * frac - 24}
              y={cy - 6}
              fill="var(--text-muted)"
              fontSize="10"
              fontFamily="var(--font-body)"
            >
              {Math.round(scaleKm * frac)} km
            </text>
          </g>
        ))}

        {/* Center user/city marker */}
        <circle cx={cx} cy={cy} r={7} fill="var(--emerald-500)" stroke="#ffffff" strokeWidth={2} />
        <text x={cx + 10} y={cy + 4} fill="var(--text-primary)" fontSize="11" fontWeight="600">
          {centerName}
        </text>

        {stations.map((st) => {
          const pos = project(st.latitude, st.longitude);
          const isSelected = selectedStationId === st.station_id;
          const color =
            st.data_availability_status === 'live_reporting'
              ? '#16a34a'
              : st.data_availability_status === 'stale_measurements'
                ? '#ca8a04'
                : '#64748b';
          return (
            <g
              key={st.station_id}
              style={{ cursor: 'pointer' }}
              onClick={() => onSelectStation(st)}
            >
              <circle
                cx={pos.x}
                cy={pos.y}
                r={isSelected ? 8 : 6}
                fill={color}
                stroke={isSelected ? '#ffffff' : 'var(--surface-card)'}
                strokeWidth={isSelected ? 2.5 : 1.5}
              />
              <title>{`${st.station_name} (${st.distance_km.toFixed(2)} km) · ${st.data_availability_status}`}</title>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
