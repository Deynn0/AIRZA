import React, { useEffect, useState } from 'react';
import { CheckCircle2, Moon, Sun, WifiOff } from 'lucide-react';
import { airQualityApi } from '../api/airQualityApi';
import { API_BASE_URL } from '../api/client';
import { useLocationContext } from '../context/LocationContext';
import { useTheme } from '../context/ThemeContext';

export const SettingsPage: React.FC = () => {
  const { theme, setTheme } = useTheme();
  const { defaultRadiusKm, setDefaultRadiusKm } = useLocationContext();
  const [health, setHealth] = useState<'checking' | 'ok' | 'error'>('checking');

  useEffect(() => {
    const ctrl = new AbortController();
    airQualityApi
      .healthCheck(ctrl.signal)
      .then((res) => setHealth(res.status === 'ok' ? 'ok' : 'error'))
      .catch(() => setHealth('error'));
    return () => ctrl.abort();
  }, []);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Application Settings</span>
          <h1>Preferences &amp; Backend Connection</h1>
          <p>Configure visual theme, default station search radius, and inspect API health.</p>
        </div>
      </div>

      <div className="two-col-grid">
        <div className="surface-card">
          <h3>Appearance</h3>
          <p className="card-sub">Switch between light and dark environmental dashboard themes.</p>
          <div className="segmented-tabs" style={{ marginTop: 14 }}>
            <button
              type="button"
              className={theme === 'light' ? 'is-active' : ''}
              onClick={() => setTheme('light')}
            >
              <Sun size={14} />
              <span>Light Theme</span>
            </button>
            <button
              type="button"
              className={theme === 'dark' ? 'is-active' : ''}
              onClick={() => setTheme('dark')}
            >
              <Moon size={14} />
              <span>Dark Theme</span>
            </button>
          </div>

          <h3 style={{ marginTop: 24 }}>Default Station Search Radius</h3>
          <p className="card-sub">Used when querying /api/v1/location/nearby-stations.</p>
          <div className="segmented-tabs" style={{ marginTop: 10 }}>
            {[10, 25, 50].map((km) => (
              <button
                key={km}
                type="button"
                className={defaultRadiusKm === km ? 'is-active' : ''}
                onClick={() => setDefaultRadiusKm(km)}
              >
                {km} km
              </button>
            ))}
          </div>
        </div>

        <div className="surface-card">
          <h3>Backend API Connection</h3>
          <p className="card-sub">Health check via GET /health</p>
          <div className="health-status-row">
            {health === 'ok' ? (
              <span className="status-pill status-pill--live">
                <CheckCircle2 size={14} /> Connected (200 OK)
              </span>
            ) : health === 'checking' ? (
              <span className="status-pill">Checking /health...</span>
            ) : (
              <span className="status-pill status-pill--error">
                <WifiOff size={14} /> Backend unreachable
              </span>
            )}
          </div>
          <dl className="detail-dl" style={{ marginTop: 14 }}>
            <div>
              <dt>Configured Base URL</dt>
              <dd className="mono-cell">{API_BASE_URL || 'Relative (/api proxy -> 127.0.0.1:8000)'}</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  );
};
