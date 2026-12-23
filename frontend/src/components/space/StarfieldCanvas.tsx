import React, { useEffect, useRef } from 'react';

export const StarfieldCanvas: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let rafId = 0;
    let lastScrollY = window.scrollY;
    let scrollVelocity = 0;

    const onScroll = () => {
      const nextY = window.scrollY;
      scrollVelocity = Math.max(-18, Math.min(18, nextY - lastScrollY));
      lastScrollY = nextY;
    };
    window.addEventListener('scroll', onScroll, { passive: true });

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = window.innerWidth * dpr;
      canvas.height = window.innerHeight * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener('resize', resize);

    const stars = Array.from({ length: 280 }, (_, i) => ({
      x: ((i * 197.3 + (i % 7) * 29) % 1000) / 1000,
      y: ((i * 313.7 + (i % 11) * 17) % 1000) / 1000,
      r: i % 19 === 0 ? 1.45 : i % 7 === 0 ? 1.05 : 0.72,
      depth: 0.35 + (i % 4) * 0.25,
      alpha: i % 13 === 0 ? 0.85 : 0.2 + (i % 6) * 0.1,
      vy: 0.000025 + (i % 4) * 0.000012,
      tint: i % 23 === 0 ? '180, 210, 255' : '255, 255, 255',
    }));

    const render = () => {
      const w = window.innerWidth;
      const h = window.innerHeight;
      ctx.clearRect(0, 0, w, h);

      if (!reduceMotion) {
        scrollVelocity *= 0.9;
      }

      for (const s of stars) {
        if (!reduceMotion) {
          s.y -= s.vy + (scrollVelocity * 0.00025 * s.depth);
          if (s.y < 0) s.y += 1;
          if (s.y > 1) s.y -= 1;
        }
        ctx.beginPath();
        ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${s.tint}, ${s.alpha})`;
        ctx.fill();
      }

      if (!reduceMotion) {
        rafId = requestAnimationFrame(render);
      }
    };

    render();
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('scroll', onScroll);
    };
  }, []);

  return <canvas ref={canvasRef} className="starfield-canvas" aria-hidden="true" />;
};
