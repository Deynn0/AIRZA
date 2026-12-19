import React, { useEffect, useRef, useState } from 'react';
import { Search, X, MapPin, ArrowUpRight } from 'lucide-react';

interface CitySearchModalProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  currentCity: string;
  onClose: () => void;
  onSearchCity: (cityName: string) => Promise<void>;
  onSelectPreset: (cityId: string) => void;
}

const DIRECTORY = [
  { id: 'delhi', city: 'New Delhi', region: 'Delhi NCR', note: 'High seasonal particulate load' },
  { id: 'mumbai', city: 'Mumbai', region: 'Maharashtra', note: 'Coastal sea-breeze dispersion' },
  { id: 'bengaluru', city: 'Bengaluru', region: 'Karnataka', note: 'Moderate plateau winds' },
  { id: 'query:Pune', city: 'Pune', region: 'Maharashtra', note: 'Evening valley traffic buildup' },
  { id: 'query:Hyderabad', city: 'Hyderabad', region: 'Telangana', note: 'Deccan urban corridor' },
  { id: 'query:Chennai', city: 'Chennai', region: 'Tamil Nadu', note: 'Bay coastal ventilation' },
  { id: 'query:Jaipur', city: 'Jaipur', region: 'Rajasthan', note: 'Arid dust & PM10 spikes' },
  { id: 'query:Kolkata', city: 'Kolkata', region: 'West Bengal', note: 'Humid river-basin airshed' },
];

export const CitySearchModal: React.FC<CitySearchModalProps> = ({
  open,
  loading,
  error,
  currentCity,
  onClose,
  onSearchCity,
  onSelectPreset,
}) => {
  const [query, setQuery] = useState('');
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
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
            placeholder="Type any Indian city (e.g. Ahmedabad, Lucknow, Kochi)..."
          />
          <button type="submit" disabled={loading || !query.trim()}>
            {loading ? 'Fetching...' : 'Load live air'}
          </button>
        </form>

        {error && <p className="cmd-error">{error}</p>}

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
