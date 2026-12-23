import React, { useEffect, useRef, useState } from 'react';
import { Search, X, MapPin, ArrowUpRight, LocateFixed } from 'lucide-react';
import {
  reverseGeocodeCoordinates,
  searchLocationSuggestions,
  type LocationSearchResult,
} from '../lib/airQualityApi';

interface CitySearchModalProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  currentCity: string;
  onClose: () => void;
  onSearchCity: (cityName: string) => Promise<void>;
  onSelectLocation?: (loc: {
    city: string;
    state: string;
    country: string;
    latitude: number;
    longitude: number;
  }) => Promise<void>;
  onSelectPreset: (cityId: string) => void;
}

const DIRECTORY = [
  { id: 'delhi', city: 'New Delhi', region: 'Delhi NCR', note: 'High seasonal particulate load' },
  { id: 'mumbai', city: 'Mumbai', region: 'Maharashtra', note: 'Coastal sea-breeze dispersion' },
  { id: 'bengaluru', city: 'Bengaluru', region: 'Karnataka', note: 'Moderate plateau winds' },
  { id: 'query:Maninagar, Ahmedabad', city: 'Maninagar, Ahmedabad', region: 'Gujarat', note: 'GPCB monitoring locality' },
  { id: 'query:Pune', city: 'Pune', region: 'Maharashtra', note: 'Evening valley traffic buildup' },
  { id: 'query:Hyderabad', city: 'Hyderabad', region: 'Telangana', note: 'Deccan urban corridor' },
  { id: 'query:Chennai', city: 'Chennai', region: 'Tamil Nadu', note: 'Bay coastal ventilation' },
  { id: 'query:Jaipur', city: 'Jaipur', region: 'Rajasthan', note: 'Arid dust & PM10 spikes' },
];

export const CitySearchModal: React.FC<CitySearchModalProps> = ({
  open,
  loading,
  error,
  currentCity,
  onClose,
  onSearchCity,
  onSelectLocation,
  onSelectPreset,
}) => {
  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<LocationSearchResult[]>([]);
  const [geoLoading, setGeoLoading] = useState(false);
  const [geoError, setGeoError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setGeoError(null);
      setTimeout(() => inputRef.current?.focus(), 40);
    }
  }, [open]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && open) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!open || query.trim().length < 3) {
      setSuggestions([]);
      return undefined;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void searchLocationSuggestions(query, 5).then((res) => {
        if (!cancelled) setSuggestions(res);
      });
    }, 320);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  if (!open) return null;

  const filtered = DIRECTORY.filter(
    (d) =>
      d.city.toLowerCase().includes(query.toLowerCase()) ||
      d.region.toLowerCase().includes(query.toLowerCase())
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    await onSearchCity(query.trim());
    onClose();
  };

  const handlePick = async (item: (typeof DIRECTORY)[number]) => {
    if (item.id.startsWith('query:')) {
      await onSearchCity(item.city);
    } else {
      onSelectPreset(item.id);
    }
    onClose();
  };

  const handlePickSuggestion = async (item: LocationSearchResult) => {
    const label =
      item.city && item.name.toLowerCase() !== item.city.toLowerCase()
        ? `${item.name}, ${item.city}`
        : item.name;
    if (onSelectLocation) {
      await onSelectLocation({
        city: label,
        state: item.state ?? '',
        country: item.country ?? 'India',
        latitude: item.latitude,
        longitude: item.longitude,
      });
    } else {
      await onSearchCity(label);
    }
    onClose();
  };

  const handleUseMyLocation = () => {
    if (!navigator.geolocation) {
      setGeoError('Browser geolocation is not supported in this browser.');
      return;
    }
    setGeoLoading(true);
    setGeoError(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const resolved = await reverseGeocodeCoordinates(
            pos.coords.latitude,
            pos.coords.longitude
          );
          if (onSelectLocation) {
            await onSelectLocation(resolved);
          }
          onClose();
        } catch (err) {
          setGeoError(
            err instanceof Error ? err.message : 'Unable to resolve your location.'
          );
        } finally {
          setGeoLoading(false);
        }
      },
      () => {
        setGeoLoading(false);
        setGeoError('Location permission denied or unavailable.');
      },
      { enableHighAccuracy: false, timeout: 8000 }
    );
  };

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="cmd-modal"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Switch city"
      >
        <div className="cmd-modal__top">
          <span className="cmd-modal__eyebrow">LIVE AIRSHED SWITCHER</span>
          <button
            type="button"
            className="cmd-modal__close"
            onClick={onClose}
            aria-label="Close city switcher"
          >
            <X size={16} />
          </button>
        </div>

        <form className="cmd-search-bar" onSubmit={handleSubmit}>
          <Search size={17} className="cmd-search-icon" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type any Indian city or locality (e.g. Maninagar, Ahmedabad)..."
          />
          <button type="submit" disabled={loading || !query.trim()}>
            {loading ? 'Fetching...' : 'Load live air'}
          </button>
        </form>

        <div className="cmd-geo-row">
          <button
            type="button"
            className="cmd-geo-btn"
            onClick={handleUseMyLocation}
            disabled={geoLoading || loading}
          >
            <LocateFixed size={13} />
            <span>{geoLoading ? 'Detecting GPS...' : 'Use my current location'}</span>
          </button>
        </div>

        {(error || geoError) && <p className="cmd-error">{geoError || error}</p>}

        {suggestions.length > 0 && (
          <>
            <p className="cmd-section-label">MATCHING INDIAN LOCATIONS</p>
            <div className="cmd-list">
              {suggestions.map((item) => (
                <button
                  key={`${item.provider}-${item.latitude}-${item.longitude}`}
                  type="button"
                  className="cmd-item"
                  onClick={() => void handlePickSuggestion(item)}
                >
                  <div className="cmd-item__left">
                    <MapPin size={14} />
                    <div>
                      <strong>{item.name}</strong>
                      <span>
                        {[item.city, item.district, item.state].filter(Boolean).join(' · ')}
                      </span>
                    </div>
                  </div>
                  <div className="cmd-item__right">
                    <span className="cmd-item__note">
                      {item.location_type} · {item.provider}
                    </span>
                    <ArrowUpRight size={14} />
                  </div>
                </button>
              ))}
            </div>
          </>
        )}

        <div className="cmd-list">
          {filtered.map((item) => {
            const isCurrent = item.city.toLowerCase() === currentCity.toLowerCase();
            return (
              <button
                key={item.id}
                type="button"
                className={`cmd-item ${isCurrent ? 'is-current' : ''}`}
                onClick={() => void handlePick(item)}
              >
                <div className="cmd-item__left">
                  <MapPin size={14} />
                  <div>
                    <strong>{item.city}</strong>
                    <span>{item.region}</span>
                  </div>
                </div>
                <div className="cmd-item__right">
                  <span className="cmd-item__note">{item.note}</span>
                  <ArrowUpRight size={14} />
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
