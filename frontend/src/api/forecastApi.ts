import { apiRequest, buildUrl } from './client';
import type { ForecastResponse } from '../types/api';

export const forecastApi = {
  getForecast(
    params: {
      latitude?: number;
      longitude?: number;
      hours?: number;
      city?: string;
      location_id?: number;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<ForecastResponse>(
      buildUrl('/api/v1/forecast/', {
        latitude: params.latitude,
        longitude: params.longitude,
        hours: params.hours ?? 24,
        city: params.city,
        location_id: params.location_id,
      }),
      { signal, timeoutMs: 25000 }
    );
  },
};
