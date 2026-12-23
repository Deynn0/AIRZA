import React, { useEffect, useRef, useState } from 'react';
import { LocateFixed, MapPin, Search, X } from 'lucide-react';
import { locationApi } from '../../api/locationApi';
import { useLocationContext } from '../../context/LocationContext';
import type { LocationCandidate } from '../../types/api';

interface LocationPickerModalProps {
  open: boolean;
  onClose: () => void;
}

const SUGGESTED_INDIAN_LOCATIONS: LocationCandidate[] = [
  {
    name: 'Maninagar',
    city: 'Ahmedabad',
    state: 'Gujarat',
    country: 'India',
    country_code: 'IN',
    latitude: 22.9962,
    longitude: 72.6026,
    location_type: 'locality',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'Ahmedabad',
    city: 'Ahmedabad',
    state: 'Gujarat',
    country: 'India',
    country_code: 'IN',
    latitude: 23.0225,
    longitude: 72.5714,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'New Delhi',
    city: 'New Delhi',
    state: 'Delhi',
    country: 'India',
    country_code: 'IN',
    latitude: 28.6139,
    longitude: 77.209,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'Mumbai',
    city: 'Mumbai',
    state: 'Maharashtra',
    country: 'India',
    country_code: 'IN',
    latitude: 19.076,
    longitude: 72.8777,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'Bengaluru',
    city: 'Bengaluru',
    state: 'Karnataka',
    country: 'India',
    country_code: 'IN',
    latitude: 12.9716,
    longitude: 77.5946,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'Pune',
    city: 'Pune',
    state: 'Maharashtra',
    country: 'India',
    country_code: 'IN',
    latitude: 18.5204,
    longitude: 73.8567,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'Chennai',
    city: 'Chennai',
    state: 'Tamil Nadu',
    country: 'India',
    country_code: 'IN',
    latitude: 13.0827,
    longitude: 80.2707,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
  {
    name: 'Kolkata',
    city: 'Kolkata',
    state: 'West Bengal',
    country: 'India',
    country_code: 'IN',
    latitude: 22.5726,
    longitude: 88.3639,
    location_type: 'city',
    provider: 'preset',
    relevance_score: 1,
  },
];

export const LocationPickerModal: React.FC<LocationPickerModalProps> = ({ open, onClose }) => {
  const {
    location,
    resolving,
    resolutionError,
    setLocationFromCandidate,
    resolveByQuery,
    resolveByGps,
    clearResolutionError,
  } = useLocationContext();

  const [query, setQuery] = useState('');
  const [results, setResults] = useState<LocationCandidate[]>([]);
  const [searching, setSearching] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      clearResolutionError();
      setTimeout(() => inputRef.current?.focus(), 40);
    }
  }, [open, clearResolutionError]);

  useEffect(() => {
    if (!open || query.trim().length < 2) {
      setResults([]);
      return undefined;
    }
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      setSearching(true);
      void locationApi
        .search(query.trim(), 6, 'IN', ctrl.signal)
        .then((res) => {
          if (!ctrl.signal.aborted) setResults(res.results ?? []);
        })
        .catch(() => {
          if (!ctrl.signal.aborted) setResults([]);
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setSearching(false);
        });
    }, 320);

    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
    };
  }, [open, query]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const resolved = await resolveByQuery(query);
    if (resolved) onClose();
  };

  const handleGps = async () => {
    const resolved = await resolveByGps();
    if (resolved) onClose();
  };

  return (
    <div className="modal-overlay" onClick={onClose} role="presentation">
      <div
        className="modal-dialog"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Select Indian Location"
      >
        <div className="modal-header">
          <div>
            <span className="modal-eyebrow">Location Intelligence · Phase 1</span>
            <h3>Select City, District, Town, Locality, or PIN</h3>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <form className="location-search-form" onSubmit={handleSubmit}>
          <Search size={16} className="location-search-form__icon" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. Maninagar, Ahmedabad or Jaipur or 380008..."
            aria-label="Search Indian location"
          />
          <button type="submit" className="btn btn-primary" disabled={resolving || query.trim().length < 2}>
            {resolving ? 'Resolving...' : 'Select'}
          </button>
        </form>

        <div className="location-modal-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void handleGps()}
            disabled={resolving}
          >
            <LocateFixed size={14} />
            <span>Use my current location (one-time GPS)</span>
          </button>
          <span className="muted-caption">
            Active: <strong>{location.name}</strong> ({location.latitude.toFixed(4)}°N,{' '}
            {location.longitude.toFixed(4)}°E)
          </span>
        </div>

        {resolutionError && (
          <div className="inline-alert inline-alert--error" role="alert">
            {resolutionError}
          </div>
        )}

        {searching && <p className="muted-caption">Searching Nominatim &amp; Open-Meteo...</p>}

        {results.length > 0 && (
          <div className="location-list-section">
            <span className="section-mini-label">Backend Geocoding Results</span>
            <div className="location-list">
              {results.map((item) => (
                <button
                  key={`${item.provider}-${item.latitude}-${item.longitude}`}
                  type="button"
                  className="location-list-item"
                  onClick={() => {
                    setLocationFromCandidate(item, 'resolved');
                    onClose();
                  }}
                >
                  <div className="location-list-item__left">
                    <MapPin size={14} />
                    <div>
                      <strong>{item.name}</strong>
                      <span>
                        {[item.city, item.district, item.state, item.country]
                          .filter(Boolean)
                          .join(', ')}
                      </span>
                    </div>
                  </div>
                  <div className="location-list-item__right">
                    <span className="mono-badge">
                      {item.latitude.toFixed(3)}, {item.longitude.toFixed(3)}
                    </span>
                    <span className="provider-pill">{item.provider}</span>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="location-list-section">
          <span className="section-mini-label">Quick Indian Locations</span>
          <div className="location-preset-grid">
            {SUGGESTED_INDIAN_LOCATIONS.map((item) => (
              <button
                key={`${item.name}-${item.latitude}`}
                type="button"
                className="location-preset-btn"
                onClick={() => {
                  setLocationFromCandidate(item, 'resolved');
                  onClose();
                }}
              >
                <strong>{item.name}</strong>
                <span>{item.state}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
