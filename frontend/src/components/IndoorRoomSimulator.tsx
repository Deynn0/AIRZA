import React, { useMemo, useState } from 'react';
import { Wind, Fan, Lock, Sparkles } from 'lucide-react';
import type { CityAirSnapshot } from '../lib/airQualityApi';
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
  const [windowsOpen, setWindowsOpen] = useState<boolean>(outdoorPm25 <= 55);
  const [purifierId, setPurifierId] = useState<string>(outdoorPm25 > 65 ? 'auto' : 'off');
  const [roomSqFt, setRoomSqFt] = useState<number>(180);

  const purifier = PURIFIER_MODES.find((p) => p.id === purifierId) ?? PURIFIER_MODES[0];

  const simulation = useMemo(() => {
    const ceilingFt = 9.5;
    const roomVolumeM3 = roomSqFt * ceilingFt * 0.0283168;
    const achPurifier = purifier.cadr / Math.max(roomVolumeM3, 12);
    const achVent = windowsOpen ? 2.4 : 0.35;
    const infiltrationFactor = windowsOpen ? 0.92 : 0.55;
    const depositionRate = 0.25;

    const totalLossRate = achVent + achPurifier + depositionRate;
    const steadyState =
      (outdoorPm25 * achVent * infiltrationFactor) / Math.max(totalLossRate, 0.2);

    const startIndoor = Math.max(8, outdoorPm25 * 0.78);
    const points: Array<{ min: number; pm25: number }> = [];

    for (let m = 0; m <= 60; m += 5) {
      const tHours = m / 60;
      const val =
        steadyState + (startIndoor - steadyState) * Math.exp(-totalLossRate * tHours);
      points.push({ min: m, pm25: Number(val.toFixed(1)) });
    }

    const finalPm25 = points[points.length - 1].pm25;
    const meetsTarget = finalPm25 <= profile.safePm25Target;

    return { points, finalPm25, meetsTarget };
  }, [outdoorPm25, windowsOpen, purifier.cadr, roomSqFt, profile.safePm25Target]);

  const svgPaths = useMemo(() => {
    const w = 360;
    const h = 110;
    const padX = 10;
    const padY = 14;
    const maxVal = Math.max(outdoorPm25, profile.safePm25Target, 40) * 1.08;

    const toCoord = (idx: number, val: number) => {
      const x = padX + (idx / (simulation.points.length - 1)) * (w - padX * 2);
      const y = h - padY - (Math.min(val, maxVal) / maxVal) * (h - padY * 2);
      return { x, y };
    };

    const coords = simulation.points.map((pt, i) => toCoord(i, pt.pm25));
    let line = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
    for (let i = 1; i < coords.length; i += 1) {
      line += ` L ${coords[i].x.toFixed(1)} ${coords[i].y.toFixed(1)}`;
    }
    const area = `${line} L ${coords[coords.length - 1].x.toFixed(1)} ${h} L ${coords[0].x.toFixed(1)} ${h} Z`;
    const targetY =
      h - padY - (Math.min(profile.safePm25Target, maxVal) / maxVal) * (h - padY * 2);

    return { line, area, coords, targetY };
  }, [simulation.points, outdoorPm25, profile.safePm25Target]);

  const applyPreset = (openWin: boolean, purId: string, sqFt: number) => {
    setWindowsOpen(openWin);
    setPurifierId(purId);
    setRoomSqFt(sqFt);
  };

  const roomSizeLabel =
    roomSqFt <= 140 ? 'Small Bedroom' : roomSqFt <= 240 ? 'Standard Bedroom' : 'Living Room';

  const recommendedAction =
    outdoorPm25 <= profile.safePm25Target
      ? `Outside air (${outdoorPm25} µg/m³) is cleaner than your limit — opening windows brings in fresh air naturally.`
      : `Outside air (${outdoorPm25} µg/m³) has too much fine dust. Keeping windows closed and running a purifier drops room dust to ${simulation.finalPm25} µg/m³ in 1 hour.`;

  return (
    <div className="room-sim">
      <div className="room-sim__header">
        <div>
          <p className="eyebrow-line">TEST YOUR ROOM IN {snapshot.city.toUpperCase()}</p>
          <h3 className="room-sim__title">
            Should I open windows{' '}
            <span className="text-blush">or run a purifier?</span>
          </h3>
        </div>
        <div className={`room-verdict ${simulation.meetsTarget ? 'is-safe' : 'is-warn'}`}>
          {simulation.meetsTarget ? 'Safe Room Air' : 'Needs Filtration'}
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
          onClick={() => applyPreset(true, 'off', 180)}
        >
          Open Windows (No Purifier)
        </button>
        <button
          type="button"
          className="example-preset-btn"
          onClick={() => applyPreset(false, 'quiet', 160)}
        >
          Sleep Mode (Sealed + Quiet)
        </button>
        <button
          type="button"
          className="example-preset-btn"
          onClick={() => applyPreset(false, 'turbo', 200)}
        >
          Fast Clean (Sealed + Turbo)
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
            <span className="room-label">Air Purifier Fan Speed</span>
            <div className="purifier-pills">
              {PURIFIER_MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`purifier-pill ${purifierId === m.id ? 'is-active' : ''}`}
                  onClick={() => setPurifierId(m.id)}
                >
                  <Fan size={12} />
                  <span>{m.label}</span>
                </button>
              ))}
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
        </div>

        <div className="room-chart-panel">
          <div className="room-chart-top">
            <span>Room Dust After 60 Minutes</span>
            <strong>
              {simulation.finalPm25} µg/m³{' '}
              <small>(vs {outdoorPm25} outside)</small>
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

          <p className="room-advice">{recommendedAction}</p>
        </div>
      </div>

      <AirExplainerDemo
        mode="room"
        snapshot={snapshot}
        windowsOpen={windowsOpen}
        purifierActive={purifierId !== 'off'}
      />
    </div>
  );
};
