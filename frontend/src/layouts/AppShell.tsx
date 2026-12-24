import React, { useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  ChevronRight,
  Clock,
  Compass,
  Fan,
  Home,
  LayoutDashboard,
  LocateFixed,
  LogIn,
  LogOut,
  MapPin,
  Menu,
  Orbit,
  Radio,
  Settings,
  Shield,
  TrendingDown,
  User,
  Wind,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useLocationContext } from '../context/LocationContext';
import { LocationPickerModal } from '../components/common/LocationPickerModal';
import { CopilotIcon } from '../components/copilot/CopilotIcon';
import type { AppRoute } from '../App';

interface NavGroup {
  label: string;
  items: Array<{
    id: AppRoute;
    label: string;
    icon: LucideIcon | React.FC<{ size?: number }>;
    unavailable?: boolean;
  }>;
}

const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { id: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { id: '/explore', label: 'Location Explorer', icon: Compass },
    ],
  },
  {
    label: 'Air Intelligence',
    items: [
      { id: '/air-quality', label: 'Current Air Quality', icon: Wind },
      { id: '/stations', label: 'Monitoring Stations', icon: Radio },
      { id: '/history', label: 'Historical Analysis', icon: Clock },
      { id: '/forecast', label: 'Forecasts', icon: Activity },
      { id: '/anomalies', label: 'Anomaly Detection', icon: AlertTriangle },
    ],
  },
  {
    label: 'Personal Health & Environment',
    items: [
      { id: '/indoor', label: 'Indoor Air Simulator', icon: Fan },
      { id: '/exposure', label: 'Your Air Exposure', icon: Shield },
      { id: '/household', label: 'Household Intelligence', icon: Home },
      { id: '/impact', label: 'Impact Tracker', icon: TrendingDown },
    ],
  },
  {
    label: 'AI',
    items: [{ id: '/copilot', label: 'AIRZA Copilot', icon: CopilotIcon }],
  },
  {
    label: 'Account',
    items: [
      { id: '/profile', label: 'Profile', icon: User },
      { id: '/settings', label: 'Settings', icon: Settings },
    ],
  },
];

interface AppShellProps {
  activeRoute: AppRoute;
  onNavigate: (route: AppRoute) => void;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({ activeRoute, onNavigate, children }) => {
  const { user, logout, sessionExpiredNotice, clearExpiredNotice } = useAuth();
  const { location, resolving, resolveByGps } = useLocationContext();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);

  const handleSelectNav = (id: AppRoute) => {
    onNavigate(id);
    setSidebarOpen(false);
  };

  return (
    <div className="app-shell">
      {sidebarOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setSidebarOpen(false)}
          role="presentation"
        />
      )}

      <aside className={`app-sidebar ${sidebarOpen ? 'is-open' : ''}`} aria-label="Sidebar Navigation">
        <div className="sidebar-brand">
          <div className="sidebar-brand__logo">
            <Orbit size={19} />
            <div>
              <strong>AIRZA</strong>
              <span>Atmospheric Intelligence</span>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn mobile-only"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="sidebar-nav">
          <button
            type="button"
            className="sidebar-link sidebar-home-link"
            onClick={() => handleSelectNav('/')}
          >
            <ArrowLeft size={15} />
            <span className="sidebar-link__text">Back to Earth Home</span>
          </button>

          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="sidebar-group">
              <span className="sidebar-group__label">{group.label}</span>
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = activeRoute === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`sidebar-link ${active ? 'is-active' : ''} ${item.unavailable ? 'is-unavailable' : ''}`}
                    onClick={() => handleSelectNav(item.id)}
                  >
                    <Icon size={16} />
                    <span className="sidebar-link__text">{item.label}</span>
                    {item.unavailable && <span className="nav-pill-muted">Soon</span>}
                  </button>
                );
              })}
            </div>
          ))}

          <div className="sidebar-group">
            {user ? (
              <button
                type="button"
                className="sidebar-link"
                onClick={() => {
                  void logout();
                  handleSelectNav('/dashboard');
                }}
              >
                <LogOut size={16} />
                <span className="sidebar-link__text">Logout ({user.full_name.split(' ')[0]})</span>
              </button>
            ) : (
              <button
                type="button"
                className={`sidebar-link ${activeRoute === '/auth' ? 'is-active' : ''}`}
                onClick={() => handleSelectNav('/auth')}
              >
                <LogIn size={16} />
                <span className="sidebar-link__text">Sign In / Register</span>
              </button>
            )}
          </div>
        </nav>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="topbar__left">
            <button
              type="button"
              className="icon-btn mobile-only"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={18} />
            </button>

            <button
              type="button"
              className="location-pill-btn"
              onClick={() => setPickerOpen(true)}
              title="Change selected Indian location"
            >
              <MapPin size={15} className="text-emerald" />
              <div className="location-pill-btn__text">
                <strong>{location.name}</strong>
                <span>
                  {location.state ? `${location.state}, ` : ''}
                  {location.country} · {location.latitude.toFixed(3)}°N, {location.longitude.toFixed(3)}°E
                </span>
              </div>
              <ChevronRight size={14} />
            </button>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void resolveByGps()}
              disabled={resolving}
              title="Use current location (one-time browser GPS)"
            >
              <LocateFixed size={14} />
              <span className="hide-sm">{resolving ? 'Locating...' : 'GPS'}</span>
            </button>
          </div>

          <div className="topbar__right">
            {user ? (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => handleSelectNav('/profile')}
              >
                <User size={14} />
                <span className="hide-sm">{user.full_name}</span>
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => handleSelectNav('/auth')}
              >
                <LogIn size={14} />
                <span>Sign In</span>
              </button>
            )}
          </div>
        </header>

        {sessionExpiredNotice && (
          <div className="session-banner" role="alert">
            <span>Your session expired (401). Please sign in again to access protected routes.</span>
            <div className="session-banner__actions">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => {
                  clearExpiredNotice();
                  handleSelectNav('/auth');
                }}
              >
                Sign In
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={clearExpiredNotice}>
                Dismiss
              </button>
            </div>
          </div>
        )}

        <main className="page-content">{children}</main>
      </div>

      <LocationPickerModal open={pickerOpen} onClose={() => setPickerOpen(false)} />
    </div>
  );
};
