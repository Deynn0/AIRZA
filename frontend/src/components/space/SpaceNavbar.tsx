import React, { useEffect, useState } from 'react';
import { LayoutDashboard, LogIn, LogOut, Menu, Orbit, User, X } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import type { AppRoute } from '../../App';

interface SpaceNavbarProps {
  onNavigate: (route: AppRoute) => void;
}

const SECTION_LINKS = [
  { id: 'hero', label: 'Home' },
  { id: 'explore', label: 'Explore' },
  { id: 'air-quality-preview', label: 'Air Quality' },
  { id: 'forecast-preview', label: 'Forecast' },
  { id: 'intelligence-preview', label: 'Intelligence' },
  { id: 'about', label: 'About' },
];

export const SpaceNavbar: React.FC<SpaceNavbarProps> = ({ onNavigate }) => {
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [scrollPct, setScrollPct] = useState(0);
  const [activeSection, setActiveSection] = useState('hero');

  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      setScrolled(y > 32);
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      setScrollPct(docHeight > 0 ? Math.min(100, Math.max(0, (y / docHeight) * 100)) : 0);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActiveSection(entry.target.id);
          }
        }
      },
      { rootMargin: '-40% 0px -45% 0px', threshold: 0.01 }
    );

    SECTION_LINKS.forEach(({ id }) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });

    return () => {
      window.removeEventListener('scroll', onScroll);
      observer.disconnect();
    };
  }, []);

  const scrollToSection = (id: string) => {
    setMobileOpen(false);
    if (id === 'hero') {
      window.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }
    if (id === 'explore') {
      const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (!reduced) {
        // Scroll to the settled reveal state of the one-scroll Earth-to-India journey
        const factor = window.innerWidth < 980 ? 0.92 : 1.02;
        window.scrollTo({ top: window.innerHeight * factor, behavior: 'smooth' });
        return;
      }
    }
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth' });
    }
  };

  return (
    <header className={`space-nav ${scrolled ? 'is-scrolled' : ''}`}>
      <div className="space-nav__inner">
        <a
          href="#hero"
          className="space-brand"
          onClick={(e) => {
            e.preventDefault();
            scrollToSection('hero');
          }}
        >
          <Orbit size={20} className="space-brand__icon" />
          <span className="space-brand__name">AIRZA</span>
        </a>

        <nav className="space-nav__links" aria-label="Primary">
          {SECTION_LINKS.map((link) => (
            <a
              key={link.id}
              href={`#${link.id}`}
              className={activeSection === link.id ? 'is-active' : ''}
              onClick={(e) => {
                e.preventDefault();
                scrollToSection(link.id);
              }}
            >
              {link.label}
            </a>
          ))}
        </nav>

        <div className="space-nav__actions">
          {user ? (
            <>
              <button
                type="button"
                className="btn-space-ghost hide-sm"
                onClick={() => onNavigate('/profile')}
              >
                <User size={14} />
                <span>{user.full_name.split(' ')[0]}</span>
              </button>
              <button
                type="button"
                className="btn-space-ghost hide-sm"
                onClick={() => void logout()}
                title="Logout"
              >
                <LogOut size={14} />
              </button>
            </>
          ) : (
            <button
              type="button"
              className="btn-space-ghost hide-sm"
              onClick={() => onNavigate('/auth')}
            >
              <LogIn size={14} />
              <span>Login / Register</span>
            </button>
          )}

          <button
            type="button"
            className="btn-space-primary"
            onClick={() => onNavigate('/dashboard')}
          >
            <LayoutDashboard size={14} />
            <span>Open Dashboard</span>
          </button>

          <button
            type="button"
            className="icon-btn mobile-only"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label="Toggle mobile menu"
          >
            {mobileOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </div>

      <div className="space-nav-progress" aria-hidden="true">
        <div className="space-nav-progress__fill" style={{ width: `${scrollPct.toFixed(1)}%` }} />
      </div>

      {mobileOpen && (
        <div className="space-mobile-menu">
          {SECTION_LINKS.map((link) => (
            <a
              key={link.id}
              href={`#${link.id}`}
              onClick={(e) => {
                e.preventDefault();
                scrollToSection(link.id);
              }}
            >
              {link.label}
            </a>
          ))}
          <div className="space-mobile-menu__btns">
            {user ? (
              <button
                type="button"
                className="btn-space-ghost"
                onClick={() => {
                  setMobileOpen(false);
                  onNavigate('/profile');
                }}
              >
                Profile ({user.full_name.split(' ')[0]})
              </button>
            ) : (
              <button
                type="button"
                className="btn-space-ghost"
                onClick={() => {
                  setMobileOpen(false);
                  onNavigate('/auth');
                }}
              >
                Login / Register
              </button>
            )}
            <button
              type="button"
              className="btn-space-primary"
              onClick={() => {
                setMobileOpen(false);
                onNavigate('/dashboard');
              }}
            >
              Open Dashboard
            </button>
          </div>
        </div>
      )}
    </header>
  );
};
