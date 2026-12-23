import React, { useEffect, useState } from 'react';
import { LocateFixed, MapPin, Search } from 'lucide-react';
import { locationApi } from '../api/locationApi';
import { useLocationContext } from '../context/LocationContext';
import type { LocationCandidate } from '../types/api';

export const LocationExplorerPage: React.FC<{ onNavigate: (route: '/dashboard' | '/air-quality' | '/stations') => void }> = ({
  onNavigate,
}) => {
  const { location, resolving, resolutionError, setLocationFromCandidate, resolveByGps } =
    useLocationContext();
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<LocationCandidate[]>([]);
  const [cached, setCached] = useState(false);
  const [searching, setSearching] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (query.trim().length < 2) {
      setResults([]);
      return undefined;
    }
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      setSearching(true);
      setErr(null);
      void locationApi
        .search(query.trim(), 8, 'IN', ctrl.signal)
        .then((res) => {
          if (!ctrl.signal.aborted) {
            setResults(res.results ?? []);
            setCached(res.cached);
          }
        })
        .catch((e) => {
          if ((e as Error)?.name !== 'AbortError' && !ctrl.signal.aborted) {
            setErr(e instanceof Error ? e.message : 'Location search failed.');
            setResults([]);
          }
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setSearching(false);
        });
    }, 300);

    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
    };
  }, [query]);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Location Intelligence · /api/v1/location/search &amp; /reverse</span>
          <h1>India Location Explorer</h1>
          <p>
            Active: <strong>{location.name}</strong> ({location.latitude.toFixed(4)}°N,{' '}
            {location.longitude.toFixed(4)}°E · {location.country})
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void resolveByGps()}
          disabled={resolving}
        >
          <LocateFixed size={14} />
          <span>{resolving ? 'Detecting GPS...' : 'Use Current GPS Location'}</span>
        </button>
      </div>

      <div className="surface-card">
        <div className="toolbar-search">
          <Search size={16} />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search Indian city, district, town, locality, or PIN (e.g. Maninagar, Ahmedabad)..."
            aria-label="Search Indian location"
          />
        </div>
        {(err || resolutionError) && (
          <div className="inline-alert inline-alert--error" style={{ marginTop: 10 }}>
            {err || resolutionError}
          </div>
        )}
        {searching && <p className="card-sub" style={{ marginTop: 10 }}>Querying Nominatim &amp; Open-Meteo...</p>}
        {results.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <p className="card-sub" style={{ marginBottom: 8 }}>
              Returned {results.length} candidate(s) · Cache hit: <code>{String(cached)}</code>
            </p>
            <div className="compact-list">
              {results.map((item) => (
                <div key={`${item.provider}-${item.latitude}-${item.longitude}`} className="compact-list-row">
                  <div>
                    <strong>
                      <MapPin size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                      {item.name}
                    </strong>
                    <span>
                      {[item.city, item.district, item.state, item.country].filter(Boolean).join(', ')} ·{' '}
                      {item.location_type} · {item.provider} (score {item.relevance_score.toFixed(2)})
                    </span>
                  </div>
                  <div className="action-btn-group">
                    <span className="mono-badge">
                      {item.latitude.toFixed(3)}, {item.longitude.toFixed(3)}
                    </span>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => {
                        setLocationFromCandidate(item, 'resolved');
                        onNavigate('/dashboard');
                      }}
                    >
                      Select &amp; Open Dashboard
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
