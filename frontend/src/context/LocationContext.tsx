import React, { createContext, useContext, useState } from 'react';
import { locationApi } from '../api/locationApi';
import type { LocationCandidate } from '../types/api';

export interface ActiveLocation {
  location_id?: number | null;
  name: string;
  city?: string | null;
  state?: string | null;
  country: string;
  latitude: number;
  longitude: number;
  provider?: string;
  resolutionStatus: 'default' | 'resolved' | 'gps';
}

interface LocationContextValue {
  location: ActiveLocation;
  selectedStationId: string | null;
  defaultRadiusKm: number;
  resolving: boolean;
  resolutionError: string | null;
  setLocationFromCandidate: (candidate: LocationCandidate, status?: 'resolved' | 'gps') => void;
  setLocationDirect: (loc: ActiveLocation) => void;
  setSelectedStationId: (stationId: string | null) => void;
  setDefaultRadiusKm: (radius: number) => void;
  resolveByQuery: (query: string) => Promise<ActiveLocation | null>;
  resolveByGps: () => Promise<ActiveLocation | null>;
  clearResolutionError: () => void;
}

const LOCATION_STORAGE_KEY = 'airza_active_location';
const RADIUS_STORAGE_KEY = 'airza_default_radius_km';

const DEFAULT_LOCATION: ActiveLocation = {
  name: 'Ahmedabad',
  city: 'Ahmedabad',
  state: 'Gujarat',
  country: 'India',
  latitude: 23.0225,
  longitude: 72.5714,
  provider: 'default',
  resolutionStatus: 'default',
};

const LocationContext = createContext<LocationContextValue | null>(null);

export const LocationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [location, setLocation] = useState<ActiveLocation>(() => {
    try {
      const raw = localStorage.getItem(LOCATION_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as ActiveLocation;
        if (typeof parsed.latitude === 'number' && typeof parsed.longitude === 'number') {
          return parsed;
        }
      }
    } catch {
      // ignore storage errors
    }
    return DEFAULT_LOCATION;
  });

  const [selectedStationId, setSelectedStationId] = useState<string | null>(null);
  const [defaultRadiusKm, setDefaultRadiusKmState] = useState<number>(() => {
    const raw = Number(localStorage.getItem(RADIUS_STORAGE_KEY));
    return [10, 25, 50].includes(raw) ? raw : 25;
  });
  const [resolving, setResolving] = useState(false);
  const [resolutionError, setResolutionError] = useState<string | null>(null);

  const persistLocation = (next: ActiveLocation) => {
    setLocation(next);
    setSelectedStationId(null);
    setResolutionError(null);
    try {
      localStorage.setItem(LOCATION_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  const setLocationFromCandidate = (
    candidate: LocationCandidate,
    status: 'resolved' | 'gps' = 'resolved'
  ) => {
    const label =
      candidate.city && candidate.name.toLowerCase() !== candidate.city.toLowerCase()
        ? `${candidate.name}, ${candidate.city}`
        : candidate.name;
    persistLocation({
      name: label,
      city: candidate.city ?? candidate.name,
      state: candidate.state,
      country: candidate.country || 'India',
      latitude: candidate.latitude,
      longitude: candidate.longitude,
      provider: candidate.provider,
      resolutionStatus: status,
    });
  };

  const resolveByQuery = async (query: string): Promise<ActiveLocation | null> => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setResolutionError('Enter at least 2 characters to search an Indian location.');
      return null;
    }
    setResolving(true);
    setResolutionError(null);
    try {
      const res = await locationApi.search(trimmed, 1, 'IN');
      if (!res.results.length) {
        setResolutionError(`No Indian location found for "${trimmed}".`);
        return null;
      }
      const first = res.results[0];
      const next: ActiveLocation = {
        name:
          first.city && first.name.toLowerCase() !== first.city.toLowerCase()
            ? `${first.name}, ${first.city}`
            : first.name,
        city: first.city ?? first.name,
        state: first.state,
        country: first.country || 'India',
        latitude: first.latitude,
        longitude: first.longitude,
        provider: first.provider,
        resolutionStatus: 'resolved',
      };
      persistLocation(next);
      return next;
    } catch (err) {
      setResolutionError(err instanceof Error ? err.message : 'Unable to resolve location.');
      return null;
    } finally {
      setResolving(false);
    }
  };

  const resolveByGps = (): Promise<ActiveLocation | null> => {
    if (!navigator.geolocation) {
      setResolutionError('Browser geolocation is not supported in this browser.');
      return Promise.resolve(null);
    }
    setResolving(true);
    setResolutionError(null);
    return new Promise((resolve) => {
      navigator.geolocation.getCurrentPosition(
        async (pos) => {
          try {
            const res = await locationApi.reverse(pos.coords.latitude, pos.coords.longitude);
            const loc = res.location;
            const next: ActiveLocation = {
              name:
                loc.city && loc.name.toLowerCase() !== loc.city.toLowerCase()
                  ? `${loc.name}, ${loc.city}`
                  : loc.name,
              city: loc.city ?? loc.name,
              state: loc.state,
              country: loc.country || 'India',
              latitude: loc.latitude,
              longitude: loc.longitude,
              provider: loc.provider,
              resolutionStatus: 'gps',
            };
            persistLocation(next);
            resolve(next);
          } catch (err) {
            setResolutionError(
              err instanceof Error ? err.message : 'Unable to reverse-geocode your coordinates.'
            );
            resolve(null);
          } finally {
            setResolving(false);
          }
        },
        () => {
          setResolving(false);
          setResolutionError('Location permission denied or unavailable.');
          resolve(null);
        },
        { enableHighAccuracy: false, timeout: 9000 }
      );
    });
  };

  const setDefaultRadiusKm = (radius: number) => {
    setDefaultRadiusKmState(radius);
    localStorage.setItem(RADIUS_STORAGE_KEY, String(radius));
  };

  return (
    <LocationContext.Provider
      value={{
        location,
        selectedStationId,
        defaultRadiusKm,
        resolving,
        resolutionError,
        setLocationFromCandidate,
        setLocationDirect: persistLocation,
        setSelectedStationId,
        setDefaultRadiusKm,
        resolveByQuery,
        resolveByGps,
        clearResolutionError: () => setResolutionError(null),
      }}
    >
      {children}
    </LocationContext.Provider>
  );
};

export function useLocationContext() {
  const ctx = useContext(LocationContext);
  if (!ctx) throw new Error('useLocationContext must be used inside LocationProvider');
  return ctx;
}
