import React, { useEffect, useRef, useState } from 'react';
import { Play, Pause } from 'lucide-react';
import type { CityAirSnapshot } from '../lib/airQualityApi';

export type ExplainerMode = 'pollutants' | 'timing' | 'room';

interface AirExplainerDemoProps {
  mode: ExplainerMode;
  snapshot: CityAirSnapshot;
  windowsOpen?: boolean;
  purifierActive?: boolean;
}

export const AirExplainerDemo: React.FC<AirExplainerDemoProps> = ({
  mode,
  snapshot,
  windowsOpen = false,
  purifierActive = true,
}) => {
  const [playing, setPlaying] = useState(true);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const pm25 = snapshot.pollutants['PM2.5'] ?? 45;
  const peakHr = snapshot.hourly.reduce(
    (max, h) => (h.pm25 > max.pm25 ? h : max),
    snapshot.hourly[0] ?? { label: '9:00 pm', pm25: Math.round(pm25 * 1.35) }
  );

  const copyByMode: Record<
    ExplainerMode,
    { badge: string; title: string; caption: string; example: string }
  > = {
    pollutants: {
      badge: 'HOW POLLUTANTS ENTER',
      title: 'Why PM2.5 matters most',
      caption:
        'Coarse dust (PM10) mostly stops in your nose & throat. Fine PM2.5 is 30× thinner than hair and slips straight into deep lung tissue.',
      example: `Example in ${snapshot.city}: Current PM2.5 is ${pm25} µg/m³ (${snapshot.naqi.category}).`,
    },
    timing: {
      badge: 'HOW TIMING CHANGES AIR',
      title: 'Why air clears & traps by hour',
      caption:
        'Cool night air traps exhaust near the ground. Morning and afternoon breezes lift and disperse smoke, opening cleaner outdoor windows.',
      example: `Example: Stepping out around ${snapshot.bestWindow.timeLabel} (${snapshot.bestWindow.pm25} µg/m³) avoids ${peakHr.label}'s peak (${peakHr.pm25} µg/m³).`,
    },
    room: {
      badge: 'LIVE ROOM AIRFLOW',
      title: windowsOpen
        ? 'Windows open: outside dust enters'
        : purifierActive
          ? 'Sealed + HEPA: room dust gets trapped'
          : 'Sealed room: dust settles slowly',
      caption: windowsOpen
        ? 'When windows are open, outside air continuously mixes into your room—great on clean days, smoky on high-AQI days.'
        : purifierActive
          ? 'Closing windows blocks fresh outdoor smoke while your HEPA fan pulls indoor air through a fine mesh filter.'
          : 'Closing windows blocks most outdoor dust, though existing indoor dust takes longer to settle without a purifier.',
      example: windowsOpen
        ? `Outside air in ${snapshot.city} is ${pm25} µg/m³ right now.`
        : `Sealed room blocks outside spikes (${pm25} µg/m³)${purifierActive ? ' while HEPA actively cleans inside.' : '.'}`,
    },
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    let rafId = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = 400;
    const h = 165;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const motes = Array.from({ length: 34 }, (_, i) => ({
      x: (i * 37) % w,
      y: (i * 53) % h,
      speed: 0.5 + (i % 5) * 0.28,
      isFine: i % 4 !== 0,
    }));

    let tick = 0;

    const draw = () => {
      if (playing) tick += 0.03;
      ctx.clearRect(0, 0, w, h);

      ctx.strokeStyle = 'rgba(255,255,255,0.05)';
      ctx.lineWidth = 1;
      for (let gx = 40; gx < w; gx += 40) {
        ctx.beginPath();
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, h);
        ctx.stroke();
      }

      if (mode === 'pollutants') {
        // Human hair bar
        ctx.fillStyle = 'rgba(255,255,255,0.14)';
        ctx.fillRect(26, 20, 14, 122);
        ctx.fillStyle = 'rgba(244,245,243,0.75)';
        ctx.font = '10px "DM Sans", sans-serif';
        ctx.fillText('Hair (70µm)', 10, 156);

        // PM10 dust particle
        ctx.beginPath();
        ctx.arc(116, 82, 15, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(232, 197, 135, 0.35)';
        ctx.fill();
        ctx.strokeStyle = '#E8C587';
        ctx.stroke();
        ctx.fillStyle = '#E8C587';
        ctx.fillText('PM10 Dust', 92, 114);

        // Airway tube -> lungs
        ctx.strokeStyle = 'rgba(230, 194, 196, 0.48)';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(222, 48);
        ctx.lineTo(372, 48);
        ctx.moveTo(222, 116);
        ctx.lineTo(372, 116);
        ctx.stroke();
        ctx.fillStyle = 'rgba(244,245,243,0.68)';
        ctx.fillText('Airway → Deep Lungs', 248, 37);

        motes.forEach((m, idx) => {
          const px = 178 + ((m.x + tick * 40 * m.speed) % 205);
          const py = m.isFine
            ? 62 + Math.sin(tick * 2 + idx) * 16 + (idx % 3) * 12
            : 82 + Math.sin(idx) * 38;
          if (!m.isFine && px > 232) return;
          ctx.beginPath();
          ctx.arc(px, py, m.isFine ? 2.4 : 4.6, 0, Math.PI * 2);
          ctx.fillStyle = m.isFine ? '#E6C2C4' : 'rgba(232,197,135,0.65)';
          ctx.fill();
        });
      } else if (mode === 'timing') {
        const pts: Array<{ x: number; y: number }> = [];
        for (let i = 0; i <= 24; i += 1) {
          const x = 24 + (i / 24) * (w - 48);
          const y = 84 - Math.sin((i / 24) * Math.PI * 2 - 0.5) * 40;
          pts.push({ x, y });
        }

        ctx.fillStyle = 'rgba(126, 196, 167, 0.14)';
        ctx.fillRect(175, 18, 78, 122);
        ctx.fillStyle = '#A9E2CA';
        ctx.font = '10px "DM Sans", sans-serif';
        ctx.fillText('Clean Window', 182, 32);

        ctx.beginPath();
        pts.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
        ctx.strokeStyle = 'rgba(244,245,243,0.82)';
        ctx.lineWidth = 2;
        ctx.stroke();

        const tNorm = (tick * 0.18) % 1;
        const fIdx = tNorm * 24;
        const i0 = Math.floor(fIdx);
        const i1 = Math.min(24, i0 + 1);
        const frac = fIdx - i0;
        const bx = pts[i0].x + (pts[i1].x - pts[i0].x) * frac;
        const by = pts[i0].y + (pts[i1].y - pts[i0].y) * frac;

        ctx.beginPath();
        ctx.arc(bx, by, 5.2, 0, Math.PI * 2);
        ctx.fillStyle = '#E6C2C4';
        ctx.fill();
        ctx.fillStyle = 'rgba(244,245,243,0.65)';
        ctx.fillText('Morning rush', 24, 152);
        ctx.fillText('Night trap', 326, 152);
      } else {
        // Live Room Airflow Animation reflecting windowsOpen & purifierActive
        ctx.fillStyle = 'rgba(230, 194, 196, 0.08)';
        ctx.fillRect(12, 18, 112, 126);
        ctx.fillStyle = 'rgba(244,245,243,0.68)';
        ctx.font = '10px "DM Sans", sans-serif';
        ctx.fillText('Outside Air', 34, 33);

        // Wall / Window gap
        ctx.strokeStyle = windowsOpen ? 'rgba(169,226,202,0.55)' : 'rgba(255,255,255,0.65)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        if (windowsOpen) {
          ctx.moveTo(124, 18);
          ctx.lineTo(124, 52);
          ctx.moveTo(124, 110);
          ctx.lineTo(124, 144);
        } else {
          ctx.moveTo(124, 18);
          ctx.lineTo(124, 144);
        }
        ctx.stroke();

        ctx.fillStyle = windowsOpen ? '#E8C587' : '#A9E2CA';
        ctx.fillText(windowsOpen ? 'Window Open' : 'Window Sealed', 88, 157);

        // Room box
        ctx.strokeStyle = 'rgba(255,255,255,0.22)';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(124, 18, 262, 126);
        ctx.fillStyle = 'rgba(244,245,243,0.75)';
        ctx.fillText('Your Room', 176, 33);

        // HEPA unit
        ctx.fillStyle = purifierActive ? 'rgba(244,245,243,0.92)' : 'rgba(255,255,255,0.18)';
        ctx.fillRect(334, 82, 32, 54);
        ctx.fillStyle = purifierActive ? '#152832' : 'rgba(255,255,255,0.65)';
        ctx.font = '9px "DM Sans", sans-serif';
        ctx.fillText(purifierActive ? 'HEPA' : 'OFF', 338, 112);

        motes.forEach((m, idx) => {
          if (idx % 2 === 0) {
            // Outdoor dust: either drifts through open window or stays outside
            const cycle = (tick * 0.4 + idx * 0.09) % 1;
            const ox = windowsOpen ? 20 + cycle * 195 : 20 + ((m.x + tick * 20) % 92);
            const oy = 46 + ((m.y + Math.sin(tick + idx) * 12) % 88);
            ctx.beginPath();
            ctx.arc(ox, oy, 2.3, 0, Math.PI * 2);
            ctx.fillStyle = 'rgba(230, 194, 196, 0.7)';
            ctx.fill();
          } else {
            // Indoor dust: gets pulled into HEPA if purifierActive, else drifts gently
            const cycle = (tick * 0.45 + idx * 0.13) % 1;
            const ix = purifierActive
              ? 142 + cycle * 192
              : 142 + ((m.x + tick * 12) % 210);
            const iy = purifierActive
              ? 104 + Math.sin(cycle * 9 + idx) * (32 * (1 - cycle))
              : 46 + ((m.y + Math.sin(tick + idx) * 10) % 88);
            ctx.beginPath();
            ctx.arc(ix, iy, purifierActive ? 2.2 * (1 - cycle * 0.5) : 2.1, 0, Math.PI * 2);
            ctx.fillStyle = purifierActive
              ? `rgba(169, 226, 202, ${(0.85 * (1 - cycle)).toFixed(2)})`
              : 'rgba(230, 194, 196, 0.55)';
            ctx.fill();
          }
        });
      }

      rafId = requestAnimationFrame(draw);
    };

    rafId = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(rafId);
  }, [mode, playing, windowsOpen, purifierActive]);

  const activeCopy = copyByMode[mode];

  return (
    <div className="explainer-inline">
      <div className="explainer-visual">
        <canvas ref={canvasRef} className="explainer-canvas" />
        <button
          type="button"
          className="explainer-play-btn"
          onClick={() => setPlaying((p) => !p)}
        >
          {playing ? <Pause size={12} /> : <Play size={12} />}
          <span>{playing ? 'Pause animation' : 'Play animation'}</span>
        </button>
      </div>

      <div className="explainer-copy">
        <span className="explainer-badge">{activeCopy.badge}</span>
        <h3 className="explainer-title">{activeCopy.title}</h3>
        <p className="explainer-desc">{activeCopy.caption}</p>
        <div className="explainer-example-box">{activeCopy.example}</div>
      </div>
    </div>
  );
};
