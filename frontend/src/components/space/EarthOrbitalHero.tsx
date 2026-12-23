import React, { useEffect, useState } from 'react';
import { Satellite } from 'lucide-react';
import { useLocationContext } from '../../context/LocationContext';

interface EarthOrbitalHeroProps {
  aqi?: number | null;
  category?: string | null;
  sourceLabel?: string;
}

export const EarthOrbitalHero: React.FC<EarthOrbitalHeroProps> = ({
  aqi,
  category,
  sourceLabel,
}) => {
  const { location } = useLocationContext();
  const [scrollOffset, setScrollOffset] = useState(0);

  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined;
    const onScroll = () => {
      const y = Math.min(window.scrollY, 640);
      setScrollOffset(y);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const parallaxY = scrollOffset * 0.08;
  const parallaxScale = 1 - Math.min(0.08, scrollOffset * 0.00012);

  return (
    <div
      className="earth-stage"
      aria-label="Earth atmospheric observation visualization"
      style={{
        transform: `translate3d(0, ${parallaxY.toFixed(1)}px, 0) scale(${parallaxScale.toFixed(4)})`,
      }}
    >
      <div className="earth-atmo-halo" aria-hidden="true" />

      {/* Thin tilted orbital rings */}
      <div className="earth-orbit earth-orbit--outer" aria-hidden="true">
        <span className="orbit-sat-dot" />
      </div>
      <div className="earth-orbit earth-orbit--inner" aria-hidden="true" />

      {/* Realistic Earth Sphere */}
      <div className="earth-globe">
        <div className="earth-globe__surface" />
        <div className="earth-globe__shading" />
        <div className="earth-globe__rim" />
      </div>

      {/* Satellite-style telemetry label */}
      <div className="sat-telemetry-tag">
        <div className="sat-telemetry-tag__head">
          <span className="live-beacon" aria-hidden="true" />
          <Satellite size={13} />
          <span>AIRZA · ORBITAL NODE</span>
        </div>
        <div className="sat-telemetry-tag__body">
          <strong>{location.name}</strong>
          <span>
            {location.latitude.toFixed(2)}°N, {location.longitude.toFixed(2)}°E
          </span>
          {aqi != null && (
            <span className="sat-telemetry-tag__aqi">
              NAQI {aqi} · {category || 'Live'}
            </span>
          )}
          {sourceLabel && <small>{sourceLabel}</small>}
        </div>
      </div>
    </div>
  );
};
