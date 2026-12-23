import { apiRequest, buildUrl } from './client';
import type { LocationSearchResponse, ReverseGeocodeResponse } from '../types/api';

export const locationApi = {
  search(query: string, limit = 6, countryCode = 'IN', signal?: AbortSignal) {
    return apiRequest<LocationSearchResponse>(
      buildUrl('/api/v1/location/search', {
        q: query.trim(),
        limit,
        country_code: countryCode,
      }),
      { signal }
    );
  },

  reverse(latitude: number, longitude: number, signal?: AbortSignal) {
    return apiRequest<ReverseGeocodeResponse>(
      buildUrl('/api/v1/location/reverse', { latitude, longitude }),
      { signal }
    );
  },
};
