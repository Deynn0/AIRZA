import React, { useEffect, useState } from 'react';
import { SlidersHorizontal } from 'lucide-react';

export interface NavbarProps {
  logCount: number;
  activeCityLabel: string;
  profileLabel: string;
  onOpenLog: () => void;
  onOpenSearch: () => void;
  onOpenProfile: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({
  logCount,
  activeCityLabel,
  profileLabel,
  onOpenLog,
  onOpenSearch,
  onOpenProfile,
}) => {
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 36);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  return (
    <header className={`top-nav ${scrolled ? 'is-scrolled' : ''}`}>
      <div className="top-nav__inner">
        <nav className="top-nav__links" aria-label="Primary">
          <a href="#live-aqi">Live AQI</a>
          <a href="#exposure">Exposure</a>
          <a href="#impact">Impact</a>
          <a href="#clean-air">NAQI Scale</a>
        </nav>

        <a href="#top" className="top-nav__brand" aria-label="AIRZA Home">
          <svg
            className="brand-wave"
            viewBox="0 0 28 12"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
            aria-hidden="true"
          >
            <path
              d="M1 7.5C4.2 3 7.4 3 10.5 7.5C13.6 12 16.8 12 20 7.5C22.2 4.4 24.5 3.6 27 5.5"
              stroke="currentColor"
              strokeWidth="1.4"
              strokeLinecap="round"
            />
          </svg>
          <span className="brand-wordmark">AIRZA</span>
          <span className="brand-sub">AIR INTELLIGENCE, {activeCityLabel.toUpperCase()}</span>
        </a>

        <div className="top-nav__actions">
          <button
            type="button"
            className="nav-profile-btn"
            onClick={onOpenProfile}
            title="Change respiratory sensitivity profile"
          >
            <SlidersHorizontal size={12} />
            <span>{profileLabel}</span>
          </button>

          <button
            type="button"
            className="nav-log-btn"
            onClick={onOpenLog}
            aria-label={`Open exposure log, ${logCount} entries`}
          >
            <span>Log</span>
            <span className="nav-log-count">{logCount}</span>
          </button>

          <button
            type="button"
            className="nav-cta-btn"
            onClick={onOpenSearch}
          >
            Switch city
          </button>
        </div>
      </div>
    </header>
  );
};
