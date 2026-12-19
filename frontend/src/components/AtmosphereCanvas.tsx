import React, { useEffect, useRef } from 'react';

interface AtmosphereCanvasProps {
  aqi: number;
  pm25: number;
}

interface Particle {
  x: number;
  y: number;
  r: number;
  vx: number;
  vy: number;
  alpha: number;
  phase: number;
}

export const AtmosphereCanvas: React.FC<AtmosphereCanvasProps> = ({ aqi, pm25 }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pointerRef = useRef({ x: 0.5, y: 0.5 });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let rafId = 0;

    // Density scales gently with PM2.5 / AQI
    const count = Math.min(95, Math.max(28, Math.round(24 + pm25 * 0.45)));
    const isHazy = aqi > 150;

    const particles: Particle[] = Array.from({ length: count }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: 0.9 + Math.random() * (isHazy ? 2.4 : 1.7),
      vx: 0.00018 + Math.random() * 0.00045,
      vy: (Math.random() - 0.5) * 0.00018,
      alpha: 0.14 + Math.random() * (isHazy ? 0.34 : 0.24),
      phase: Math.random() * Math.PI * 2,
    }));

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const onMouseMove = (e: MouseEvent) => {
      if (!width || !height) return;
      pointerRef.current = {
        x: e.clientX / width,
        y: e.clientY / height,
      };
    };

    resize();
    window.addEventListener('resize', resize);
    window.addEventListener('mousemove', onMouseMove, { passive: true });

    let time = 0;
    const render = () => {
      time += 0.014;
      ctx.clearRect(0, 0, width, height);

      const pxOffset = (pointerRef.current.x - 0.5) * 18;
      const pyOffset = (pointerRef.current.y - 0.5) * 12;

      for (let i = 0; i < particles.length; i += 1) {
        const p = particles[i];
        p.x += p.vx;
        p.y += p.vy + Math.sin(time + p.phase) * 0.00008;

        if (p.x > 1.03) p.x = -0.03;
        if (p.y > 1.03) p.y = -0.03;
        if (p.y < -0.03) p.y = 1.03;

        const drawX = p.x * width + pxOffset * (p.r * 0.45);
        const drawY = p.y * height + pyOffset * (p.r * 0.45);
        const pulse = 0.72 + 0.28 * Math.sin(time * 1.4 + p.phase);

        ctx.beginPath();
        ctx.arc(drawX, drawY, p.r, 0, Math.PI * 2);
        ctx.fillStyle = isHazy
          ? `rgba(235, 198, 190, ${(p.alpha * pulse).toFixed(3)})`
          : `rgba(240, 245, 246, ${(p.alpha * pulse).toFixed(3)})`;
        ctx.fill();
      }

      rafId = requestAnimationFrame(render);
    };

    rafId = requestAnimationFrame(render);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('mousemove', onMouseMove);
    };
  }, [aqi, pm25]);

  return <canvas ref={canvasRef} className="hero__canvas" aria-hidden="true" />;
};
